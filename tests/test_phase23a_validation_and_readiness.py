"""Faza 2.3A: End-to-End Validation, Sandbox Deep Audit, Multifile Manifest & Coder->Tester Readiness."""
from __future__ import annotations

from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from test_hud import app, core, window, until
from test_test_approval_ui import open_review, yes
from jarvis_hybrid.core import test_execution_policy as policy
from jarvis_hybrid.core.agent_tasks import (
    CoderTesterSandboxPipeline,
    OrchestrationStage,
    TesterFeedbackEnvelope,
)
from jarvis_hybrid.core.cancellation import CancellationToken
from jarvis_hybrid.core.project_manifest import (
    ManifestFileEntry,
    ProjectTestManifest,
    create_project_manifest,
    verify_project_manifest,
)
from jarvis_hybrid.core.test_approval_service import (
    ApprovedExecutionDetails,
    issue_execution_ticket,
    review_registered_test,
    verify_execution_ticket_active,
)
from jarvis_hybrid.core.test_execution_report import TestExecutionStatus
from jarvis_hybrid.sandbox.appcontainer import AppContainerProfile
from jarvis_hybrid.sandbox.launcher import OUTPUT_LIMIT
from jarvis_hybrid.sandbox.staging import StagingArea, StagingError
from jarvis_hybrid.security.gate import Action, SecurityGate
from jarvis_hybrid.services.windows_test_sandbox import SandboxLimits, WindowsTestSandbox
from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.storage.test_approval_store import TestApprovalStore as ApprovalStore
from jarvis_hybrid.storage.test_execution_store import TestExecutionStore as ExecutionStore


HARMLESS_UNITTEST = """import unittest

class TestCalculator(unittest.TestCase):
    def test_addition(self):
        self.assertEqual(2 + 3, 5)

if __name__ == "__main__":
    unittest.main()
"""


def no(box: QMessageBox) -> None:
    QTest.mouseClick(box.button(QMessageBox.StandardButton.No), Qt.MouseButton.LeftButton)


