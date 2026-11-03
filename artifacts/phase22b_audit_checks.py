"""Diagnostic reproducers of current defects, NOT security acceptance tests.

Passing means the documented defect was reproduced. No AI code is launched.
"""
import threading
from types import SimpleNamespace
import pytest


def test_protected_but_world_writable_dacl_passes_verifier(tmp_path):
    from jarvis_hybrid.sandbox import _winapi as w
    from jarvis_hybrid.sandbox.staging import set_protected_dacl, verify_protected_dacl, well_known_sid
    # Only this newly created empty temporary directory receives an ACL.
    target = tmp_path / 'acl_canary'
    target.mkdir()
    everyone = well_known_sid('S-1-1-0')
    try:
        set_protected_dacl(target, [(everyone.pointer, w.GENERIC_ALL, 0)])
        verify_protected_dacl(target)  # Defect: no rejection of unexpected Everyone:Full.
    finally:
        everyone.free()


def test_pre_cancelled_run_still_resumes_native_process(tmp_path, monkeypatch):
    from jarvis_hybrid.sandbox import _winapi as w
    from jarvis_hybrid.services.windows_test_sandbox import WindowsTestSandbox
    resumed = []
    original = w.ResumeThread
    def resume(handle):
        resumed.append(True)
        return original(handle)
    monkeypatch.setattr(w, 'ResumeThread', resume)
    cancelled = threading.Event()
    cancelled.set()
    WindowsTestSandbox().run_synthetic_probe('isolation_probe.py', ['proc'], root=tmp_path, cancel=cancelled)
    assert resumed == [True]  # Defect: cancellation was already set before launch.


def test_cleanup_failure_hidden_by_primary_exception(tmp_path, monkeypatch):
    from jarvis_hybrid.sandbox import runner
    from jarvis_hybrid.services.windows_test_sandbox import SandboxLimits
    calls = []
    def cleanup_failure():
        calls.append('cleanup failed')
        raise RuntimeError('AUDIT cleanup failure')
    profile = SimpleNamespace(sid=None, close=cleanup_failure)
    monkeypatch.setattr(runner, 'cleanup_stale_profiles', lambda _: None)
    monkeypatch.setattr(runner, 'stdlib_cache', lambda _: tmp_path / 'unused.zip')
    monkeypatch.setattr(runner, 'AppContainerProfile', lambda _: SimpleNamespace(create=lambda: profile))
    def create_failure():
        raise ValueError('AUDIT primary failure')
    monkeypatch.setattr(runner, 'StagingArea', lambda *a: SimpleNamespace(create=create_failure))
    with pytest.raises(ValueError, match='AUDIT primary failure') as error:
        runner._run(tmp_path, {}, 'unused', [], SandboxLimits(), None)
    assert calls == ['cleanup failed']
    assert error.value.__context__ is None  # Cleanup error is lost.


def test_stale_cleanup_attempts_active_profile(tmp_path, monkeypatch):
    from jarvis_hybrid.sandbox import appcontainer as mod
    # A real profile/ledger, but intercept deletion to avoid damaging the live profile.
    with mod.AppContainerProfile(tmp_path) as profile:
        calls = []
        with monkeypatch.context() as patch:
            patch.setattr(mod.w, 'DeleteAppContainerProfile', lambda name: calls.append(name) or 0)
            assert mod.cleanup_stale_profiles(tmp_path) == [profile.name]
        assert calls == [profile.name]  # No liveness/owner check.
