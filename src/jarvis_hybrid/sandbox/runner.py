"""Orchestrates one isolated run: profile -> staging -> runtime -> job -> launch.

PUBLIC SURFACE IS PROBE-ONLY. ``run_synthetic_probe`` accepts a probe name from
``PROBES`` (files shipped in ``sandbox/probes``); there is deliberately no entry
point that accepts arbitrary code, approvals from SQLite, or AI output.
Cleanup runs in reverse order and every failure is reported, never swallowed.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

from jarvis_hybrid.sandbox import _winapi as w
from jarvis_hybrid.sandbox.appcontainer import AppContainerProfile, cleanup_stale_profiles
from jarvis_hybrid.sandbox.job import JobObject
from jarvis_hybrid.sandbox.launcher import LaunchResult, launch_isolated
from jarvis_hybrid.sandbox.staging import (
    INHERIT_ALL, StagingArea, StagingError, build_stdlib_zip, current_user_sid,
    set_protected_dacl, sha256_file, well_known_sid,
)
from jarvis_hybrid.security.paths import reject_link_chain
from jarvis_hybrid.services.windows_test_sandbox import SandboxLimits

PROBE_DIR = Path(__file__).resolve().parent / "probes"
PROBES = frozenset({"isolation_probe.py"})


class SandboxCleanupError(RuntimeError):
    def __init__(self, errors: list[str]):
        super().__init__("Curățare sandbox incompletă: " + "; ".join(errors))
        self.errors = errors


@dataclass(frozen=True, slots=True)
class SandboxRun:
    profile_name: str
    container_sid: str
    staged: dict
    launch: LaunchResult
    cleanup_errors: tuple[str, ...] = field(default_factory=tuple)
    tmp_bytes_used: int = 0


def _protect(directory: Path) -> None:
    user, system = current_user_sid(), well_known_sid("S-1-5-18")
    try:
        set_protected_dacl(directory, [(user.pointer, w.GENERIC_ALL, INHERIT_ALL),
                                       (system.pointer, w.GENERIC_ALL, INHERIT_ALL)])
    finally:
        user.free()
        system.free()


def stdlib_cache(root: Path) -> Path:
    """Private stdlib zip, rebuilt if its recorded SHA-256 no longer matches."""
    cache = root / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    reject_link_chain(cache, "Cache sandbox în reparse point.")
    _protect(cache)
    target = cache / f"stdlib-{os.sys.version_info[0]}{os.sys.version_info[1]}.zip"
    digest_file = target.with_suffix(".sha256")
    if target.exists() and digest_file.exists():
        if sha256_file(target) == digest_file.read_text(encoding="ascii").strip():
            return target
    for stale in (target, digest_file):
        stale.unlink(missing_ok=True)
    partial = cache / (target.name + ".partial")
    partial.unlink(missing_ok=True)
    build_stdlib_zip(partial)
    os.replace(partial, target)
    digest_file.write_text(sha256_file(target), encoding="ascii")
    return target


def _sandbox_env(staging: StagingArea) -> dict[str, str]:
    system_root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    tmp = str(staging.tmp)
    # Windows 11 BasepConstructAppContainerEnvironment requires LOCALAPPDATA to
    # be present in lpEnvironment (otherwise CreateProcessW fails with Win32 203
    # ERROR_ENVVAR_NOT_FOUND) and rewrites TEMP/TMP/LOCALAPPDATA for the package.
    # JARVIS_SANDBOX_TMP points explicitly to the staging tmp/ directory.
    return {
        "SYSTEMROOT": system_root,
        "LOCALAPPDATA": tmp,
        "USERPROFILE": tmp,
        "TEMP": tmp,
        "TMP": tmp,
        "JARVIS_SANDBOX_TMP": tmp,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUTF8": "1",
    }


def _close_all(steps: list) -> list[str]:
    errors: list[str] = []
    for label, closer in reversed(steps):
        try:
            closer()
        except Exception as exc:  # report every cleanup failure, keep cleaning
            errors.append(f"{label}: {type(exc).__name__}: {exc}")
    return errors


def _run(root: Path, files: dict, script: str, argv: list[str], limits: SandboxLimits,
         cancel: threading.Event | None) -> SandboxRun:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    reject_link_chain(root, "Rădăcina sandbox în reparse point.")
    cleanup_stale_profiles(root / "profiles")
    stdlib_zip = stdlib_cache(root)
    steps: list = []
    result = None
    try:
        profile = AppContainerProfile(root / "profiles").create()
        steps.append(("profile", profile.close))
        staging = StagingArea(root / "runs", profile.sid, max_tmp_bytes=limits.max_tmp_bytes).create()
        steps.append(("staging", staging.close))
        executable = staging.install_runtime(stdlib_zip)
        staged = staging.stage_files(files)
        job = JobObject(memory_bytes=limits.memory_bytes, cpu_percent=limits.cpu_percent,
                        cpu_seconds=float(limits.wall_seconds)).create()
        steps.append(("job", job.close))
        staging.verify_acls()
        staging.verify_staged()
        job.verify()
        launch = launch_isolated(
            executable, ["-I", "-S", "-B", "-X", "utf8", str(staging.code / script), *argv],
            cwd=staging.code, env=_sandbox_env(staging), container_sid=profile.sid,
            job=job, out_dir=staging.out, wall_seconds=limits.wall_seconds, cancel=cancel)
        tmp_bytes_used = staging.enforce_tmp_limit(limits.max_tmp_bytes)
        result = SandboxRun(profile.name, profile.sid_string, staged, launch, tmp_bytes_used=tmp_bytes_used)
    finally:
        errors = _close_all(steps)
    if errors:
        raise SandboxCleanupError(errors)
    return result


def run_synthetic_probe(probe: str, argv: list[str], *, root: Path,
                        limits: SandboxLimits | None = None,
                        cancel: threading.Event | None = None) -> SandboxRun:
    """Run a JARVIS-shipped synthetic probe. Arbitrary/AI code is not accepted."""
    if probe not in PROBES:
        raise PermissionError("Doar probele sintetice JARVIS pot rula în sandbox (Faza 2.2B).")
    source = PROBE_DIR / probe
    if not source.is_file():
        raise StagingError("Proba sintetică lipsește.")
    return _run(root, {probe: (source, None)}, probe, list(argv), limits or SandboxLimits(), cancel)

