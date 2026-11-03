"""Deny-by-default policy skeleton, not an operating-system sandbox."""

from dataclasses import dataclass
from threading import Event, RLock
from contextlib import contextmanager


@dataclass(frozen=True)
class Action:
    kind: str
    target: str
    details: object = None


class SecurityGate:
    def __init__(self):
        self.stopped = Event()
        self._approval_lock = RLock()
        self._stop_epoch = 0

    @property
    def stop_epoch(self) -> int:
        with self._approval_lock:
            return self._stop_epoch

    def stop(self):
        with self._approval_lock:
            self._stop_epoch += 1
            self.stopped.set()

    def reset(self):
        with self._approval_lock:
            self.stopped.clear()

    @contextmanager
    def approval_commit(self):
        """Serialize approval persistence against Stop, never authorize execution."""
        with self._approval_lock:
            if self.stopped.is_set():
                raise PermissionError("Emergency Stop activ.")
            yield

    NEVER_ALLOWED = frozenset({"tests.execute"})
    READ_ACTIONS = frozenset({"project.scan", "tasks.read"})
    CONFIRMED_ACTIONS = frozenset({
        "app.notepad", "app.calculator", "app.paint", "app.explorer",
        "app.project", "app.vscode", "project.select", "tests.approve",
        "tests.execute_approved", "opencode.read",
    })
    LOCAL_ACTIONS = frozenset({"tasks.add", "tasks.done", "chat.local"})

    def authorize(self, action: Action, confirm=None):
        if action.kind in self.NEVER_ALLOWED or action.kind == 'tests.execute':
            raise PermissionError('WindowsTestSandbox neverificat: tests.execute blocat.')
        if self.stopped.is_set():
            raise PermissionError("Emergency Stop activ.")
        if action.kind in self.READ_ACTIONS | self.LOCAL_ACTIONS:
            return
        if action.kind == "tests.execute_approved":
            if confirm is None:
                raise PermissionError(f"Acțiune refuzată: {action.kind}")
            from jarvis_hybrid.core.test_approval_service import (
                ApprovedExecutionDetails,
                ExecutionTicket,
                invalidate_execution_ticket,
                verify_execution_ticket_active,
            )
            if isinstance(action.details, ApprovedExecutionDetails):
                ticket = action.details.ticket
            elif isinstance(action.details, ExecutionTicket):
                ticket = action.details
            else:
                raise PermissionError("Detalii de execuție aprobată invalide.")
            if not isinstance(action.target, str) or action.target != ticket.request_id:
                invalidate_execution_ticket(ticket)
                raise PermissionError("Request ID nu corespunde tichetului de execuție.")
            verify_execution_ticket_active(ticket, gate=self)
            try:
                confirmed = confirm(action) is True
            except Exception:
                invalidate_execution_ticket(ticket)
                raise
            if confirmed and not self.stopped.is_set() and ticket.gate_epoch == self.stop_epoch:
                try:
                    verify_execution_ticket_active(ticket, gate=self)
                except Exception:
                    invalidate_execution_ticket(ticket)
                    raise
                return
            invalidate_execution_ticket(ticket)
            raise PermissionError(f"Acțiune refuzată: {action.kind}")
        if action.kind in self.CONFIRMED_ACTIONS and confirm is not None:
            if confirm(action) is True and not self.stopped.is_set():
                return
        raise PermissionError(f"Acțiune refuzată: {action.kind}")
