"""Local UI approval workflow and single-use execution tickets (Faza 2.2C).

No subprocess, model, bridge or autonomous AI code execution access.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
import hashlib
import hmac
import math
import os
import re
import threading
import time
from uuid import uuid4

from jarvis_hybrid.core.test_execution_policy import verify_test_file_fingerprint
from jarvis_hybrid.security.gate import Action, SecurityGate

_TICKET_KEY = os.urandom(32)
_TICKET_LOCK = threading.Lock()
_ISSUED_TICKETS: dict[str, str] = {}  # ticket_id -> "active" | "redeemed" | "invalidated"
_IN_FLIGHT_TICKETS: set[str] = set()
_FORBIDDEN_AGENT_KEYS = frozenset({
    "parts", "role", "assistant_message_id", "user_message_id",
    "tester_report", "coder_result", "sessionID", "parentID",
})


@dataclass(frozen=True)
class TestReview:
    __test__ = False
    request_id: str
    workspace: str
    test_file: str
    command: str
    sha256: str
    expires_at: float

    @property
    def expires_utc(self):
        return datetime.fromtimestamp(self.expires_at, timezone.utc).isoformat()

    @classmethod
    def from_pending(cls, row):
        if not isinstance(row, dict) or row.get('status') != 'pending':
            raise ValueError('Cererea nu există sau nu mai este pending.')
        review = cls(**{key: row[key] for key in cls.__dataclass_fields__})
        if not all(isinstance(value, str) and value for key, value in asdict(review).items() if key != 'expires_at'):
            raise ValueError('Date de aprobare invalide.')
        if not re.fullmatch('[a-f0-9]{32}', review.request_id) or not re.fullmatch('[a-f0-9]{64}', review.sha256):
            raise ValueError('Identificator sau SHA-256 invalid.')
        return review

    def verify(self):
        if (type(self.expires_at) not in (float, int) or not math.isfinite(self.expires_at)
                or not time.time() < self.expires_at <= time.time() + 901):
            raise ValueError('Cerere expirată sau expirare invalidă.')
        return verify_test_file_fingerprint(self.workspace, self.test_file, self.command, self.sha256)


@dataclass(frozen=True, slots=True)
class ExecutionTicket:
    ticket_id: str
    request_id: str
    operation_id: str
    workspace: str
    test_file: str
    command: str
    sha256: str
    issued_at: float
    expires_at: float
    gate_epoch: int
    task_id: str | None = None
    _seal: str = ""


@dataclass(frozen=True, slots=True)
class ApprovedExecutionDetails:
    ticket: ExecutionTicket
    limits: object

    @property
    def request_id(self) -> str:
        return self.ticket.request_id

    @property
    def workspace(self) -> str:
        return self.ticket.workspace

    @property
    def test_file(self) -> str:
        return self.ticket.test_file

    @property
    def command(self) -> str:
        return self.ticket.command

    @property
    def sha256(self) -> str:
        return self.ticket.sha256

    @property
    def expires_at(self) -> float:
        return self.ticket.expires_at

    @property
    def gate_epoch(self) -> int:
        return self.ticket.gate_epoch


def reset_ticket_key_for_restart_test() -> None:
    """Rotește cheia HMAC în memorie și golește tichetele active pentru testarea repornirii."""
    global _TICKET_KEY
    with _TICKET_LOCK:
        _TICKET_KEY = os.urandom(32)
        _ISSUED_TICKETS.clear()
        _IN_FLIGHT_TICKETS.clear()


def invalidate_execution_ticket(ticket: object) -> None:
    """Invalidează definitiv un tichet în memorie (ex. la refuzul confirmării sau eroare)."""
    if isinstance(ticket, ExecutionTicket):
        with _TICKET_LOCK:
            if _ISSUED_TICKETS.get(ticket.ticket_id) == "active":
                _ISSUED_TICKETS[ticket.ticket_id] = "invalidated"


@contextmanager
def ticket_authorization_guard(ticket: ExecutionTicket):
    """Interzice autorizarea concurentă pe același tichet și îl invalidează la eșec."""
    if not isinstance(ticket, ExecutionTicket):
        raise PermissionError("Obiect tichet de execuție invalid.")
    with _TICKET_LOCK:
        if ticket.ticket_id in _IN_FLIGHT_TICKETS:
            raise PermissionError("Tichetul de execuție este deja utilizat sau în curs de autorizare.")
        _IN_FLIGHT_TICKETS.add(ticket.ticket_id)
    try:
        yield
    except Exception:
        invalidate_execution_ticket(ticket)
        raise
    finally:
        with _TICKET_LOCK:
            _IN_FLIGHT_TICKETS.discard(ticket.ticket_id)


def _compute_ticket_seal(
    ticket_id: str,
    request_id: str,
    operation_id: str,
    workspace: str,
    test_file: str,
    command: str,
    sha256: str,
    issued_at: float,
    expires_at: float,
    gate_epoch: int,
    task_id: str | None,
) -> str:
    payload = "\0".join([
        ticket_id,
        request_id,
        operation_id,
        workspace,
        test_file,
        command,
        sha256,
        f"{issued_at:.6f}",
        f"{expires_at:.6f}",
        str(gate_epoch),
        task_id or "",
    ]).encode("utf-8")
    return hmac.new(_TICKET_KEY, payload, hashlib.sha256).hexdigest()


def _reject_agent_activation(caller_source: str, payload: object) -> None:
    if not isinstance(caller_source, str) or caller_source != "local_human_workflow":
        raise PermissionError(
            "Autorizarea sau activarea tichetelor de către agenții AI este interzisă."
        )
    if isinstance(payload, (str, bytes)):
        raise PermissionError(
            "Textul produs de agenții AI nu poate autoriza sau activa tichete de execuție."
        )
    if isinstance(payload, dict) and (_FORBIDDEN_AGENT_KEYS & set(payload.keys())):
        raise PermissionError(
            "Mesajele de la agenții AI (OpenCode/Ollama) nu sunt acceptate ca autorizare; activarea este interzisă."
        )


def review_registered_test(store, request_id, gate, token, confirm):
    if not isinstance(request_id, str) or not re.fullmatch('[a-f0-9]{32}', request_id):
        raise ValueError('Request ID invalid.')
    token.check()
    review = TestReview.from_pending(store.get(request_id))
    if review.request_id != request_id:
        raise ValueError('Request ID nu corespunde.')
    review.verify()
    # The application's caller supplies Operations.confirm, not agent text.
    gate.authorize(Action('tests.approve', request_id, review), confirm)

    def check():
        token.check()
        if gate.stopped.is_set():
            raise PermissionError('Emergency Stop activ.')
        review.verify()

    with gate.approval_commit():
        store.approve_exact(asdict(review), check)
    return {'request_id': request_id, 'status': 'approved', 'execution_performed': False}


def issue_execution_ticket(
    store,
    expected_request: dict[str, object] | TestReview,
    *,
    operation_id: str,
    gate: SecurityGate,
    token=None,
    task_id: str | None = None,
    caller_source: str = "local_human_workflow",
) -> ExecutionTicket:
    """Emite un tichet cu utilizare unică consumând atomic aprobarea din SQLite."""
    _reject_agent_activation(caller_source, expected_request)
    if token is not None:
        token.check()
    if not isinstance(gate, SecurityGate) or gate.stopped.is_set():
        raise PermissionError("Emergency Stop activ.")
    if not isinstance(operation_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", operation_id):
        raise ValueError("Operation ID invalid.")
    if task_id is not None and (not isinstance(task_id, str) or not task_id.strip()):
        raise ValueError("Task ID invalid.")

    req_dict = asdict(expected_request) if isinstance(expected_request, TestReview) else expected_request
    if not isinstance(req_dict, dict):
        raise ValueError("Cerere de aprobare invalidă.")

    request_id = req_dict.get("request_id")
    if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise ValueError("Request ID invalid.")

    ticket_id = uuid4().hex

    def check() -> None:
        if token is not None:
            token.check()
        if gate.stopped.is_set():
            raise PermissionError("Emergency Stop activ.")
        verify_test_file_fingerprint(
            str(req_dict.get("workspace", "")),
            str(req_dict.get("test_file", "")),
            str(req_dict.get("command", "")),
            str(req_dict.get("sha256", "")),
        )

    with gate.approval_commit():
        epoch = gate.stop_epoch
        consumed = store.consume_exact(
            req_dict,
            ticket_id=ticket_id,
            operation_id=operation_id,
            check=check,
        )
        issued_at = float(consumed.get("consumed_at") or time.time())
        expires_at = float(consumed["expires_at"])
        seal = _compute_ticket_seal(
            ticket_id,
            consumed["request_id"],
            operation_id,
            consumed["workspace"],
            consumed["test_file"],
            consumed["command"],
            consumed["sha256"],
            issued_at,
            expires_at,
            epoch,
            task_id,
        )
        with _TICKET_LOCK:
            _ISSUED_TICKETS[ticket_id] = "active"

    return ExecutionTicket(
        ticket_id=ticket_id,
        request_id=consumed["request_id"],
        operation_id=operation_id,
        workspace=consumed["workspace"],
        test_file=consumed["test_file"],
        command=consumed["command"],
        sha256=consumed["sha256"],
        issued_at=issued_at,
        expires_at=expires_at,
        gate_epoch=epoch,
        task_id=task_id,
        _seal=seal,
    )


def verify_execution_ticket_active(
    ticket: ExecutionTicket,
    *,
    gate: SecurityGate,
    token=None,
    caller_source: str = "local_human_workflow",
) -> ExecutionTicket:
    """Verifică integritatea și activitatea unui tichet fără a-l consuma prematur."""
    _reject_agent_activation(caller_source, ticket)
    if not isinstance(ticket, ExecutionTicket):
        raise PermissionError("Obiect tichet de execuție invalid.")
    if token is not None:
        token.check()
    if not isinstance(gate, SecurityGate) or gate.stopped.is_set() or ticket.gate_epoch != gate.stop_epoch:
        raise PermissionError("Emergency Stop activ.")

    expected_seal = _compute_ticket_seal(
        ticket.ticket_id,
        ticket.request_id,
        ticket.operation_id,
        ticket.workspace,
        ticket.test_file,
        ticket.command,
        ticket.sha256,
        ticket.issued_at,
        ticket.expires_at,
        ticket.gate_epoch,
        ticket.task_id,
    )
    if not isinstance(ticket._seal, str) or not hmac.compare_digest(ticket._seal, expected_seal):
        raise PermissionError("Tichet de execuție neautentificat sau falsificat.")

    with _TICKET_LOCK:
        state = _ISSUED_TICKETS.get(ticket.ticket_id)
        if state is None:
            raise PermissionError("Tichet de execuție neautentificat sau falsificat.")
        if state == "redeemed":
            raise PermissionError("Tichetul de execuție a fost deja utilizat.")
        if state != "active":
            raise PermissionError("Tichetul de execuție a fost invalidat.")

    now = time.time()
    if not math.isfinite(ticket.expires_at) or ticket.expires_at <= now:
        raise ValueError("Tichetul de execuție a expirat.")

    verify_test_file_fingerprint(
        ticket.workspace,
        ticket.test_file,
        ticket.command,
        ticket.sha256,
    )
    return ticket


def redeem_execution_ticket(
    ticket: ExecutionTicket,
    *,
    gate: SecurityGate,
    token=None,
    expected_operation_id: str | None = None,
    caller_source: str = "local_human_workflow",
) -> ExecutionTicket:
    """Validează și marchează ca utilizat un tichet de execuție (o singură dată)."""
    _reject_agent_activation(caller_source, ticket)
    if not isinstance(ticket, ExecutionTicket):
        raise PermissionError("Obiect tichet de execuție invalid.")
    if token is not None:
        token.check()
    if not isinstance(gate, SecurityGate) or gate.stopped.is_set() or ticket.gate_epoch != gate.stop_epoch:
        with _TICKET_LOCK:
            if ticket.ticket_id in _ISSUED_TICKETS:
                _ISSUED_TICKETS[ticket.ticket_id] = "invalidated"
        raise PermissionError("Emergency Stop activ.")

    expected_seal = _compute_ticket_seal(
        ticket.ticket_id,
        ticket.request_id,
        ticket.operation_id,
        ticket.workspace,
        ticket.test_file,
        ticket.command,
        ticket.sha256,
        ticket.issued_at,
        ticket.expires_at,
        ticket.gate_epoch,
        ticket.task_id,
    )
    if not isinstance(ticket._seal, str) or not hmac.compare_digest(ticket._seal, expected_seal):
        raise PermissionError("Tichet de execuție neautentificat sau falsificat.")

    with _TICKET_LOCK:
        state = _ISSUED_TICKETS.get(ticket.ticket_id)
        if state is None:
            raise PermissionError("Tichet de execuție neautentificat sau falsificat.")
        if state == "redeemed":
            raise PermissionError("Tichetul de execuție a fost deja utilizat.")
        if state != "active":
            raise PermissionError("Tichetul de execuție a fost invalidat.")
        # Consume in-memory capability immediately so any failure still prevents replay
        _ISSUED_TICKETS[ticket.ticket_id] = "redeemed"

    now = time.time()
    if not math.isfinite(ticket.expires_at) or ticket.expires_at <= now:
        raise ValueError("Tichetul de execuție a expirat.")
    if expected_operation_id is not None and not hmac.compare_digest(
        ticket.operation_id, expected_operation_id
    ):
        raise ValueError("Identitatea operației nu corespunde tichetului.")

    verify_test_file_fingerprint(
        ticket.workspace,
        ticket.test_file,
        ticket.command,
        ticket.sha256,
    )
    if token is not None:
        token.check()
    if gate.stopped.is_set() or ticket.gate_epoch != gate.stop_epoch:
        raise PermissionError("Emergency Stop activ.")
    return ticket

