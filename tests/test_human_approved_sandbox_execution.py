"""Faza 2.2D — Teste pentru execuția în sandbox aprobată exclusiv de operatorul uman.

Acoperă toate cerințele din Etapa 5:
1. Execuția unui test sintetic inofensiv aprobat manual în AppContainer + Job Object.
2. Refuzul execuției fără confirmare.
3. Refuzul tichetelor expirate sau reutilizate.
4. Modificarea fișierului după aprobare.
5. Încercarea de execuție din rolul Coder/Tester.
6. Emergency Stop în timpul rulării.
7. Refuzul dacă izolarea Windows nu poate fi verificată.
8. Curățarea profilurilor și directoarelor temporare.
9. Persistența raportului în SQLite.
10. Comportamentul la repornirea JARVIS.
"""
from __future__ import annotations

from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from test_hud import app, core, until, window
from test_test_approval_ui import open_review, yes
from jarvis_hybrid.config import Settings
from jarvis_hybrid.core import test_execution_policy as policy
from jarvis_hybrid.core.cancellation import CancellationToken
from jarvis_hybrid.core.controller import Controller
from jarvis_hybrid.core.test_approval_service import (
    ApprovedExecutionDetails,
    ExecutionTicket,
    issue_execution_ticket,
    reset_ticket_key_for_restart_test,
)
from jarvis_hybrid.core.test_execution_report import TestExecutionStatus
from jarvis_hybrid.security.gate import Action, SecurityGate
from jarvis_hybrid.services.windows_test_sandbox import (
    SandboxCapabilities,
    SandboxLimits,
    WindowsTestSandbox,
)
from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.storage.test_approval_store import TestApprovalStore as ApprovalStore
from jarvis_hybrid.storage.test_execution_store import TestExecutionStore as ExecutionStore
from jarvis_hybrid.ui.main_window import MainWindow


HARMLESS_UNITTEST = """\
import os
import pathlib
import unittest


class TestCalculatorHarmless(unittest.TestCase):
    def test_addition_and_sandbox_boundaries(self):
        self.assertEqual(2 + 2, 4)
        tmp_dir = os.environ.get("JARVIS_SANDBOX_TMP") or os.environ.get("TEMP")
        self.assertTrue(tmp_dir)
        probe_file = pathlib.Path(tmp_dir) / "unit_check.txt"
        probe_file.write_text("ok", encoding="utf-8")
        self.assertEqual(probe_file.read_text(encoding="utf-8"), "ok")


if __name__ == "__main__":
    unittest.main()
"""


@pytest.fixture
def shared_sbx_root(tmp_path_factory):
    return tmp_path_factory.mktemp("faza22d_sbx")