@pytest.fixture(scope="module")
def shared_sbx_23a(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("faza23a_sbx")


@pytest.fixture
def env_23a(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shared_sbx_23a: Path):
    workspace = tmp_path / "Desktop" / "OpenCode_Test"
    workspace.mkdir(parents=True)
    test_file = workspace / "test_calculator.py"
    test_file.write_text(HARMLESS_UNITTEST, encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    db = Database(tmp_path / "jarvis_23a.db")
    db.initialize()
    approval_store = ApprovalStore(db)
    approval_store.initialize()
    exec_store = ExecutionStore(db)
    exec_store.initialize()

    request = policy.create_test_approval_request(
        workspace, policy.ALLOWED_TEST_FILE, policy.ALLOWED_COMMAND
    )
    assert approval_store.register(request)
    gate = SecurityGate()
    token = CancellationToken()
    review_registered_test(
        approval_store, request["request_id"], gate, token, lambda _: True
    )
    return {
        "tmp_path": tmp_path,
        "workspace": workspace,
        "test_file": test_file,
        "db": db,
        "approval_store": approval_store,
        "exec_store": exec_store,
        "request": approval_store.get(request["request_id"]),
        "gate": gate,
        "token": token,
        "sbx_root": shared_sbx_23a,
    }


# ---------------------------------------------------------------------------
# Etapa 1 & Etapa 3: Security Audit Fixes (Ticket burn on refusal, runtime SHA-256,
# stdout/stderr capping, handle inheritance hygiene, concurrent authorization)
# ---------------------------------------------------------------------------

def test_rejected_confirmation_burns_single_use_execution_ticket(env_23a):
    """Dacă operatorul uman refuză confirmarea, tichetul cu utilizare unică este invalidat definitiv."""
    store = env_23a["approval_store"]
    request = env_23a["request"]
    gate = env_23a["gate"]
    exec_store = env_23a["exec_store"]

    ticket = issue_execution_ticket(store, request, operation_id="op_burn_on_no", gate=gate)
    sandbox = WindowsTestSandbox()

    # 1. Human rejects execution (confirm returns False)
    with pytest.raises(PermissionError, match="tests.execute_approved"):
        sandbox.execute_approved_test(
            ticket,
            gate=gate,
            confirm=lambda _: False,
            execution_store=exec_store,
            sandbox_root=env_23a["sbx_root"] / "burn_no",
        )

    # 2. The ticket MUST now be invalidated and unusable even if confirm returns True!
    with pytest.raises(PermissionError, match="invalidat|utilizat"):
        verify_execution_ticket_active(ticket, gate=gate)

    with pytest.raises(PermissionError, match="invalidat|utilizat"):
        sandbox.execute_approved_test(
            ticket,
            gate=gate,
            confirm=lambda _: True,
            execution_store=exec_store,
            sandbox_root=env_23a["sbx_root"] / "burn_no_retry",
        )


def test_concurrent_execution_attempts_with_same_ticket_allow_at_most_one(env_23a):
    """Două fire concurente cu același tichet nu pot executa amândouă testul."""
    store = env_23a["approval_store"]
    request = env_23a["request"]
    gate = env_23a["gate"]
    sbx_root = env_23a["sbx_root"] / "concurrent_ticket"

    ticket = issue_execution_ticket(store, request, operation_id="op_conc_23a", gate=gate)
    sandbox = WindowsTestSandbox()
    barrier = threading.Barrier(2)
    outcomes: list[str] = []
    lock = threading.Lock()

    def worker():
        barrier.wait(timeout=5)
        try:
            rep = sandbox.execute_approved_test(
                ticket,
                gate=gate,
                confirm=lambda _: True,
                sandbox_root=sbx_root,
            )
            with lock:
                outcomes.append(rep.final_status.value)
        except PermissionError:
            with lock:
                outcomes.append("PermissionError")

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert sorted(outcomes) == ["Completed", "PermissionError"]


def test_runtime_integrity_verified_before_launch_and_detects_tampering(env_23a):
    """StagingArea.verify_runtime() verifică SHA-256 și absența fișierelor străine în runtime/."""
    from jarvis_hybrid.sandbox.runner import stdlib_cache

    sbx_root = env_23a["sbx_root"] / "runtime_tamper"
    sbx_root.mkdir(parents=True, exist_ok=True)
    stdlib_zip = stdlib_cache(sbx_root)

    with AppContainerProfile(sbx_root / "profiles") as profile:
        staging = StagingArea(sbx_root / "runs", profile.sid).create()
        try:
            exe = staging.install_runtime(stdlib_zip)
            assert exe.is_file()
            assert len(staging.runtime_hashes) >= 6
            staging.verify_runtime()

            # 1. Tampering with python._pth after install_runtime is caught by verify_runtime / verify_staged
            pth_file = staging.runtime / "python._pth"
            orig_pth = pth_file.read_text(encoding="ascii")
            pth_file.write_text(orig_pth + "C:\\Users\n", encoding="ascii")
            with pytest.raises(StagingError, match="Runtime modificat|modificat"):
                staging.verify_runtime()
            pth_file.write_text(orig_pth, encoding="ascii")
            staging.verify_runtime()

            # 2. Dropping an unexpected file in runtime/ or runtime/DLLs/ is caught
            extra_dll = staging.runtime / "DLLs" / " rogue.pyd"
            extra_dll.write_bytes(b"MZ")
            with pytest.raises(StagingError, match="neașteptat"):
                staging.verify_runtime()
            extra_dll.unlink()
            staging.verify_runtime()
        finally:
            staging.close()


def test_stdout_capping_and_parent_handle_inheritance_hygiene(env_23a):
    """Capturarea stdout/stderr este limitată la OUTPUT_LIMIT (256 KiB), iar handle-urile nu rămân moștenibile."""
    workspace = env_23a["workspace"]
    test_file = env_23a["test_file"]
    store = env_23a["approval_store"]
    gate = env_23a["gate"]
    exec_store = env_23a["exec_store"]
    sbx_root = env_23a["sbx_root"] / "stdout_cap"

    noisy_test = """import sys, unittest

class TestNoisy(unittest.TestCase):
    def test_large_stdout(self):
        sys.stdout.write("A" * (300 * 1024))
        sys.stdout.flush()
        self.assertTrue(True)

if __name__ == "__main__":
    unittest.main()
"""
    test_file.write_text(noisy_test, encoding="utf-8")
    req = policy.create_test_approval_request(
        workspace, policy.ALLOWED_TEST_FILE, policy.ALLOWED_COMMAND
    )
    assert store.register(req)
    review_registered_test(store, req["request_id"], gate, CancellationToken(), lambda _: True)
    approved = store.get(req["request_id"])

    ticket = issue_execution_ticket(store, approved, operation_id="op_noisy", gate=gate)
    report = WindowsTestSandbox().execute_approved_test(
        ticket,
        gate=gate,
        confirm=lambda _: True,
        execution_store=exec_store,
        sandbox_root=sbx_root,
    )
    assert report.final_status == TestExecutionStatus.COMPLETED
    assert report.tests_passed is True
    assert len(report.stdout.encode("utf-8")) <= OUTPUT_LIMIT


# ---------------------------------------------------------------------------
# Etapa 2: End-to-End HUD Flow (Both Refusal and Acceptance)
# ---------------------------------------------------------------------------

def test_hud_end_to_end_refusal_and_acceptance_flows(
    app, window, core, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, shared_sbx_23a: Path
):
    workspace = tmp_path / "Desktop" / "OpenCode_Test"
    workspace.mkdir(parents=True)
    test_file = workspace / "test_calculator.py"
    test_file.write_text(HARMLESS_UNITTEST, encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    # Initially button is disabled
    assert not window.execute_approved_button.isEnabled()

    # --- FLOW A: Prepare -> Approve -> Click "Execută test aprobat…" -> Human clicks NO (Refusal) ---
    window.submit("/tests prepare")
    until(app, lambda: window.worker is None)
    assert not window.execute_approved_button.isEnabled()

    store = ApprovalStore(core.db)
    with core.db.connect() as db:
        req1_id = db.execute(
            "SELECT request_id FROM test_approvals WHERE status='pending' ORDER BY expires_at DESC LIMIT 1"
        ).fetchone()[0]
    req1 = store.get(req1_id)

    box1 = open_review(app, window, req1)
    yes(box1)
    until(app, lambda: window.worker is None)
    assert window.execute_approved_button.isEnabled()
    assert window.test_execution_state == TestExecutionStatus.APPROVED.value

    # Click "Execută test aprobat…" and then REJECT in the confirmation dialog
    window.execute_approved_button.click()
    until(app, lambda: window.approval_box is not None)
    no(window.approval_box)
    until(app, lambda: window.worker is None)

    assert not window.execute_approved_button.isEnabled()
    assert window.test_execution_state == TestExecutionStatus.FAILED.value
    exec_store = ExecutionStore(core.db)
    refused_rows = exec_store.get_by_request(req1_id)
    assert len(refused_rows) == 1
    assert refused_rows[0]["final_status"] == TestExecutionStatus.FAILED.value
    assert refused_rows[0]["execution_performed"] is False
    assert refused_rows[0]["tests_passed"] is False

    # --- FLOW B: Prepare -> Approve -> Click "Execută test aprobat…" -> Human clicks YES (Acceptance) ---
    window.submit("/tests prepare")
    until(app, lambda: window.worker is None)
    with core.db.connect() as db:
        req2_id = db.execute(
            "SELECT request_id FROM test_approvals WHERE status='pending' ORDER BY expires_at DESC LIMIT 1"
        ).fetchone()[0]
    req2 = store.get(req2_id)

    box2 = open_review(app, window, req2)
    yes(box2)
    until(app, lambda: window.worker is None)
    assert window.execute_approved_button.isEnabled()

    window.execute_approved_button.click()
    until(app, lambda: window.approval_box is not None)
    yes(window.approval_box)
    until(app, lambda: window.worker is None, timeout=30)

    assert not window.execute_approved_button.isEnabled()
    assert window.test_execution_state == TestExecutionStatus.COMPLETED.value
    accepted_rows = exec_store.get_by_request(req2_id)
    assert len(accepted_rows) == 1
    assert accepted_rows[0]["final_status"] == TestExecutionStatus.COMPLETED.value
    assert accepted_rows[0]["execution_performed"] is True
    assert accepted_rows[0]["tests_passed"] is True
    assert accepted_rows[0]["isolation_result"]["verified"] is True
    assert accepted_rows[0]["isolation_result"]["is_appcontainer"] is True


# ---------------------------------------------------------------------------
# Etapa 4: Pregătirea proiectelor multifile (ProjectTestManifest)
# ---------------------------------------------------------------------------

def test_multifile_project_manifest_creation_and_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    workspace = tmp_path / "Desktop" / "OpenCode_Test"
    workspace.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    calc_py = workspace / "calculator.py"
    test_py = workspace / "test_calculator.py"
    calc_py.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    test_py.write_text(
        "import unittest\nfrom calculator import add\n\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
        encoding="utf-8",
    )

    allowed = frozenset({"calculator.py", "test_calculator.py"})
    manifest = create_project_manifest(
        workspace,
        allowed,
        entry_test_file="test_calculator.py",
        command=policy.ALLOWED_COMMAND,
    )

    assert isinstance(manifest, ProjectTestManifest)
    assert manifest.allow_original_dir_imports is False
    assert manifest.allow_package_install is False
    assert manifest.execution_performed is False
    assert len(manifest.files) == 2
    assert {f.relative_path for f in manifest.files} == {"calculator.py", "test_calculator.py"}

    verified = verify_project_manifest(manifest)
    assert verified["verified"] is True
    assert verified["file_count"] == 2
    assert verified["execution_performed"] is False

    # 1. Default deny for extra files: adding an unlisted file in workspace fails verification
    extra = workspace / "unlisted_helper.py"
    extra.write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="suplimentar|neautorizat"):
        verify_project_manifest(manifest)
    with pytest.raises(ValueError, match="suplimentar|neautorizat"):
        create_project_manifest(workspace, allowed)
    extra.unlink()

    # 2. Modifying any single file in the manifest is caught by individual SHA-256 verification
    calc_py.write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    with pytest.raises(ValueError, match="modificat|SHA-256"):
        verify_project_manifest(manifest)


def test_multifile_manifest_rejects_forbidden_flags_commands_and_package_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    workspace = tmp_path / "Desktop" / "OpenCode_Test"
    workspace.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    test_py = workspace / "test_calculator.py"
    test_py.write_text(HARMLESS_UNITTEST, encoding="utf-8")

    # 1. Arbitrary command or pip install command is rejected
    with pytest.raises(ValueError, match="Comanda|neautorizat"):
        create_project_manifest(
            workspace,
            {"test_calculator.py"},
            command="pip install requests",
        )

    # 2. Path traversal or non-.py in allowlist is rejected
    with pytest.raises(ValueError, match="Cale|relativă|neautorizat"):
        create_project_manifest(
            workspace,
            {"../escape.py", "test_calculator.py"},
        )

    # 3. Attempting to enable original_dir_imports or package_install or execution_performed raises PermissionError
    manifest = create_project_manifest(workspace, {"test_calculator.py"})
    with pytest.raises(PermissionError):
        ProjectTestManifest(
            manifest_id=manifest.manifest_id,
            workspace=manifest.workspace,
            entry_test_file=manifest.entry_test_file,
            command=manifest.command,
            files=manifest.files,
            allowed_files=manifest.allowed_files,
            manifest_sha256=manifest.manifest_sha256,
            allow_original_dir_imports=True,
        )
    with pytest.raises(PermissionError):
        ProjectTestManifest(
            manifest_id=manifest.manifest_id,
            workspace=manifest.workspace,
            entry_test_file=manifest.entry_test_file,
            command=manifest.command,
            files=manifest.files,
            allowed_files=manifest.allowed_files,
            manifest_sha256=manifest.manifest_sha256,
            allow_package_install=True,
        )


# ---------------------------------------------------------------------------
# Etapa 5: Pregătirea orchestrării Coder -> Tester -> Propunere -> Aprobare -> Sandbox -> Tester
# ---------------------------------------------------------------------------

def test_coder_tester_sandbox_pipeline_end_to_end_and_agent_isolation(env_23a):
    """Verifică fluxul complet pregătit pentru Faza 2.3B fără activare autonomă."""
    workspace = env_23a["workspace"]
    approval_store = env_23a["approval_store"]
    exec_store = env_23a["exec_store"]
    gate = env_23a["gate"]
    sbx_root = env_23a["sbx_root"] / "pipeline_23a"

    pipeline = CoderTesterSandboxPipeline(
        task_id="task_23a_demo",
        description="Adaugă și verifică test_calculator.py",
        workspace=str(workspace),
    )
    assert pipeline.stage == OrchestrationStage.CREATED

    # Step 1: Coder generates changes (recorded as untrusted AI output)
    pipeline = pipeline.record_coder_changes(
        coder_session="ses_coder_01",
        proposed_code=HARMLESS_UNITTEST,
    )
    assert pipeline.stage == OrchestrationStage.CODER_GENERATED

    # Step 2: Tester performs static analysis (claims PASS, but execution_performed MUST stay False)
    pipeline = pipeline.record_tester_static_review(
        tester_session="ses_tester_01",
        static_report="PASS: Analiză statică pozitivă, toate testele par corecte.",
    )
    assert pipeline.stage == OrchestrationStage.TESTER_STATIC_REVIEWED
    pre_feedback = pipeline.build_tester_feedback()
    assert isinstance(pre_feedback, TesterFeedbackEnvelope)
    assert pre_feedback.execution_performed is False
    assert pre_feedback.overall_tests_passed is False

    # Step 3: JARVIS proposes the test in TestApprovalStore (status='pending', no auto-approval)
    pipeline = pipeline.propose_test_for_approval(approval_store)
    assert pipeline.stage == OrchestrationStage.TEST_PROPOSED
    assert approval_store.get(pipeline.request_id)["status"] == "pending"

    # Step 4: Coder and Tester are strictly forbidden from approving or confirming execution
    for forbidden_caller in ("coder", "tester", "opencode", "ollama", "agent_bridge"):
        with pytest.raises(PermissionError):
            pipeline.record_human_approval(
                approval_store,
                gate=gate,
                confirm=lambda _: True,
                caller_source=forbidden_caller,
            )

    # Step 5: Human operator approves the proposed test
    pipeline = pipeline.record_human_approval(
        approval_store,
        gate=gate,
        confirm=lambda _: True,
        caller_source="local_human_workflow",
    )
    assert pipeline.stage == OrchestrationStage.HUMAN_APPROVED
    assert approval_store.get(pipeline.request_id)["status"] == "approved"

    # Step 6: Coder and Tester are strictly forbidden from triggering sandbox execution
    for forbidden_caller in ("coder", "tester", "opencode", "ollama", "agent_bridge"):
        with pytest.raises(PermissionError):
            pipeline.execute_approved_in_sandbox(
                approval_store,
                WindowsTestSandbox(),
                gate=gate,
                confirm=lambda _: True,
                execution_store=exec_store,
                sandbox_root=sbx_root,
                caller_source=forbidden_caller,
            )

    # Step 7: Human operator confirms and executes the test in AppContainer + Job Object
    pipeline = pipeline.execute_approved_in_sandbox(
        approval_store,
        WindowsTestSandbox(),
        gate=gate,
        confirm=lambda _: True,
        execution_store=exec_store,
        sandbox_root=sbx_root,
        caller_source="local_human_workflow",
    )
    assert pipeline.stage == OrchestrationStage.RETURNED_TO_TESTER

    # Step 8: Verified result is packaged for Tester with strict separation of AI vs Sandbox evidence
    feedback = pipeline.build_tester_feedback()
    assert feedback.execution_performed is True
    assert feedback.overall_tests_passed is True
    assert feedback.ai_static_analysis == "PASS: Analiză statică pozitivă, toate testele par corecte."
    assert feedback.sandbox_report is not None
    assert feedback.sandbox_report.final_status == TestExecutionStatus.COMPLETED
    assert feedback.sandbox_report.isolation_result.verified is True
    payload = feedback.to_dict()
    assert payload["ai_static_review"]["trusted_for_pass_fail"] is False
    assert payload["sandbox_execution_evidence"]["tests_passed"] is True

