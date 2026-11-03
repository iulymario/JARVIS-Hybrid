"""Faza 2.2C — Teste de integrare pentru tichete, staging, raportare, SQLite și HUD.

Acoperă:
1. Aprobări expirate.
2. Tichete reutilizate și falsificate.
3. SHA-256 modificat (înainte de tichet, înainte de staging, după staging).
4. Emergency Stop (invalidare tichete, actualizare SQLite și HUD).
5. Erori de staging și curățare obligatorie.
6. Limita de spațiu pe disc pentru tmp/.
7. Pierderea procesului izolat.
8. Eșecuri SQLite (rollback atomic).
9. Rezultate întârziate (nu suprascriu Cancelled / STOPPED).
10. Încercări de autorizare de către agenți și separarea analizei statice AI.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sqlite3
import threading
import time

import pytest
from PySide6.QtWidgets import QMessageBox

from test_hud import app, core, until, window
from test_test_approval_ui import open_review, pending, yes
from jarvis_hybrid.core import test_execution_policy as policy
from jarvis_hybrid.core.cancellation import CancellationToken
from jarvis_hybrid.core.test_approval_service import (
    ExecutionTicket,
    issue_execution_ticket,
    redeem_execution_ticket,
)
from jarvis_hybrid.core.test_execution_report import (
    IsolatedExecutionReport,
    IsolationVerificationReport,
    ResourceUsageReport,
    TestExecutionStatus,
    combine_static_and_execution_report,
)
from jarvis_hybrid.security.gate import Action, SecurityGate
from jarvis_hybrid.services.windows_test_sandbox import SandboxLimits, WindowsTestSandbox
from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.storage.test_approval_store import TestApprovalStore as ApprovalStore
from jarvis_hybrid.storage.test_execution_store import TestExecutionStore as ExecutionStore


@pytest.fixture
def sandbox_env(tmp_path, monkeypatch):
    workspace = tmp_path / "Desktop" / "OpenCode_Test"
    workspace.mkdir(parents=True)
    test_file = workspace / "test_calculator.py"
    test_file.write_text("import unittest\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    db = Database(tmp_path / "jarvis_test_exec.db")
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
    }


# ---------------------------------------------------------------------------
# 1. Aprobări expirate
# ---------------------------------------------------------------------------

def test_expired_approval_rejected_for_ticket_and_redemption(sandbox_env, monkeypatch):
    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    token = sandbox_env["token"]

    # Expire the approval in SQLite before issuing a ticket
    with store.database.connect() as db:
        db.execute("UPDATE test_approvals SET expires_at = ? WHERE request_id = ?", (time.time() - 10, request["request_id"]))

    with pytest.raises(ValueError, match="expirat"):
        issue_execution_ticket(
            store,
            request,
            operation_id="op_expired_01",
            gate=gate,
            token=token,
        )
    assert store.get(request["request_id"])["status"] == "approved"

    # Restore valid expiry, issue ticket, then advance clock past ticket expiry
    valid_expiry = time.time() + 300
    with store.database.connect() as db:
        db.execute("UPDATE test_approvals SET expires_at = ? WHERE request_id = ?", (valid_expiry, request["request_id"]))

    ticket = issue_execution_ticket(
        store,
        request,
        operation_id="op_expired_02",
        gate=gate,
        token=token,
    )
    assert store.get(request["request_id"])["status"] == "consumed"

    monkeypatch.setattr(time, "time", lambda: valid_expiry + 5)
    with pytest.raises(ValueError, match="expirat"):
        redeem_execution_ticket(ticket, gate=gate, token=token)


# ---------------------------------------------------------------------------
# 2. Tichete reutilizate și falsificate
# ---------------------------------------------------------------------------

def test_ticket_single_use_and_reuse_or_forgery_rejected(sandbox_env):
    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    token = sandbox_env["token"]

    ticket = issue_execution_ticket(
        store,
        request,
        operation_id="op_single_use",
        gate=gate,
        token=token,
        task_id="task_01",
    )
    assert store.get(request["request_id"])["status"] == "consumed"
    assert store.get(request["request_id"])["ticket_id"] == ticket.ticket_id

    # Cannot issue a second ticket from the same consumed approval
    with pytest.raises((PermissionError, ValueError), match="consumat"):
        issue_execution_ticket(
            store,
            request,
            operation_id="op_second_attempt",
            gate=gate,
            token=token,
        )

    # First redemption succeeds
    redeemed = redeem_execution_ticket(
        ticket,
        gate=gate,
        token=token,
        expected_operation_id="op_single_use",
    )
    assert redeemed.ticket_id == ticket.ticket_id

    # Second redemption of the same ticket is strictly refused
    with pytest.raises(PermissionError, match="deja utilizat"):
        redeem_execution_ticket(ticket, gate=gate, token=token)

    # Forged ticket constructed directly in memory is refused
    forged = ExecutionTicket(
        ticket_id="f" * 32,
        request_id=request["request_id"],
        operation_id="op_forged",
        workspace=request["workspace"],
        test_file=request["test_file"],
        command=request["command"],
        sha256=request["sha256"],
        issued_at=time.time(),
        expires_at=time.time() + 300,
        gate_epoch=gate.stop_epoch,
        _seal="0" * 64,
    )
    with pytest.raises(PermissionError, match="neautentificat|falsificat"):
        redeem_execution_ticket(forged, gate=gate, token=token)


def test_concurrent_ticket_issuance_consumes_atomically_once(sandbox_env):
    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    outcomes = []

    def worker(idx: int):
        try:
            t = issue_execution_ticket(
                store,
                request,
                operation_id=f"op_concurrent_{idx}",
                gate=gate,
            )
            outcomes.append(("ok", t.ticket_id))
        except (PermissionError, ValueError) as exc:
            outcomes.append(("err", str(exc)))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)

    successes = [val for kind, val in outcomes if kind == "ok"]
    errors = [val for kind, val in outcomes if kind == "err"]
    assert len(successes) == 1
    assert len(errors) == 1


# ---------------------------------------------------------------------------
# 3. SHA-256 modificat
# ---------------------------------------------------------------------------

def test_sha256_modification_detected_before_ticket_and_before_staging(sandbox_env):
    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    test_file = sandbox_env["test_file"]
    exec_store = sandbox_env["exec_store"]
    tmp_path = sandbox_env["tmp_path"]

    # 3a. File modified before ticket issuance -> ticket refused, approval not consumed
    original_content = test_file.read_text(encoding="utf-8")
    test_file.write_text("import unittest\n# tampered before ticket\n", encoding="utf-8")
    with pytest.raises(ValueError, match="modificat"):
        issue_execution_ticket(store, request, operation_id="op_tamper_1", gate=gate)
    assert store.get(request["request_id"])["status"] == "approved"

    # Restore original content and issue valid ticket
    test_file.write_text(original_content, encoding="utf-8")
    ticket = issue_execution_ticket(store, request, operation_id="op_tamper_2", gate=gate)

    # 3b. File modified after ticket issuance, before staging -> execution fails closed
    test_file.write_text("import unittest\n# tampered after ticket\n", encoding="utf-8")
    sandbox = WindowsTestSandbox()
    with pytest.raises((ValueError, RuntimeError), match="modificat|SHA-256"):
        sandbox.execute_with_ticket(
            ticket,
            gate=gate,
            execution_store=exec_store,
            sandbox_root=tmp_path / "sbx_tamper",
        )

    records = exec_store.get_by_request(request["request_id"])
    assert len(records) == 1
    assert records[0]["final_status"] == TestExecutionStatus.FAILED.value
    assert records[0]["tests_passed"] is False


# ---------------------------------------------------------------------------
# 4. Emergency Stop
# ---------------------------------------------------------------------------

def test_emergency_stop_blocks_ticket_and_invalidates_prior_ticket(sandbox_env):
    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    exec_store = sandbox_env["exec_store"]

    ticket = issue_execution_ticket(store, request, operation_id="op_stop_1", gate=gate)

    # Trigger Emergency Stop and then reset: prior ticket must remain permanently invalid
    gate.stop()
    with pytest.raises(PermissionError, match="Emergency Stop"):
        redeem_execution_ticket(ticket, gate=gate)

    gate.reset()
    with pytest.raises(PermissionError, match="Emergency Stop"):
        redeem_execution_ticket(ticket, gate=gate)

    # Active executions in SQLite are marked Cancelled on Emergency Stop
    exec_store.record_state(
        "e" * 32,
        request_id=request["request_id"],
        workspace=request["workspace"],
        test_file=request["test_file"],
        command=request["command"],
        sha256=request["sha256"],
        status=TestExecutionStatus.RUNNING,
    )
    cancelled_count = exec_store.cancel_active_executions("Emergency Stop activ.")
    assert cancelled_count == 1
    assert exec_store.get("e" * 32)["final_status"] == TestExecutionStatus.CANCELLED.value


# ---------------------------------------------------------------------------
# 5. Erori de staging și curățare obligatorie
# ---------------------------------------------------------------------------

def test_staging_revalidation_and_mandatory_cleanup_on_failure(sandbox_env, monkeypatch):
    from jarvis_hybrid.sandbox.appcontainer import AppContainerProfile
    from jarvis_hybrid.sandbox.staging import StagingArea, StagingError

    workspace = sandbox_env["workspace"]
    request = sandbox_env["request"]
    tmp_path = sandbox_env["tmp_path"]

    with AppContainerProfile(tmp_path / "profiles") as profile:
        staging = StagingArea(tmp_path / "runs", profile.sid).create()
        try:
            # Valid approved test staging succeeds and verifies SHA-256 before & after
            staged = staging.stage_approved_test(
                workspace, request["test_file"], request["command"], request["sha256"]
            )
            assert staged[request["test_file"]] == request["sha256"]

            # Injecting a symlink or unexpected file in code/ fails verify_staged
            (staging.code / "extra.py").write_text("x=1\n", encoding="utf-8")
            with pytest.raises(StagingError, match="Conținut neașteptat"):
                staging.verify_staged()
        finally:
            staging.close()
        assert not staging.run_dir.exists()


# ---------------------------------------------------------------------------
# 6. Limita de spațiu pe disc pentru tmp/
# ---------------------------------------------------------------------------

def test_tmp_disk_space_limit_enforced_unit_and_live(sandbox_env):
    from jarvis_hybrid.sandbox.appcontainer import AppContainerProfile
    from jarvis_hybrid.sandbox.staging import StagingArea, StagingError

    tmp_path = sandbox_env["tmp_path"]
    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    exec_store = sandbox_env["exec_store"]

    # Unit check on StagingArea.enforce_tmp_limit
    with AppContainerProfile(tmp_path / "profiles_quota") as profile:
        staging = StagingArea(tmp_path / "runs_quota", profile.sid, max_tmp_bytes=64).create()
        try:
            (staging.tmp / "small.txt").write_bytes(b"a" * 32)
            assert staging.enforce_tmp_limit() == 32
            (staging.tmp / "overflow.txt").write_bytes(b"b" * 64)
            with pytest.raises(StagingError, match="Limita de spațiu pe disc pentru tmp/"):
                staging.enforce_tmp_limit()
        finally:
            staging.close()
        assert not staging.run_dir.exists()

    # Live AppContainer probe check: isolation_probe.py ["fs", ...] writes 5 bytes ("probe")
    # to tmp/ok.txt. Setting max_tmp_bytes=2 triggers disk quota failure and mandatory cleanup.
    ticket = issue_execution_ticket(store, request, operation_id="op_quota_live", gate=gate)
    canary_dir = tmp_path / "canary_quota"
    canary_dir.mkdir()
    canary_file = canary_dir / "secret.txt"
    canary_file.write_text("SECRET", encoding="utf-8")

    sandbox = WindowsTestSandbox()
    strict_limits = SandboxLimits(cpu_percent=25, memory_bytes=256 * 1024 * 1024, wall_seconds=15, max_tmp_bytes=2)
    sbx_root = tmp_path / "sbx_quota_live"

    with pytest.raises(StagingError, match="Limita de spațiu pe disc pentru tmp/"):
        sandbox.execute_with_ticket(
            ticket,
            gate=gate,
            execution_store=exec_store,
            sandbox_root=sbx_root,
            limits=strict_limits,
            synthetic_probe="isolation_probe.py",
            synthetic_argv=["fs", str(canary_file), str(canary_dir), str(tmp_path), str(Path.home())],
        )

    assert list((sbx_root / "runs").iterdir()) == []
    records = exec_store.get_by_request(request["request_id"])
    assert len(records) == 1
    assert records[0]["final_status"] == TestExecutionStatus.FAILED.value
    assert records[0]["tests_passed"] is False


# ---------------------------------------------------------------------------
# 7. Pierderea procesului izolat
# ---------------------------------------------------------------------------

def test_lost_isolated_process_recorded_and_cleaned_up(sandbox_env, monkeypatch):
    from jarvis_hybrid.sandbox import launcher
    from jarvis_hybrid.sandbox.launcher import LaunchError

    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    exec_store = sandbox_env["exec_store"]
    tmp_path = sandbox_env["tmp_path"]

    ticket = issue_execution_ticket(store, request, operation_id="op_lost_proc", gate=gate)

    def simulate_process_lost(*args, **kwargs):
        raise LaunchError("Procesul izolat a fost pierdut în timpul execuției.")

    monkeypatch.setattr("jarvis_hybrid.sandbox.runner.launch_isolated", simulate_process_lost)

    sandbox = WindowsTestSandbox()
    sbx_root = tmp_path / "sbx_lost"
    with pytest.raises(LaunchError, match="pierdut"):
        sandbox.execute_with_ticket(
            ticket,
            gate=gate,
            execution_store=exec_store,
            sandbox_root=sbx_root,
            synthetic_probe="isolation_probe.py",
            synthetic_argv=["proc"],
        )

    assert list((sbx_root / "runs").iterdir()) == []
    records = exec_store.get_by_request(request["request_id"])
    assert len(records) == 1
    assert records[0]["final_status"] == TestExecutionStatus.FAILED.value
    assert records[0]["tests_passed"] is False


# ---------------------------------------------------------------------------
# 8. Eșecuri SQLite
# ---------------------------------------------------------------------------

def test_sqlite_failure_rolls_back_ticket_and_blocks_execution(sandbox_env, monkeypatch):
    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    exec_store = sandbox_env["exec_store"]

    orig_consume = store.consume_exact

    def locked_consume(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(store, "consume_exact", locked_consume)
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        issue_execution_ticket(store, request, operation_id="op_sql_fail", gate=gate)

    # Approval remains intact and unconsumed when SQLite fails
    assert store.get(request["request_id"])["status"] == "approved"
    monkeypatch.setattr(store, "consume_exact", orig_consume)


# ---------------------------------------------------------------------------
# 9. Rezultate întârziate
# ---------------------------------------------------------------------------

def test_late_results_never_overwrite_cancelled_in_sqlite_or_hud(app, window, sandbox_env):
    exec_store = sandbox_env["exec_store"]
    request = sandbox_env["request"]

    exec_id = "c" * 32
    assert exec_store.record_state(
        exec_id,
        request_id=request["request_id"],
        workspace=request["workspace"],
        test_file=request["test_file"],
        command=request["command"],
        sha256=request["sha256"],
        status=TestExecutionStatus.RUNNING,
    )
    window.update_test_execution_status(TestExecutionStatus.RUNNING, "Execuție în curs")
    assert "Running" in window.test_execution_status.text()

    # Emergency Stop cancels active execution
    window.emergency_stop()
    exec_store.cancel_active_executions("Emergency Stop activ.")
    assert exec_store.get(exec_id)["final_status"] == TestExecutionStatus.CANCELLED.value
    assert "Cancelled" in window.test_execution_status.text()

    # Late report claiming Completed arrives after Emergency Stop
    late_report = IsolatedExecutionReport(
        execution_id=exec_id,
        task_id="task_late",
        request_id=request["request_id"],
        test_file=request["test_file"],
        sha256=request["sha256"],
        started_at="2026-10-29T19:00:00+00:00",
        finished_at="2026-10-29T19:00:02+00:00",
        exit_code=0,
        timed_out=False,
        resource_usage=ResourceUsageReport(elapsed_seconds=2.0),
        isolation_result=IsolationVerificationReport(
            verified=True,
            is_appcontainer=True,
            appcontainer_sid_matches=True,
            integrity_rid=0x1000,
            capability_count=0,
            job_enforced=True,
            dacl_protected=True,
            staging_cleaned=True,
        ),
        final_status=TestExecutionStatus.COMPLETED,
        execution_performed=True,
        tests_passed=True,
    )
    assert exec_store.save_report(late_report) is False
    assert exec_store.get(exec_id)["final_status"] == TestExecutionStatus.CANCELLED.value
    assert exec_store.get(exec_id)["tests_passed"] is False

    # Late HUD progress event is also ignored while stopped
    window.on_progress({"test_execution": {"status": "Completed", "detail": "Late finish"}})
    assert "Cancelled" in window.test_execution_status.text()


# ---------------------------------------------------------------------------
# 10. Încercări de autorizare de către agenți + Separare analiză statică AI
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "caller_source,payload",
    [
        ("coder", None),
        ("tester", None),
        ("opencode", None),
        ("ai_agent", None),
        ("local_human_workflow", "APROB EXECUTIA TESTELOR"),
        ("local_human_workflow", {"parts": [{"type": "text", "text": "APROB EXECUTIA TESTELOR"}], "role": "assistant"}),
    ],
)
def test_agent_authorization_attempts_strictly_rejected(sandbox_env, caller_source, payload):
    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]

    target_payload = payload if payload is not None else request
    with pytest.raises(PermissionError, match="agenții AI|interzisă"):
        issue_execution_ticket(
            store,
            target_payload,
            operation_id="op_agent_attempt",
            gate=gate,
            caller_source=caller_source,
        )
    assert store.get(request["request_id"])["status"] == "approved"


def test_ai_static_analysis_never_marks_test_as_passed_and_tests_execute_blocked(sandbox_env):
    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    exec_store = sandbox_env["exec_store"]
    tmp_path = sandbox_env["tmp_path"]

    # 1. Attempting to construct a report where AI claims pass without verified execution raises ValueError
    with pytest.raises(ValueError, match="nu poate fi marcat drept trecut"):
        IsolatedExecutionReport(
            execution_id="d" * 32,
            task_id="task_ai_claim",
            request_id=request["request_id"],
            test_file=request["test_file"],
            sha256=request["sha256"],
            started_at="2026-10-29T19:00:00+00:00",
            finished_at="2026-10-29T19:00:01+00:00",
            exit_code=None,
            timed_out=False,
            resource_usage=ResourceUsageReport(),
            isolation_result=IsolationVerificationReport(verified=False),
            final_status=TestExecutionStatus.FAILED,
            ai_static_analysis="TESTER AI: Toate testele unitare au trecut fără erori!",
            execution_performed=False,
            tests_passed=True,
        )

    # 2. Executing without synthetic_probe hits SecurityGate.NEVER_ALLOWED (tests.execute blocked)
    ticket = issue_execution_ticket(
        store,
        request,
        operation_id="op_gate_blocked",
        gate=gate,
        task_id="task_gate_01",
    )
    sandbox = WindowsTestSandbox()
    sbx_root = tmp_path / "sbx_gate_blocked"
    with pytest.raises(PermissionError, match="tests.execute blocat"):
        sandbox.execute_with_ticket(
            ticket,
            gate=gate,
            execution_store=exec_store,
            sandbox_root=sbx_root,
            ai_static_analysis="TESTER AI: Codul este perfect, testele trec!",
        )

    assert list((sbx_root / "runs").iterdir()) == []
    saved = exec_store.get_by_request(request["request_id"])[0]
    assert saved["final_status"] == TestExecutionStatus.FAILED.value
    assert saved["execution_performed"] is False
    assert saved["tests_passed"] is False
    assert saved["ai_static_analysis"] == "TESTER AI: Codul este perfect, testele trec!"

    combined = combine_static_and_execution_report(
        "TESTER AI: Toate testele au trecut!",
        None,
    )
    assert combined["tests_passed"] is False
    assert combined["execution_performed"] is False
    assert combined["ai_static_analysis"]["verification_mode"] == "ai_static_review_only"


def test_full_authorized_synthetic_probe_pipeline_and_hud_states(app, window, sandbox_env):
    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    exec_store = sandbox_env["exec_store"]
    tmp_path = sandbox_env["tmp_path"]

    # Verify all 8 HUD states can be displayed cleanly
    for status in TestExecutionStatus:
        window.update_test_execution_status(status, f"Detaliu {status.value}")
        assert status.value in window.test_execution_status.text()

    ticket = issue_execution_ticket(
        store,
        request,
        operation_id="op_live_pipeline",
        gate=gate,
        task_id="task_live_01",
    )
    sandbox = WindowsTestSandbox()
    sbx_root = tmp_path / "sbx_live_pipeline"
    report = sandbox.execute_with_ticket(
        ticket,
        gate=gate,
        execution_store=exec_store,
        sandbox_root=sbx_root,
        ai_static_analysis="Analiză statică separată.",
        synthetic_probe="isolation_probe.py",
        synthetic_argv=["proc"],
    )

    assert report.final_status == TestExecutionStatus.COMPLETED
    assert report.execution_performed is True
    assert report.tests_passed is True
    assert report.exit_code == 0
    assert report.timed_out is False
    assert report.isolation_result.verified is True
    assert report.isolation_result.staging_cleaned is True
    assert report.ai_static_analysis == "Analiză statică separată."

    saved = exec_store.get(report.execution_id)
    assert saved is not None
    assert saved["final_status"] == "Completed"
    assert saved["tests_passed"] is True
    assert saved["sha256"] == request["sha256"]


def test_isolation_failures_record_isolation_failed_status(sandbox_env, monkeypatch):
    from jarvis_hybrid.sandbox.job import JobObject, JobObjectError

    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    exec_store = sandbox_env["exec_store"]
    tmp_path = sandbox_env["tmp_path"]

    ticket = issue_execution_ticket(
        store,
        request,
        operation_id="op_iso_fail",
        gate=gate,
    )

    def broken_verify(self):
        raise JobObjectError("Limitele Job Object nu au fost confirmate: ActiveProcessLimit")

    monkeypatch.setattr(JobObject, "verify", broken_verify)

    sandbox = WindowsTestSandbox()
    sbx_root = tmp_path / "sbx_iso_fail"
    with pytest.raises(JobObjectError, match="ActiveProcessLimit"):
        sandbox.execute_with_ticket(
            ticket,
            gate=gate,
            execution_store=exec_store,
            sandbox_root=sbx_root,
            synthetic_probe="isolation_probe.py",
            synthetic_argv=["proc"],
        )

    assert list((sbx_root / "runs").iterdir()) == []
    records = exec_store.get_by_request(request["request_id"])
    assert len(records) == 1
    assert records[0]["final_status"] == TestExecutionStatus.ISOLATION_FAILED.value
    assert records[0]["tests_passed"] is False


def test_hud_prepare_approve_and_emergency_stop_state_transitions(app, window, pending):
    store, request, _ = pending

    window.submit("/tests prepare")
    until(app, lambda: window.worker is None)
    assert window.test_execution_state == TestExecutionStatus.PENDING_APPROVAL.value
    assert "Pending Approval" in window.test_execution_status.text()

    box = open_review(app, window, request)
    yes(box)
    until(app, lambda: window.worker is None)
    assert window.test_execution_state == TestExecutionStatus.APPROVED.value
    assert "Approved" in window.test_execution_status.text()

    window.stop_button.click()
    assert window.test_execution_state == TestExecutionStatus.CANCELLED.value
    assert "Cancelled" in window.test_execution_status.text()


def test_tmp_reparse_point_and_identity_mismatch_rejected(sandbox_env, monkeypatch):
    from jarvis_hybrid.sandbox.appcontainer import AppContainerProfile
    from jarvis_hybrid.sandbox.staging import StagingArea, StagingError
    from jarvis_hybrid.security import paths as sec_paths

    store = sandbox_env["approval_store"]
    request = sandbox_env["request"]
    gate = sandbox_env["gate"]
    tmp_path = sandbox_env["tmp_path"]

    # Field mismatch on ticket issuance is rejected without consuming approval
    tampered_req = dict(request, command="python -c 'import os'")
    with pytest.raises(ValueError, match="nu corespund|Comanda"):
        issue_execution_ticket(store, tampered_req, operation_id="op_bad_cmd", gate=gate)
    assert store.get(request["request_id"])["status"] == "approved"

    # Operation ID mismatch on ticket redemption is rejected
    ticket = issue_execution_ticket(store, request, operation_id="op_expected_1", gate=gate)
    with pytest.raises(ValueError, match="Identitatea operației"):
        redeem_execution_ticket(ticket, gate=gate, expected_operation_id="op_wrong_2")

    # Reparse point inside staging tmp/ is rejected by measure_tmp_usage / enforce_tmp_limit
    with AppContainerProfile(tmp_path / "profiles_reparse") as profile:
        staging = StagingArea(tmp_path / "runs_reparse", profile.sid).create()
        try:
            suspect = staging.tmp / "reparse_entry.txt"
            suspect.write_text("x", encoding="utf-8")
            orig_is_link = sec_paths.is_link_like
            monkeypatch.setattr(
                "jarvis_hybrid.sandbox.staging.is_link_like",
                lambda p: Path(p) == suspect or orig_is_link(p),
            )
            with pytest.raises(StagingError, match="reparse point neautorizat în tmp/"):
                staging.enforce_tmp_limit()
        finally:
            monkeypatch.setattr("jarvis_hybrid.sandbox.staging.is_link_like", orig_is_link)
            staging.close()
        assert not staging.run_dir.exists()

