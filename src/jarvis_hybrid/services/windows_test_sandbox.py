"""Read-only sandbox readiness checks and synthetic-probe bridge (Faza 2.2B).

Native API availability is NOT evidence of isolation, and synthetic probe runs
do NOT authorize executing AI-generated code. This phase deliberately cannot
issue execution tickets, consume SQLite approvals, or enable ``tests.execute``.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import sys
import threading
import time
from typing import Callable, Protocol

KERNEL32_REQUIRED = (
    "CreateJobObjectW",
    "SetInformationJobObject",
    "QueryInformationJobObject",
    "TerminateJobObject",
    "IsProcessInJob",
    "InitializeProcThreadAttributeList",
    "UpdateProcThreadAttribute",
    "DeleteProcThreadAttributeList",
    "CreateProcessW",
    "ResumeThread",
    "TerminateProcess",
    "WaitForSingleObject",
    "GetExitCodeProcess",
    "CloseHandle",
)
USERENV_REQUIRED = (
    "CreateAppContainerProfile",
    "DeleteAppContainerProfile",
    "DeriveAppContainerSidFromAppContainerName",
)
ADVAPI32_REQUIRED = (
    "OpenProcessToken",
    "GetTokenInformation",
    "EqualSid",
    "ConvertSidToStringSidW",
    "ConvertStringSidToSidW",
    "FreeSid",
    "SetEntriesInAclW",
    "SetNamedSecurityInfoW",
    "GetNamedSecurityInfoW",
    "GetSecurityDescriptorControl",
)


@dataclass(frozen=True, slots=True)
class SandboxLimits:
    cpu_percent: int = 25
    memory_bytes: int = 256 * 1024 * 1024
    wall_seconds: int = 15
    active_processes: int = 1
    max_tmp_bytes: int = 32 * 1024 * 1024

    def __post_init__(self):
        if not (1 <= self.cpu_percent <= 50 and 1 <= self.wall_seconds <= 60
                and 64 * 1024 * 1024 <= self.memory_bytes <= 512 * 1024 * 1024
                and self.active_processes == 1
                and type(self.max_tmp_bytes) is int
                and 1 <= self.max_tmp_bytes <= 128 * 1024 * 1024):
            raise ValueError("Limite sandbox invalide.")


@dataclass(frozen=True, slots=True)
class SandboxCapabilities:
    platform: str
    native_apis: bool
    blockers: tuple[str, ...]
    mechanisms: tuple[str, ...] = ()

    @property
    def verified(self) -> bool:
        # Faza 2.2B: synthetic probes may run, but arbitrary/AI code execution
        # remains unconditionally disabled until Faza 2.2C sign-off.
        return False


class SandboxLease(Protocol):
    """Future native owner: terminate job, wait, close handles, clean staging.

    Cleanup must be idempotent and report failures; this protocol is not a
    functioning implementation for AI code and must never be supplied by an AI agent.
    """
    def close(self) -> None: ...


def probe_windows_capabilities() -> SandboxCapabilities:
    available = False
    mechanisms: tuple[str, ...] = ()
    if sys.platform == "win32":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        userenv = ctypes.WinDLL("userenv", use_last_error=True)
        advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        available = (
            all(hasattr(kernel, name) for name in KERNEL32_REQUIRED)
            and all(hasattr(userenv, name) for name in USERENV_REQUIRED)
            and all(hasattr(advapi, name) for name in ADVAPI32_REQUIRED)
        )
        if available:
            mechanisms = (
                "appcontainer_zero_capabilities",
                "job_object_256mb_active_proc_1_kill_on_close",
                "protected_dacl_staging_sha256",
                "proc_thread_child_process_restricted",
            )
    return SandboxCapabilities(
        sys.platform,
        available,
        (
            "Execution of approved SQLite test tickets remains disabled in Faza 2.2B",
            "SecurityGate tests.execute remains in NEVER_ALLOWED",
        ) if available else (
            "Required Win32 AppContainer/JobObject/ACL APIs unavailable",
            "SecurityGate tests.execute remains disabled",
        ),
        mechanisms,
    )


class WindowsTestSandbox:
    def __init__(self, *, probe: Callable[[], SandboxCapabilities] = probe_windows_capabilities):
        self._probe = probe

    def capabilities(self) -> SandboxCapabilities:
        try:
            return self._probe()
        except (OSError, AttributeError) as exc:
            return SandboxCapabilities(sys.platform, False, (f"Capability probe failed: {type(exc).__name__}",))

    def prepare(self, store, request_id: str, gate, token) -> None:
        """Preflight only. Does not consume, copy, launch, or authorize anything."""
        token.check()
        if gate.stopped.is_set():
            raise PermissionError("Emergency Stop activ.")
        row = store.get(request_id)
        if row is None or row.get("status") != "approved":
            raise PermissionError("Aprobarea lipsește.")
        expiry = row.get("expires_at")
        if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= time.time():
            raise ValueError("Cerere expirată.")
        report = self.capabilities()
        # Unconditional, even if a test double claims verified capabilities.
        raise PermissionError("WindowsTestSandbox indisponibil: " + "; ".join(report.blockers))

    def run_synthetic_probe(self, probe: str, argv: list[str], *, root: Path,
                            limits: SandboxLimits | None = None,
                            cancel: threading.Event | None = None):
        """Run an allowlisted synthetic probe inside AppContainer + Job Object."""
        report = self.capabilities()
        if not report.native_apis:
            raise PermissionError("API-urile native Windows pentru sandbox nu sunt disponibile.")
        from jarvis_hybrid.sandbox.runner import run_synthetic_probe as _run_probe
        return _run_probe(probe, argv, root=root, limits=limits, cancel=cancel)

    def execute_with_ticket(
        self,
        ticket,
        *,
        gate,
        token=None,
        execution_store=None,
        sandbox_root: Path | None = None,
        limits: SandboxLimits | None = None,
        ai_static_analysis: str | None = None,
        caller_source: str = "local_human_workflow",
        synthetic_probe: str | None = None,
        synthetic_argv: list[str] | None = None,
    ):
        """Integrează tichetul unic, staging-ul verificat SHA-256, SecurityGate și raportul SQLite.

        Nu execută cod generat de AI: fără ``synthetic_probe``, apelul trece prin
        ``SecurityGate.authorize(Action('tests.execute', ...))`` care rămâne blocat în
        ``NEVER_ALLOWED`` în Faza 2.2C.
        """
        from datetime import datetime, timezone
        import tempfile
        from uuid import uuid4
        from jarvis_hybrid.core.test_approval_service import ExecutionTicket, redeem_execution_ticket
        from jarvis_hybrid.core.test_execution_report import (
            IsolatedExecutionReport,
            IsolationVerificationReport,
            ResourceUsageReport,
            TestExecutionStatus,
        )
        from jarvis_hybrid.sandbox.appcontainer import AppContainerError, AppContainerProfile, cleanup_stale_profiles
        from jarvis_hybrid.sandbox.job import JobObject, JobObjectError
        from jarvis_hybrid.sandbox.launcher import LaunchError
        from jarvis_hybrid.sandbox.runner import (
            PROBE_DIR,
            PROBES,
            SandboxCleanupError,
            _close_all,
            _sandbox_env,
            stdlib_cache,
        )
        from jarvis_hybrid.sandbox.staging import StagingArea, StagingError
        from jarvis_hybrid.security.gate import Action
        from jarvis_hybrid.security.paths import reject_link_chain

        effective_limits = limits or SandboxLimits()
        execution_id = uuid4().hex
        started_at = datetime.now(timezone.utc).isoformat()

        def _publish(status: TestExecutionStatus, detail: str = "") -> None:
            if token is not None and hasattr(token, "publish") and callable(token.publish):
                try:
                    token.publish({
                        "test_execution": {
                            "execution_id": execution_id,
                            "request_id": getattr(ticket, "request_id", ""),
                            "status": status.value,
                            "detail": detail,
                        }
                    })
                except Exception:
                    pass

        def _save_state(status: TestExecutionStatus, error_msg: str | None = None) -> None:
            if execution_store is not None and isinstance(ticket, ExecutionTicket):
                execution_store.record_state(
                    execution_id,
                    request_id=ticket.request_id,
                    workspace=ticket.workspace,
                    test_file=ticket.test_file,
                    command=ticket.command,
                    sha256=ticket.sha256,
                    status=status,
                    task_id=ticket.task_id,
                    ticket_id=ticket.ticket_id,
                    operation_id=ticket.operation_id,
                    ai_static_analysis=ai_static_analysis,
                    error_message=error_msg,
                )
            _publish(status, error_msg or "")

        def _finalize_report(
            final_status: TestExecutionStatus,
            *,
            exit_code: int | None = None,
            timed_out: bool = False,
            res_usage: ResourceUsageReport | None = None,
            iso_result: IsolationVerificationReport | None = None,
            exec_performed: bool = False,
            passed: bool = False,
            stdout: str = "",
            stderr: str = "",
            err_msg: str | None = None,
        ) -> IsolatedExecutionReport:
            rep = IsolatedExecutionReport(
                execution_id=execution_id,
                task_id=getattr(ticket, "task_id", None),
                request_id=ticket.request_id,
                ticket_id=ticket.ticket_id,
                operation_id=ticket.operation_id,
                workspace=ticket.workspace,
                test_file=ticket.test_file,
                command=ticket.command,
                sha256=ticket.sha256,
                started_at=started_at,
                finished_at=datetime.now(timezone.utc).isoformat(),
                exit_code=exit_code,
                timed_out=timed_out,
                resource_usage=res_usage or ResourceUsageReport(tmp_bytes_limit=effective_limits.max_tmp_bytes),
                isolation_result=iso_result or IsolationVerificationReport(),
                final_status=final_status,
                ai_static_analysis=ai_static_analysis,
                execution_performed=exec_performed,
                tests_passed=passed,
                stdout=stdout,
                stderr=stderr,
                error_message=err_msg,
            )
            if execution_store is not None:
                execution_store.save_report(rep)
            _publish(final_status, err_msg or "")
            return rep

        # 1. Redeem and revalidate ticket (single-use, non-expired, no Emergency Stop, no AI agent)
        try:
            redeem_execution_ticket(
                ticket,
                gate=gate,
                token=token,
                caller_source=caller_source,
            )
        except Exception as exc:
            if isinstance(ticket, ExecutionTicket):
                status = (
                    TestExecutionStatus.CANCELLED
                    if "Emergency Stop" in str(exc) or type(exc).__name__ == "CancelledError"
                    else TestExecutionStatus.FAILED
                )
                _finalize_report(
                    status,
                    iso_result=IsolationVerificationReport(verified=False, failure_reason=str(exc)),
                    err_msg=str(exc),
                )
            raise

        _save_state(TestExecutionStatus.PREPARING)

        cap = self.capabilities()
        if not cap.native_apis:
            rep = _finalize_report(
                TestExecutionStatus.ISOLATION_FAILED,
                iso_result=IsolationVerificationReport(
                    verified=False,
                    failure_reason="API-urile native Windows pentru sandbox nu sunt disponibile.",
                ),
                err_msg="API-urile native Windows pentru sandbox nu sunt disponibile.",
            )
            err = PermissionError(rep.error_message)
            err.report = rep  # type: ignore[attr-defined]
            raise err

        temp_root_ctx = (
            tempfile.TemporaryDirectory(prefix="jarvis-sbx-22c-")
            if sandbox_root is None
            else None
        )
        root = Path(temp_root_ctx.name) if temp_root_ctx is not None else Path(sandbox_root)
        steps: list = []
        dacl_ok = False
        job_ok = False
        cleaned_ok = False

        try:
            try:
                root.mkdir(parents=True, exist_ok=True)
                reject_link_chain(root, "Rădăcina sandbox în reparse point.")
                cleanup_stale_profiles(root / "profiles")

                profile = AppContainerProfile(root / "profiles").create()
                steps.append(("profile", profile.close))

                staging = StagingArea(
                    root / "runs",
                    profile.sid,
                    max_tmp_bytes=effective_limits.max_tmp_bytes,
                ).create()
                steps.append(("staging", staging.close))

                # Stage and revalidate the approved test file (SHA-256 before and after copy)
                staging.stage_approved_test(
                    ticket.workspace,
                    ticket.test_file,
                    ticket.command,
                    ticket.sha256,
                )

                job = JobObject(
                    memory_bytes=effective_limits.memory_bytes,
                    cpu_percent=effective_limits.cpu_percent,
                    cpu_seconds=float(effective_limits.wall_seconds),
                ).create()
                steps.append(("job", job.close))

                staging.verify_acls()
                staging.verify_staged()
                dacl_ok = True
                job.verify()
                job_ok = True

                if token is not None:
                    token.check()
                if gate.stopped.is_set() or ticket.gate_epoch != gate.stop_epoch:
                    raise PermissionError("Emergency Stop activ.")

                # If no synthetic probe is requested, enforce SecurityGate on tests.execute
                if synthetic_probe is None:
                    gate.authorize(Action("tests.execute", ticket.command, ticket))

                if synthetic_probe not in PROBES:
                    raise PermissionError(
                        "Doar probele sintetice JARVIS pot rula în sandbox (Faza 2.2C)."
                    )
                probe_source = PROBE_DIR / synthetic_probe
                if not probe_source.is_file():
                    raise StagingError("Proba sintetică lipsește.")

                stdlib_zip = stdlib_cache(root)
                executable = staging.install_runtime(stdlib_zip)
                if synthetic_probe not in staging.staged:
                    staging.stage_files({synthetic_probe: (probe_source, None)})
                staging.verify_acls()
                staging.verify_staged()

                _save_state(TestExecutionStatus.RUNNING)
                from jarvis_hybrid.sandbox import runner as _runner_mod

                launch = _runner_mod.launch_isolated(
                    executable,
                    ["-I", "-S", "-B", "-X", "utf8", str(staging.code / synthetic_probe), *(synthetic_argv or [])],
                    cwd=staging.code,
                    env=_sandbox_env(staging),
                    container_sid=profile.sid,
                    job=job,
                    out_dir=staging.out,
                    wall_seconds=effective_limits.wall_seconds,
                    cancel=gate.stopped,
                )
                tmp_used = staging.enforce_tmp_limit(effective_limits.max_tmp_bytes)
            finally:
                cleanup_errors = _close_all(steps)
                cleaned_ok = len(cleanup_errors) == 0
                if cleanup_errors:
                    raise SandboxCleanupError(cleanup_errors)

            acct = launch.accounting
            res_usage = ResourceUsageReport(
                elapsed_seconds=round(launch.elapsed, 4),
                user_seconds=round(acct.user_seconds, 4),
                kernel_seconds=round(acct.kernel_seconds, 4),
                peak_process_memory_bytes=acct.peak_process_memory,
                peak_job_memory_bytes=acct.peak_job_memory,
                total_processes=acct.total_processes,
                active_processes=acct.active_processes,
                terminated_processes=acct.terminated_processes,
                tmp_bytes_used=tmp_used,
                tmp_bytes_limit=effective_limits.max_tmp_bytes,
            )
            iso_verified = bool(
                launch.token.acceptable and dacl_ok and job_ok and cleaned_ok
            )
            iso_report = IsolationVerificationReport(
                verified=iso_verified,
                is_appcontainer=launch.token.is_appcontainer,
                appcontainer_sid_matches=launch.token.appcontainer_sid_matches,
                integrity_rid=launch.token.integrity_rid,
                capability_count=launch.token.capability_count,
                job_enforced=job_ok,
                dacl_protected=dacl_ok,
                staging_cleaned=cleaned_ok,
                failure_reason=None if iso_verified else "Izolarea procesului nu a fost confirmată.",
            )

            if launch.cancelled or gate.stopped.is_set() or (token is not None and token.event.is_set()):
                final_st = TestExecutionStatus.CANCELLED
                passed = False
            elif not iso_verified:
                final_st = TestExecutionStatus.ISOLATION_FAILED
                passed = False
            elif launch.timed_out or launch.exit_code != 0:
                final_st = TestExecutionStatus.FAILED
                passed = False
            else:
                final_st = TestExecutionStatus.COMPLETED
                passed = True

            return _finalize_report(
                final_st,
                exit_code=launch.exit_code,
                timed_out=launch.timed_out,
                res_usage=res_usage,
                iso_result=iso_report,
                exec_performed=True,
                passed=passed,
                stdout=launch.stdout,
                stderr=launch.stderr,
            )
        except Exception as exc:
            if "Emergency Stop" in str(exc) or type(exc).__name__ == "CancelledError":
                err_status = TestExecutionStatus.CANCELLED
            elif isinstance(exc, (AppContainerError, JobObjectError, SandboxCleanupError)) or (
                isinstance(exc, LaunchError) and "suspendat respins" in str(exc)
            ):
                err_status = TestExecutionStatus.ISOLATION_FAILED
            else:
                err_status = TestExecutionStatus.FAILED

            rep = _finalize_report(
                err_status,
                iso_result=IsolationVerificationReport(
                    verified=False,
                    job_enforced=job_ok,
                    dacl_protected=dacl_ok,
                    staging_cleaned=cleaned_ok,
                    failure_reason=str(exc),
                ),
                exec_performed=False,
                passed=False,
                err_msg=str(exc),
            )
            try:
                exc.report = rep  # type: ignore[attr-defined]
            except AttributeError:
                pass
            raise
        finally:
            if temp_root_ctx is not None:
                temp_root_ctx.cleanup()

    def execute_approved_test(
        self,
        ticket,
        *,
        gate,
        confirm,
        token=None,
        execution_store=None,
        sandbox_root: Path | None = None,
        limits: SandboxLimits | None = None,
        ai_static_analysis: str | None = None,
        caller_source: str = "local_human_workflow",
    ):
        """Execută exclusiv test_calculator.py aprobat uman, în AppContainer + Job Object (Faza 2.2D).

        Necesită confirmare umană explicită pentru ``tests.execute_approved``, tichet unic
        valid, SHA-256 verificat înainte și după staging, și nu permite activarea de către
        agenții Coder sau Tester. ``tests.execute`` rămâne în ``NEVER_ALLOWED``.
        """
        from datetime import datetime, timezone
        import tempfile
        from uuid import uuid4
        from jarvis_hybrid.core.test_approval_service import (
            ApprovedExecutionDetails,
            ExecutionTicket,
            invalidate_execution_ticket,
            redeem_execution_ticket,
            ticket_authorization_guard,
            verify_execution_ticket_active,
        )
        from jarvis_hybrid.core.test_execution_policy import ALLOWED_COMMAND, ALLOWED_TEST_FILE
        from jarvis_hybrid.core.test_execution_report import (
            IsolatedExecutionReport,
            IsolationVerificationReport,
            ResourceUsageReport,
            TestExecutionStatus,
        )
        from jarvis_hybrid.sandbox.appcontainer import AppContainerError, AppContainerProfile, cleanup_stale_profiles
        from jarvis_hybrid.sandbox.job import JobObject, JobObjectError
        from jarvis_hybrid.sandbox.launcher import LaunchError
        from jarvis_hybrid.sandbox.runner import (
            SandboxCleanupError,
            _close_all,
            _sandbox_env,
            stdlib_cache,
        )
        from jarvis_hybrid.sandbox.staging import StagingArea, StagingError
        from jarvis_hybrid.security.gate import Action
        from jarvis_hybrid.security.paths import reject_link_chain

        effective_limits = limits or SandboxLimits()
        execution_id = uuid4().hex
        started_at = datetime.now(timezone.utc).isoformat()

        def _publish(status: TestExecutionStatus, detail: str = "") -> None:
            if token is not None and hasattr(token, "publish") and callable(token.publish):
                try:
                    token.publish({
                        "test_execution": {
                            "execution_id": execution_id,
                            "request_id": getattr(ticket, "request_id", ""),
                            "status": status.value,
                            "detail": detail,
                        }
                    })
                except Exception:
                    pass

        def _save_state(status: TestExecutionStatus, error_msg: str | None = None) -> None:
            if execution_store is not None and isinstance(ticket, ExecutionTicket):
                execution_store.record_state(
                    execution_id,
                    request_id=ticket.request_id,
                    workspace=ticket.workspace,
                    test_file=ticket.test_file,
                    command=ticket.command,
                    sha256=ticket.sha256,
                    status=status,
                    task_id=ticket.task_id,
                    ticket_id=ticket.ticket_id,
                    operation_id=ticket.operation_id,
                    ai_static_analysis=ai_static_analysis,
                    error_message=error_msg,
                )
            _publish(status, error_msg or "")

        def _finalize_report(
            final_status: TestExecutionStatus,
            *,
            exit_code: int | None = None,
            timed_out: bool = False,
            res_usage: ResourceUsageReport | None = None,
            iso_result: IsolationVerificationReport | None = None,
            exec_performed: bool = False,
            passed: bool = False,
            stdout: str = "",
            stderr: str = "",
            err_msg: str | None = None,
        ) -> IsolatedExecutionReport:
            rep = IsolatedExecutionReport(
                execution_id=execution_id,
                task_id=getattr(ticket, "task_id", None),
                request_id=ticket.request_id,
                ticket_id=ticket.ticket_id,
                operation_id=ticket.operation_id,
                workspace=ticket.workspace,
                test_file=ticket.test_file,
                command=ticket.command,
                sha256=ticket.sha256,
                started_at=started_at,
                finished_at=datetime.now(timezone.utc).isoformat(),
                exit_code=exit_code,
                timed_out=timed_out,
                resource_usage=res_usage or ResourceUsageReport(tmp_bytes_limit=effective_limits.max_tmp_bytes),
                isolation_result=iso_result or IsolationVerificationReport(),
                final_status=final_status,
                ai_static_analysis=ai_static_analysis,
                execution_performed=exec_performed,
                tests_passed=passed,
                stdout=stdout,
                stderr=stderr,
                error_message=err_msg,
            )
            if execution_store is not None:
                execution_store.save_report(rep)
            _publish(final_status, err_msg or "")
            return rep

        try:
            verify_execution_ticket_active(
                ticket,
                gate=gate,
                token=token,
                caller_source=caller_source,
            )
            if ticket.test_file != ALLOWED_TEST_FILE or ticket.command != ALLOWED_COMMAND:
                raise PermissionError("Fișier sau comandă nepermisă pentru execuția aprobată.")
        except Exception as exc:
            if isinstance(ticket, ExecutionTicket):
                status = (
                    TestExecutionStatus.CANCELLED
                    if "Emergency Stop" in str(exc) or type(exc).__name__ == "CancelledError"
                    else TestExecutionStatus.FAILED
                )
                rep = _finalize_report(
                    status,
                    iso_result=IsolationVerificationReport(verified=False, failure_reason=str(exc)),
                    err_msg=str(exc),
                )
                try:
                    exc.report = rep  # type: ignore[attr-defined]
                except AttributeError:
                    pass
            raise

        cap = self.capabilities()
        if not cap.native_apis:
            invalidate_execution_ticket(ticket)
            rep = _finalize_report(
                TestExecutionStatus.ISOLATION_FAILED,
                iso_result=IsolationVerificationReport(
                    verified=False,
                    failure_reason="API-urile native Windows pentru sandbox nu sunt disponibile.",
                ),
                err_msg="API-urile native Windows pentru sandbox nu sunt disponibile.",
            )
            err = PermissionError(rep.error_message)
            err.report = rep  # type: ignore[attr-defined]
            raise err

        try:
            with ticket_authorization_guard(ticket):
                if confirm is None or not callable(confirm):
                    raise PermissionError("Confirmarea explicită a operatorului uman este obligatorie.")
                details = ApprovedExecutionDetails(ticket=ticket, limits=effective_limits)
                gate.authorize(
                    Action("tests.execute_approved", ticket.request_id, details),
                    confirm,
                )
                redeem_execution_ticket(
                    ticket,
                    gate=gate,
                    token=token,
                    caller_source=caller_source,
                )
        except Exception as exc:
            status = (
                TestExecutionStatus.CANCELLED
                if "Emergency Stop" in str(exc) or type(exc).__name__ == "CancelledError"
                else TestExecutionStatus.FAILED
            )
            rep = _finalize_report(
                status,
                iso_result=IsolationVerificationReport(verified=False, failure_reason=str(exc)),
                err_msg=str(exc),
            )
            try:
                exc.report = rep  # type: ignore[attr-defined]
            except AttributeError:
                pass
            raise

        _save_state(TestExecutionStatus.PREPARING)

        temp_root_ctx = (
            tempfile.TemporaryDirectory(prefix="jarvis-sbx-22d-")
            if sandbox_root is None
            else None
        )
        root = Path(temp_root_ctx.name) if temp_root_ctx is not None else Path(sandbox_root)
        steps: list = []
        dacl_ok = False
        job_ok = False
        cleaned_ok = False
        stop_watcher = threading.Event()
        cancel_event = threading.Event()
        watcher_thread: threading.Thread | None = None

        try:
            try:
                root.mkdir(parents=True, exist_ok=True)
                reject_link_chain(root, "Rădăcina sandbox în reparse point.")
                cleanup_stale_profiles(root / "profiles")

                profile = AppContainerProfile(root / "profiles").create()
                steps.append(("profile", profile.close))

                staging = StagingArea(
                    root / "runs",
                    profile.sid,
                    max_tmp_bytes=effective_limits.max_tmp_bytes,
                ).create()
                steps.append(("staging", staging.close))

                stdlib_zip = stdlib_cache(root)
                executable = staging.install_runtime(stdlib_zip)

                staged_info = staging.stage_approved_test(
                    ticket.workspace,
                    ticket.test_file,
                    ticket.command,
                    ticket.sha256,
                )
                staged_test = staging.code / ticket.test_file
                orig_file = (Path(ticket.workspace) / ticket.test_file).resolve()
                if (
                    ticket.test_file not in staged_info
                    or not staged_test.is_file()
                    or staged_test.resolve() == orig_file
                    or staged_test.parent.resolve() != staging.code.resolve()
                ):
                    raise StagingError("Fișierul de test nu a fost izolat în directorul de staging.")

                job = JobObject(
                    memory_bytes=effective_limits.memory_bytes,
                    cpu_percent=effective_limits.cpu_percent,
                    cpu_seconds=float(effective_limits.wall_seconds),
                ).create()
                steps.append(("job", job.close))

                staging.verify_acls()
                staging.verify_staged()
                dacl_ok = True
                job.verify()
                job_ok = True

                if token is not None:
                    token.check()
                if gate.stopped.is_set() or ticket.gate_epoch != gate.stop_epoch:
                    raise PermissionError("Emergency Stop activ.")

                def _watch_cancel() -> None:
                    while not stop_watcher.wait(0.015):
                        if (
                            gate.stopped.is_set()
                            or ticket.gate_epoch != gate.stop_epoch
                            or (token is not None and token.event.is_set())
                        ):
                            cancel_event.set()
                            return

                watcher_thread = threading.Thread(target=_watch_cancel, daemon=True)
                watcher_thread.start()

                _save_state(TestExecutionStatus.RUNNING)
                from jarvis_hybrid.sandbox import runner as _runner_mod

                fixed_argv = [
                    "-I",
                    "-S",
                    "-B",
                    "-X",
                    "utf8",
                    "-m",
                    "unittest",
                    "discover",
                    "-s",
                    str(staging.code),
                    "-p",
                    ALLOWED_TEST_FILE,
                    "-v",
                ]
                launch = _runner_mod.launch_isolated(
                    executable,
                    fixed_argv,
                    cwd=staging.code,
                    env=_sandbox_env(staging),
                    container_sid=profile.sid,
                    job=job,
                    out_dir=staging.out,
                    wall_seconds=effective_limits.wall_seconds,
                    cancel=cancel_event,
                )
                tmp_used = staging.enforce_tmp_limit(effective_limits.max_tmp_bytes)
            finally:
                stop_watcher.set()
                if watcher_thread is not None:
                    watcher_thread.join(timeout=1.0)
                cleanup_errors = _close_all(steps)
                cleaned_ok = len(cleanup_errors) == 0
                if cleanup_errors:
                    raise SandboxCleanupError(cleanup_errors)

            acct = launch.accounting
            res_usage = ResourceUsageReport(
                elapsed_seconds=round(launch.elapsed, 4),
                user_seconds=round(acct.user_seconds, 4),
                kernel_seconds=round(acct.kernel_seconds, 4),
                peak_process_memory_bytes=acct.peak_process_memory,
                peak_job_memory_bytes=acct.peak_job_memory,
                total_processes=acct.total_processes,
                active_processes=acct.active_processes,
                terminated_processes=acct.terminated_processes,
                tmp_bytes_used=tmp_used,
                tmp_bytes_limit=effective_limits.max_tmp_bytes,
            )
            iso_verified = bool(
                launch.token.acceptable and dacl_ok and job_ok and cleaned_ok
            )
            iso_report = IsolationVerificationReport(
                verified=iso_verified,
                is_appcontainer=launch.token.is_appcontainer,
                appcontainer_sid_matches=launch.token.appcontainer_sid_matches,
                integrity_rid=launch.token.integrity_rid,
                capability_count=launch.token.capability_count,
                job_enforced=job_ok,
                dacl_protected=dacl_ok,
                staging_cleaned=cleaned_ok,
                failure_reason=None if iso_verified else "Izolarea procesului nu a fost confirmată.",
            )

            if (
                launch.cancelled
                or cancel_event.is_set()
                or gate.stopped.is_set()
                or ticket.gate_epoch != gate.stop_epoch
                or (token is not None and token.event.is_set())
            ):
                final_st = TestExecutionStatus.CANCELLED
                passed = False
            elif not iso_verified:
                final_st = TestExecutionStatus.ISOLATION_FAILED
                passed = False
            elif launch.timed_out or launch.exit_code != 0:
                final_st = TestExecutionStatus.FAILED
                passed = False
            else:
                final_st = TestExecutionStatus.COMPLETED
                passed = True

            return _finalize_report(
                final_st,
                exit_code=launch.exit_code,
                timed_out=launch.timed_out,
                res_usage=res_usage,
                iso_result=iso_report,
                exec_performed=True,
                passed=passed,
                stdout=launch.stdout,
                stderr=launch.stderr,
            )
        except Exception as exc:
            if "Emergency Stop" in str(exc) or type(exc).__name__ == "CancelledError":
                err_status = TestExecutionStatus.CANCELLED
            elif isinstance(exc, (AppContainerError, JobObjectError, SandboxCleanupError)) or (
                isinstance(exc, LaunchError) and "suspendat respins" in str(exc)
            ):
                err_status = TestExecutionStatus.ISOLATION_FAILED
            else:
                err_status = TestExecutionStatus.FAILED

            rep = _finalize_report(
                err_status,
                iso_result=IsolationVerificationReport(
                    verified=False,
                    job_enforced=job_ok,
                    dacl_protected=dacl_ok,
                    staging_cleaned=cleaned_ok,
                    failure_reason=str(exc),
                ),
                exec_performed=False,
                passed=False,
                err_msg=str(exc),
            )
            try:
                exc.report = rep  # type: ignore[attr-defined]
            except AttributeError:
                pass
            raise
        finally:
            if temp_root_ctx is not None:
                temp_root_ctx.cleanup()