@pytest.fixture
def env_22d(tmp_path, monkeypatch, shared_sbx_root):
    workspace = tmp_path / "Desktop" / "OpenCode_Test"
    workspace.mkdir(parents=True)
    test_file = workspace / "test_calculator.py"
    test_file.write_text(HARMLESS_UNITTEST, encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    db = Database(tmp_path / "jarvis_22d.db")
    db.initialize()
    approval_store = ApprovalStore(db)
    approval_store.initialize()
    exec_store = ExecutionStore(db)
    exec_store.initialize()
    gate = SecurityGate()
    token = CancellationToken()

    request = policy.create_test_approval_request(
        workspace, policy.ALLOWED_TEST_FILE, policy.ALLOWED_COMMAND
    )
    assert approval_store.register(request)
    policy.approve_registered_test_request(
        approval_store,
        request,
        "APROB EXECUTIA TESTELOR",
        request["request_id"],
    )
    return {
        "tmp_path": tmp_path,
        "workspace": workspace,
        "test_file": test_file,
        "db": db,
        "approval_store": approval_store,
        "exec_store": exec_store,
        "gate": gate,
        "token": token,
        "request": request,
        "sbx_root": shared_sbx_root,
    }


def no(box):
    QTest.mouseClick(box.button(QMessageBox.StandardButton.No), Qt.MouseButton.LeftButton)


# ---------------------------------------------------------------------------
# 1. Execuția unui test sintetic inofensiv aprobat manual (API + HUD)
# ---------------------------------------------------------------------------

def test_human_approved_harmless_test_executes_in_appcontainer(app, window, core, tmp_path, monkeypatch, shared_sbx_root):
    workspace = tmp_path / "Desktop" / "OpenCode_Test"
    workspace.mkdir(parents=True)
    test_file = workspace / "test_calculator.py"
    test_file.write_text(HARMLESS_UNITTEST, encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    # Button must be disabled when no valid approval exists
    assert hasattr(window, "execute_approved_button")
    assert not window.execute_approved_button.isEnabled()

    # Step 1: Prepare request (/tests prepare) -> still pending, button remains disabled
    window.submit("/tests prepare")
    until(app, lambda: window.worker is None)
    assert not window.execute_approved_button.isEnabled()

    store = ApprovalStore(core.db)
    rows = store.get_latest_pending() if hasattr(store, "get_latest_pending") else None
    with core.db.connect() as db:
        req_id = db.execute("SELECT request_id FROM test_approvals WHERE status='pending'").fetchone()[0]
    req = store.get(req_id)

    # Step 2: Human approves request via HUD dialog (/tests approve <id>)
    box = open_review(app, window, req)
    yes(box)
    until(app, lambda: window.worker is None)

    # Now button MUST be enabled because a valid approval exists!
    assert window.execute_approved_button.isEnabled()

    # Step 3: Human clicks "Execută test aprobat…" in AGENTS panel
    window.execute_approved_button.click()
    until(app, lambda: window.approval_box is not None)
    exec_box = window.approval_box
    text = exec_box.text()

    # Verify all required fields are displayed BEFORE confirmation
    assert req["test_file"] in text
    assert req["workspace"] in text
    assert req["command"] in text
    assert req["sha256"] in text
    assert req["request_id"] in text
    assert "CPU" in text and "RAM" in text and "MiB" in text

    # Confirm execution
    yes(exec_box)
    until(app, lambda: window.worker is None, timeout=30)

    # Button is now disabled again because the single-use approval was consumed
    assert not window.execute_approved_button.isEnabled()
    assert window.test_execution_state == TestExecutionStatus.COMPLETED.value
    assert "Completed" in window.test_execution_status.text()

    exec_store = ExecutionStore(core.db)
    records = exec_store.get_by_request(req_id)
    assert len(records) == 1
    saved = records[0]
    assert saved["final_status"] == "Completed"
    assert saved["execution_performed"] is True
    assert saved["tests_passed"] is True
    assert saved["exit_code"] == 0
    assert saved["timed_out"] is False
    assert saved["isolation_result"]["verified"] is True
    assert saved["isolation_result"]["is_appcontainer"] is True
    assert saved["isolation_result"]["appcontainer_sid_matches"] is True
    assert saved["isolation_result"]["capability_count"] == 0
    assert saved["isolation_result"]["integrity_rid"] <= 0x1000
    assert saved["isolation_result"]["job_enforced"] is True
    assert saved["isolation_result"]["dacl_protected"] is True
    assert saved["isolation_result"]["staging_cleaned"] is True
    assert saved["resource_usage"]["total_processes"] == 1
    assert "OK" in saved["stderr"] or "OK" in saved["stdout"]


# ---------------------------------------------------------------------------
# 2. Refuzul execuției fără confirmare
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("confirm_fn", [None, lambda _: False, lambda _: "DA", lambda _: 1])
def test_refusal_without_explicit_human_confirmation(env_22d, confirm_fn):
    store = env_22d["approval_store"]
    request = env_22d["request"]
    gate = env_22d["gate"]
    exec_store = env_22d["exec_store"]
    sbx_root = env_22d["sbx_root"] / "no_confirm"

    # Re-register a fresh approval for each parametrized run
    ticket = issue_execution_ticket(store, request, operation_id="op_noconfirm", gate=gate)
    sandbox = WindowsTestSandbox()

    with pytest.raises(PermissionError):
        sandbox.execute_approved_test(
            ticket,
            gate=gate,
            confirm=confirm_fn,
            execution_store=exec_store,
            sandbox_root=sbx_root,
        )

    records = exec_store.get_by_request(request["request_id"])
    assert len(records) == 1
    assert records[0]["execution_performed"] is False
    assert records[0]["tests_passed"] is False
    assert records[0]["final_status"] == TestExecutionStatus.FAILED.value


# ---------------------------------------------------------------------------
# 3. Refuzul tichetelor expirate sau reutilizate
# ---------------------------------------------------------------------------

def test_expired_and_reused_tickets_refused_for_approved_execution(env_22d, monkeypatch):
    store = env_22d["approval_store"]
    request = env_22d["request"]
    gate = env_22d["gate"]
    exec_store = env_22d["exec_store"]
    sbx_root = env_22d["sbx_root"] / "reuse_exp"

    ticket = issue_execution_ticket(store, request, operation_id="op_once", gate=gate)
    sandbox = WindowsTestSandbox()

    # First execution with human confirmation succeeds
    report = sandbox.execute_approved_test(
        ticket,
        gate=gate,
        confirm=lambda _: True,
        execution_store=exec_store,
        sandbox_root=sbx_root,
    )
    assert report.final_status == TestExecutionStatus.COMPLETED
    assert report.tests_passed is True

    # Second execution with the same ticket is refused
    with pytest.raises(PermissionError, match="deja utilizat"):
        sandbox.execute_approved_test(
            ticket,
            gate=gate,
            confirm=lambda _: True,
            execution_store=exec_store,
            sandbox_root=sbx_root,
        )

    # Create a second approval and expire its ticket before execution
    req2 = dict(request, request_id="b" * 32, approved=False)
    assert store.register(req2)
    policy.approve_registered_test_request(store, req2, "APROB EXECUTIA TESTELOR", req2["request_id"])
    ticket2 = issue_execution_ticket(store, req2, operation_id="op_exp2", gate=gate)

    monkeypatch.setattr(time, "time", lambda: ticket2.expires_at + 10)
    with pytest.raises((ValueError, PermissionError), match="expirat|refuzat"):
        sandbox.execute_approved_test(
            ticket2,
            gate=gate,
            confirm=lambda _: True,
            execution_store=exec_store,
            sandbox_root=sbx_root,
        )


# ---------------------------------------------------------------------------
# 4. Modificarea fișierului după aprobare
# ---------------------------------------------------------------------------

def test_file_modified_after_approval_refused(env_22d):
    store = env_22d["approval_store"]
    request = env_22d["request"]
    gate = env_22d["gate"]
    test_file = env_22d["test_file"]
    exec_store = env_22d["exec_store"]
    sbx_root = env_22d["sbx_root"] / "tampered"

    ticket = issue_execution_ticket(store, request, operation_id="op_tamper_22d", gate=gate)

    # Modify test_calculator.py after approval and ticket issuance
    test_file.write_text("import unittest\nclass T(unittest.TestCase):\n    def test_bad(self): self.fail('tampered')\n", encoding="utf-8")

    sandbox = WindowsTestSandbox()
    with pytest.raises((ValueError, RuntimeError), match="modificat|SHA-256"):
        sandbox.execute_approved_test(
            ticket,
            gate=gate,
            confirm=lambda _: True,
            execution_store=exec_store,
            sandbox_root=sbx_root,
        )

    records = exec_store.get_by_request(request["request_id"])
    assert len(records) == 1
    assert records[0]["execution_performed"] is False
    assert records[0]["tests_passed"] is False
    assert records[0]["final_status"] == TestExecutionStatus.FAILED.value


# ---------------------------------------------------------------------------
# 5. Încercarea de execuție din rolul Coder/Tester și păstrarea NEVER_ALLOWED
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("role", ["coder", "tester", "opencode", "ai_agent"])
def test_coder_and_tester_roles_strictly_blocked_from_execution(env_22d, role):
    store = env_22d["approval_store"]
    request = env_22d["request"]
    gate = env_22d["gate"]
    exec_store = env_22d["exec_store"]
    sbx_root = env_22d["sbx_root"] / f"role_{role}"

    # 1. tests.execute remains in SecurityGate.NEVER_ALLOWED
    assert "tests.execute" in SecurityGate.NEVER_ALLOWED
    with pytest.raises(PermissionError, match="tests.execute blocat"):
        gate.authorize(Action("tests.execute", request["command"]), lambda _: True)

    # 2. Agent role cannot issue a ticket
    with pytest.raises(PermissionError, match="agenții AI|interzisă"):
        issue_execution_ticket(store, request, operation_id=f"op_{role}", gate=gate, caller_source=role)

    # 3. Even if a human issued a ticket, an agent role cannot execute it
    ticket = issue_execution_ticket(store, request, operation_id=f"op_human_for_{role}", gate=gate)
    sandbox = WindowsTestSandbox()
    with pytest.raises(PermissionError, match="agenții AI|interzisă"):
        sandbox.execute_approved_test(
            ticket,
            gate=gate,
            confirm=lambda _: True,
            execution_store=exec_store,
            sandbox_root=sbx_root,
            caller_source=role,
        )


# ---------------------------------------------------------------------------
# 6. Emergency Stop în timpul rulării
# ---------------------------------------------------------------------------

def test_emergency_stop_during_running_kills_process_and_marks_cancelled(env_22d, monkeypatch):
    workspace = env_22d["workspace"]
    test_file = env_22d["test_file"]
    db = env_22d["db"]
    store = env_22d["approval_store"]
    exec_store = env_22d["exec_store"]
    gate = env_22d["gate"]
    sbx_root = env_22d["sbx_root"] / "estop_run"

    # Write a slow test that sleeps for 12s unless terminated by Emergency Stop
    slow_code = (
        "import time, unittest\n"
        "class SlowTest(unittest.TestCase):\n"
        "    def test_wait(self):\n"
        "        time.sleep(12)\n"
    )
    test_file.write_text(slow_code, encoding="utf-8")
    req = policy.create_test_approval_request(workspace, policy.ALLOWED_TEST_FILE, policy.ALLOWED_COMMAND)
    assert store.register(req)
    policy.approve_registered_test_request(store, req, "APROB EXECUTIA TESTELOR", req["request_id"])

    token = CancellationToken()
    running_event = threading.Event()

    def on_publish(event):
        data = event.get("test_execution", {})
        if data.get("status") == TestExecutionStatus.RUNNING.value:
            running_event.set()

    token.publish = on_publish
    ticket = issue_execution_ticket(store, req, operation_id="op_estop_live", gate=gate, token=token)
    sandbox = WindowsTestSandbox()
    result_holder = []

    def run_worker():
        rep = sandbox.execute_approved_test(
            ticket,
            gate=gate,
            confirm=lambda _: True,
            token=token,
            execution_store=exec_store,
            sandbox_root=sbx_root,
            limits=SandboxLimits(cpu_percent=25, memory_bytes=256 * 1024 * 1024, wall_seconds=15),
        )
        result_holder.append(rep)

    worker = threading.Thread(target=run_worker)
    started = time.monotonic()
    worker.start()

    assert running_event.wait(timeout=15), "Sandbox process did not reach Running state"
    time.sleep(0.15)
    gate.stop()
    token.cancel()

    worker.join(timeout=10)
    elapsed = time.monotonic() - started
    assert not worker.is_alive()
    assert elapsed < 10.0  # Terminated by Emergency Stop well before 12s sleep / 15s timeout

    assert len(result_holder) == 1
    rep = result_holder[0]
    assert rep.final_status == TestExecutionStatus.CANCELLED
    assert rep.tests_passed is False

    saved = exec_store.get(rep.execution_id)
    assert saved["final_status"] == TestExecutionStatus.CANCELLED.value
    assert saved["tests_passed"] is False
    assert list((sbx_root / "runs").iterdir()) == []
    assert list((sbx_root / "profiles").glob("*.profile")) == []


# ---------------------------------------------------------------------------
# 7. Refuzul dacă izolarea Windows nu poate fi verificată
# ---------------------------------------------------------------------------

def test_refusal_when_windows_isolation_cannot_be_verified(env_22d):
    store = env_22d["approval_store"]
    request = env_22d["request"]
    gate = env_22d["gate"]
    exec_store = env_22d["exec_store"]
    sbx_root = env_22d["sbx_root"] / "no_iso"

    ticket = issue_execution_ticket(store, request, operation_id="op_no_iso", gate=gate)
    broken_sandbox = WindowsTestSandbox(
        probe=lambda: SandboxCapabilities("win32", False, ("Win32 APIs unavailable",))
    )

    with pytest.raises(PermissionError, match="sandbox nu sunt disponibile"):
        broken_sandbox.execute_approved_test(
            ticket,
            gate=gate,
            confirm=lambda _: True,
            execution_store=exec_store,
            sandbox_root=sbx_root,
        )

    records = exec_store.get_by_request(request["request_id"])
    assert len(records) == 1
    assert records[0]["final_status"] == TestExecutionStatus.ISOLATION_FAILED.value
    assert records[0]["execution_performed"] is False
    assert records[0]["tests_passed"] is False


# ---------------------------------------------------------------------------
# 8, 9, 10. Curățare, persistență SQLite și comportament la repornirea JARVIS
# ---------------------------------------------------------------------------

def test_cleanup_persistence_and_jarvis_restart_behavior(app, env_22d):
    tmp_path = env_22d["tmp_path"]
    db_path = env_22d["db"].path
    request = env_22d["request"]
    sbx_root = env_22d["sbx_root"] / "restart_check"

    # Simulate JARVIS restart #1: approval was saved before restart -> new MainWindow sees valid approval
    db1 = Database(db_path)
    db1.initialize()
    ctrl1 = Controller(Settings(tmp_path), db1, SimpleNamespace(chat=lambda m: "ok"), SecurityGate())
    win1 = MainWindow(ctrl1)
    win1.show()
    until(app, lambda: win1.history_loaded and win1.worker is None)
    assert win1.execute_approved_button.isEnabled() is True
    assert win1.test_execution_state == TestExecutionStatus.APPROVED.value

    # Issue a ticket in process #1, then simulate process restart (new HMAC key & empty in-memory registry)
    store1 = ApprovalStore(db1)
    ticket_before_restart = issue_execution_ticket(
        store1, request, operation_id="op_pre_restart", gate=ctrl1.gate
    )
    win1.close()
    app.processEvents()

    reset_ticket_key_for_restart_test()

    # Pre-restart ticket must be rejected after restart
    db2 = Database(db_path)
    db2.initialize()
    gate2 = SecurityGate()
    exec_store2 = ExecutionStore(db2)
    exec_store2.initialize()
    with pytest.raises(PermissionError, match="neautentificat|falsificat"):
        WindowsTestSandbox().execute_approved_test(
            ticket_before_restart,
            gate=gate2,
            confirm=lambda _: True,
            execution_store=exec_store2,
            sandbox_root=sbx_root,
        )

    # Also simulate an interrupted 'Running' execution left in SQLite before restart
    exec_store2.record_state(
        "f" * 32,
        request_id=request["request_id"],
        workspace=request["workspace"],
        test_file=request["test_file"],
        command=request["command"],
        sha256=request["sha256"],
        status=TestExecutionStatus.RUNNING,
    )

    ctrl2 = Controller(Settings(tmp_path), db2, SimpleNamespace(chat=lambda m: "ok"), gate2)
    win2 = MainWindow(ctrl2)
    win2.show()
    until(app, lambda: win2.history_loaded and win2.worker is None)

    # Because the approval was already consumed before restart, the button is disabled on restart!
    assert win2.execute_approved_button.isEnabled() is False
    # And the interrupted 'Running' execution was reconciled to 'Failed' on startup!
    reconciled = exec_store2.get("f" * 32)
    assert reconciled["final_status"] == TestExecutionStatus.FAILED.value
    assert reconciled["tests_passed"] is False
    win2.close()
    app.processEvents()

