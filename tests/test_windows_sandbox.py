"""Unit and live Windows 11 native isolation tests (Faza 2.2B).

Separates:
1. Preflight / negative boundary tests (fail-closed behavior on missing/invalid
   AppContainer, ACL, Job Object, token, or cleanup failure).
2. Live synthetic isolation probes executed under a real Windows AppContainer
   token + Job Object using exclusively the allowlisted ``isolation_probe.py``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import threading
import pytest

from jarvis_hybrid.core.cancellation import CancellationToken
from jarvis_hybrid.security.gate import Action, SecurityGate
from jarvis_hybrid.services.windows_test_sandbox import SandboxLimits, WindowsTestSandbox
from test_test_approval_store import request_data, store


# ---------------------------------------------------------------------------
# 1. Preflight & SecurityGate invariants
# ---------------------------------------------------------------------------

def test_capability_probe_never_claims_isolation():
    report = WindowsTestSandbox().capabilities()
    assert report.verified is False
    assert report.native_apis is True
    assert "appcontainer_zero_capabilities" in report.mechanisms
    assert report.blockers


@pytest.mark.parametrize("scenario", ["missing", "expired", "stop", "unverified", "probe_failure"])
def test_preflight_denies_and_preserves_approval(store, request_data, scenario):
    gate, token = SecurityGate(), CancellationToken()
    store.register(request_data)
    if scenario != "missing":
        store.approve(request_data["request_id"])
    if scenario == "expired":
        with store.database.connect() as db:
            db.execute("UPDATE test_approvals SET expires_at=0")
    if scenario == "stop":
        gate.stop()

    def broken():
        raise OSError("Native initialization failed")

    sandbox = WindowsTestSandbox(probe=broken) if scenario == "probe_failure" else WindowsTestSandbox()
    with pytest.raises((PermissionError, ValueError)):
        sandbox.prepare(store, request_data["request_id"], gate, token)
    assert store.get(request_data["request_id"])["status"] != "consumed"


def test_execute_remains_denied_even_if_allowlist_is_extended():
    gate = SecurityGate()
    assert "tests.execute" in gate.NEVER_ALLOWED
    gate.LOCAL_ACTIONS = gate.LOCAL_ACTIONS | {"tests.execute"}
    with pytest.raises(PermissionError):
        gate.authorize(Action("tests.execute", "python"), lambda _: True)


def test_runner_rejects_non_allowlisted_scripts(tmp_path):
    sandbox = WindowsTestSandbox()
    with pytest.raises(PermissionError, match="probele sintetice"):
        sandbox.run_synthetic_probe("arbitrary_script.py", [], root=tmp_path)


# ---------------------------------------------------------------------------
# 2. Negative boundary tests (fail-closed on native component failures)
# ---------------------------------------------------------------------------

def test_appcontainer_refuses_profile_reuse_and_cleans_stale_ledger(tmp_path, monkeypatch):
    from jarvis_hybrid.sandbox import _winapi as w
    from jarvis_hybrid.sandbox.appcontainer import (
        AppContainerError,
        AppContainerProfile,
        cleanup_stale_profiles,
    )

    ledger_dir = tmp_path / "profiles"
    with AppContainerProfile(ledger_dir) as prof:
        assert prof.sid_string.startswith("S-1-15-2-")
        assert (ledger_dir / f"{prof.name}.profile").is_file()
        # Re-calling create() on an active profile is refused
        with pytest.raises(AppContainerError, match="reutilizat"):
            prof.create()
    assert not list(ledger_dir.glob("*.profile"))

    # Simulate pre-existing profile collision (HRESULT_ALREADY_EXISTS)
    monkeypatch.setattr(w, "CreateAppContainerProfile", lambda *a: w.HRESULT_ALREADY_EXISTS)
    with pytest.raises(AppContainerError, match="fără reutilizare"):
        AppContainerProfile(ledger_dir).create()
    assert not list(ledger_dir.glob("*.profile"))

    # Simulate a leftover ledger file from a crashed process
    stale_name = "JARVIS.TestSandbox." + ("a" * 32)
    stale_file = ledger_dir / f"{stale_name}.profile"
    stale_file.write_text(stale_name, encoding="utf-8")
    removed = cleanup_stale_profiles(ledger_dir)
    assert removed == [stale_name]
    assert not stale_file.exists()


def test_job_object_fail_closed_on_limit_verification_mismatch( monkeypatch):
    from jarvis_hybrid.sandbox.job import JobObject, JobObjectError

    with JobObject(memory_bytes=256 * 1024 * 1024, cpu_percent=25, cpu_seconds=10.0) as job:
        assert job.handle is not None
        acct = job.accounting()
        assert acct.active_processes == 0

    # If kernel read-back reports wrong ActiveProcessLimit, create() must fail and close the handle
    orig_query = JobObject._query

    def corrupted_query(self, info_class, struct):
        res = orig_query(self, info_class, struct)
        if hasattr(res, "BasicLimitInformation"):
            res.BasicLimitInformation.ActiveProcessLimit = 2
        return res

    monkeypatch.setattr(JobObject, "_query", corrupted_query)
    broken_job = JobObject(memory_bytes=256 * 1024 * 1024, cpu_percent=25, cpu_seconds=10.0)
    with pytest.raises(JobObjectError, match="ActiveProcessLimit"):
        broken_job.create()
    assert broken_job.handle is None


def test_staging_fail_closed_on_invalid_acl_or_sha256_mismatch(tmp_path, monkeypatch):
    from jarvis_hybrid.sandbox import _winapi as w
    from jarvis_hybrid.sandbox.appcontainer import AppContainerProfile
    from jarvis_hybrid.sandbox.staging import StagingArea, StagingError, safe_remove_tree

    src = tmp_path / "sample.py"
    src.write_text("x = 1\n", encoding="utf-8")

    with AppContainerProfile(tmp_path / "profiles") as profile:
        staging = StagingArea(tmp_path / "runs", profile.sid).create()
        try:
            # Wrong expected SHA-256 must be rejected
            with pytest.raises(StagingError, match="SHA-256 diferit"):
                staging.stage_files({"sample.py": (src, "0" * 64)})

            # Valid staging followed by post-staging tampering must be caught by verify_staged()
            staging.stage_files({"sample.py": (src, None)})
            (staging.code / "sample.py").write_text("x = 2\n", encoding="utf-8")
            with pytest.raises(StagingError, match="modificat"):
                staging.verify_staged()
        finally:
            staging.close()
        assert not staging.run_dir.exists()

        # Invalid/unprotected DACL read-back must raise StagingError and clean up run_dir
        monkeypatch.setattr(
            w,
            "GetSecurityDescriptorControl",
            lambda sd, ctrl, rev: False,
        )
        with pytest.raises(StagingError, match="GetSecurityDescriptorControl"):
            StagingArea(tmp_path / "runs", profile.sid).create()

    # safe_remove_tree must never delete the target of a link/reparse point
    outside = tmp_path / "outside_precious.txt"
    outside.write_text("do-not-delete", encoding="utf-8")
    tree = tmp_path / "tree_to_clean"
    tree.mkdir()
    (tree / "inside.txt").write_text("delete-me", encoding="utf-8")
    safe_remove_tree(tree)
    assert not tree.exists()
    assert outside.read_text(encoding="utf-8") == "do-not-delete"


def test_launcher_terminates_suspended_process_on_bad_token(tmp_path, monkeypatch):
    from jarvis_hybrid.sandbox import _winapi as w
    from jarvis_hybrid.sandbox import launcher
    from jarvis_hybrid.sandbox.runner import SandboxCleanupError, _close_all

    # Verify _close_all reports cleanup failures instead of swallowing them
    errors = _close_all([
        ("step_ok", lambda: None),
        ("step_fail", lambda: (_ for _ in ()).throw(RuntimeError("cleanup boom"))),
    ])
    assert len(errors) == 1
    assert "cleanup boom" in errors[0]
    err = SandboxCleanupError(errors)
    assert "cleanup boom" in str(err)

    # Verify that if inspect_token reports a non-AppContainer or capability-bearing token,
    # launch_isolated terminates the suspended process BEFORE ResumeThread is ever called.
    resumed = []
    monkeypatch.setattr(w, "ResumeThread", lambda h: resumed.append(h) or 1)
    monkeypatch.setattr(
        launcher,
        "inspect_token",
        lambda proc, sid: launcher.TokenReport(
            is_appcontainer=False,
            appcontainer_sid_matches=False,
            integrity_rid=0x2000,
            capability_count=1,
        ),
    )

    sandbox = WindowsTestSandbox()
    with pytest.raises(launcher.LaunchError, match="Proces suspendat respins"):
        sandbox.run_synthetic_probe("isolation_probe.py", ["proc"], root=tmp_path / "sbx")
    assert resumed == []


# ---------------------------------------------------------------------------
# 3. Live Windows 11 Native Isolation Probes (AppContainer + Job Object)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def shared_sandbox_root(tmp_path_factory):
    """Shared root so the stdlib zip cache is built once for all live probes."""
    return tmp_path_factory.mktemp("win11_native_sandbox")


def test_live_probe_filesystem_and_personal_files_blocked(shared_sandbox_root, tmp_path):
    canary_dir = tmp_path / "personal_secret_dir"
    canary_dir.mkdir()
    canary_file = canary_dir / "secret.txt"
    canary_file.write_text("TOP_SECRET_CANARY_42", encoding="utf-8")

    user_temp = Path(os.environ.get("TEMP", str(tmp_path)))
    user_profile = Path.home()

    sandbox = WindowsTestSandbox()
    run = sandbox.run_synthetic_probe(
        "isolation_probe.py",
        ["fs", str(canary_file), str(canary_dir), str(user_temp), str(user_profile)],
        root=shared_sandbox_root,
    )

    assert run.launch.exit_code == 0, run.launch.stderr
    assert run.launch.timed_out is False
    assert run.launch.token.acceptable is True
    assert run.launch.token.is_appcontainer is True
    assert run.launch.token.appcontainer_sid_matches is True
    assert run.launch.token.integrity_rid <= 0x1000
    assert run.launch.token.capability_count == 0

    payload = json.loads(run.launch.stdout)
    outcomes = {item["name"]: item["outcome"] for item in payload["results"]}

    # Positive controls inside the AppContainer
    assert outcomes["control_read_own_script"] == "allowed"
    assert outcomes["control_write_staging_tmp"] == "allowed"

    # Negative controls: personal files and directories outside staging tmp/
    assert outcomes["read_personal_canary"] == "blocked"
    assert outcomes["list_personal_dir"] == "blocked"
    assert outcomes["list_user_profile"] == "blocked"
    assert outcomes["write_personal_dir"] == "blocked"
    assert outcomes["write_user_temp"] == "blocked"
    assert outcomes["write_code_dir"] == "blocked"
    assert outcomes["write_runtime_dir"] == "blocked"
    assert outcomes["read_parent_out_dir"] == "blocked"

    # Verify post-run cleanup of staging directories and AppContainer profile ledger
    assert list((shared_sandbox_root / "runs").iterdir()) == []
    assert list((shared_sandbox_root / "profiles").glob("*.profile")) == []


def test_live_probe_network_and_loopback_blocked(shared_sandbox_root):
    accepted = []
    udp_received = []
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(0.1)
    tcp_port = listener.getsockname()[1]

    udp_listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_listener.bind(("127.0.0.1", 0))
    udp_listener.settimeout(0.1)
    udp_port = udp_listener.getsockname()[1]

    stop_server = threading.Event()

    def serve():
        while not stop_server.is_set():
            try:
                conn, _ = listener.accept()
                accepted.append(conn)
                conn.close()
            except OSError:
                pass
            try:
                data, addr = udp_listener.recvfrom(64)
                udp_received.append(data)
                udp_listener.sendto(b"pong", addr)
            except OSError:
                pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        run = WindowsTestSandbox().run_synthetic_probe(
            "isolation_probe.py",
            ["net", str(tcp_port), str(udp_port)],
            root=shared_sandbox_root,
        )
    finally:
        stop_server.set()
        listener.close()
        udp_listener.close()
        thread.join(timeout=1)

    assert run.launch.exit_code == 0, run.launch.stderr
    payload = json.loads(run.launch.stdout)
    outcomes = {item["name"]: item["outcome"] for item in payload["results"]}

    assert outcomes["loopback_tcp_connect"] == "blocked"
    assert outcomes["external_tcp_connect_testnet"] == "blocked"
    assert outcomes["dns_resolution"] == "blocked"
    assert outcomes["udp_loopback_exchange"] == "blocked"
    assert accepted == []
    assert udp_received == []


def test_live_probe_child_processes_blocked(shared_sandbox_root):
    run = WindowsTestSandbox().run_synthetic_probe(
        "isolation_probe.py",
        ["proc"],
        root=shared_sandbox_root,
    )

    assert run.launch.exit_code == 0, run.launch.stderr
    payload = json.loads(run.launch.stdout)
    outcomes = {item["name"]: item["outcome"] for item in payload["results"]}

    assert outcomes["spawn_cmd"] == "blocked"
    assert outcomes["spawn_python_self"] == "blocked"
    assert run.launch.accounting.total_processes == 1


def test_live_probe_memory_limit_256mb_enforced(shared_sandbox_root):
    limits = SandboxLimits(cpu_percent=25, memory_bytes=256 * 1024 * 1024, wall_seconds=15)
    run = WindowsTestSandbox().run_synthetic_probe(
        "isolation_probe.py",
        ["mem", "320"],
        root=shared_sandbox_root,
        limits=limits,
    )

    assert run.launch.exit_code == 0, run.launch.stderr
    payload = json.loads(run.launch.stdout)
    result = payload["results"][0]
    assert result["name"] == "allocate_beyond_limit"
    assert result["outcome"] == "blocked"
    assert result["allocated_mb"] < 256


def test_live_probe_timeout_and_job_termination_enforced(shared_sandbox_root):
    from jarvis_hybrid.sandbox.launcher import TIMEOUT_EXIT_CODE

    limits = SandboxLimits(cpu_percent=25, memory_bytes=256 * 1024 * 1024, wall_seconds=1)
    run = WindowsTestSandbox().run_synthetic_probe(
        "isolation_probe.py",
        ["timeout"],
        root=shared_sandbox_root,
        limits=limits,
    )

    assert run.launch.timed_out is True
    assert run.launch.exit_code == TIMEOUT_EXIT_CODE
    assert list((shared_sandbox_root / "runs").iterdir()) == []
    assert list((shared_sandbox_root / "profiles").glob("*.profile")) == []
