"""Launch ONE process inside an AppContainer + Job Object (internal API).

Order of operations (fail closed at every step):
1. CreateProcessW(CREATE_SUSPENDED) with SECURITY_CAPABILITIES (0 capabilities),
   JOB_LIST (job assigned atomically at creation, no race), CHILD_PROCESS_POLICY
   (restricted) and an explicit HANDLE_LIST (only NUL/stdout/stderr inherited).
2. While suspended: verify job membership and the child token (AppContainer,
   expected AppContainer SID, Low integrity, zero capabilities). Any mismatch
   terminates the suspended process; no instruction of it ever runs.
3. ResumeThread, wait in short slices (timeout + cancellation), terminate the
   whole job on timeout/cancel, then close every handle in ``finally``.
"""
from __future__ import annotations

import ctypes
import msvcrt
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from jarvis_hybrid.sandbox import _winapi as w
from jarvis_hybrid.sandbox.job import JobAccounting, JobObject
from jarvis_hybrid.security.paths import is_link_like

TIMEOUT_EXIT_CODE = 1460   # ERROR_TIMEOUT
CANCEL_EXIT_CODE = 1223    # ERROR_CANCELLED
OUTPUT_LIMIT = 256 * 1024


class LaunchError(RuntimeError):
    """The isolated process could not be created or verified."""


@dataclass(frozen=True, slots=True)
class TokenReport:
    is_appcontainer: bool
    appcontainer_sid_matches: bool
    integrity_rid: int
    capability_count: int

    @property
    def acceptable(self) -> bool:
        return (self.is_appcontainer and self.appcontainer_sid_matches
                and self.integrity_rid <= w.SECURITY_MANDATORY_LOW_RID and self.capability_count == 0)


@dataclass(frozen=True, slots=True)
class LaunchResult:
    exit_code: int
    timed_out: bool
    cancelled: bool
    elapsed: float
    stdout: str
    stderr: str
    token: TokenReport
    accounting: JobAccounting


def inspect_token(process_handle, container_sid) -> TokenReport:
    token = w.HANDLE()
    w.check(w.OpenProcessToken(process_handle, w.TOKEN_QUERY, ctypes.byref(token)), "OpenProcessToken(child)")
    try:
        is_ac = ctypes.c_uint32.from_buffer(w.token_information(token, w.TokenIsAppContainer)).value
        sid_buffer = w.token_information(token, w.TokenAppContainerSid)
        child_sid = ctypes.c_void_p.from_buffer(sid_buffer).value
        matches = bool(child_sid) and bool(w.EqualSid(child_sid, container_sid))
        label_buffer = w.token_information(token, w.TokenIntegrityLevel)
        label_sid = w.SID_AND_ATTRIBUTES.from_buffer(label_buffer).Sid
        count = w.GetSidSubAuthorityCount(label_sid)[0]
        rid = w.GetSidSubAuthority(label_sid, count - 1)[0]
        caps = w.TOKEN_GROUPS_HEADER.from_buffer(w.token_information(token, w.TokenCapabilities)).GroupCount
        return TokenReport(bool(is_ac), matches, int(rid), int(caps))
    finally:
        w.CloseHandle(token)


def _environment_block(env: dict[str, str]) -> ctypes.Array:
    items = sorted(env.items(), key=lambda kv: kv[0].upper())
    text = "".join(f"{k}={v}\0" for k, v in items) + "\0"
    return ctypes.create_unicode_buffer(text, len(text))


class _AttributeList:
    """PROC_THREAD_ATTRIBUTE_LIST; values are kept alive until close()."""

    def __init__(self, count: int):
        size = w.SIZE_T(0)
        w.InitializeProcThreadAttributeList(None, count, 0, ctypes.byref(size))
        self.buffer = (ctypes.c_byte * size.value)()
        w.check(w.InitializeProcThreadAttributeList(self.buffer, count, 0, ctypes.byref(size)),
                "InitializeProcThreadAttributeList")
        self._values: list = []
        self._initialized = True

    def add(self, attribute: int, value) -> None:
        self._values.append(value)
        w.check(w.UpdateProcThreadAttribute(self.buffer, 0, attribute, ctypes.byref(value),
                                            ctypes.sizeof(value), None, None),
                f"UpdateProcThreadAttribute(0x{attribute:X})")

    def close(self) -> None:
        if self._initialized:
            w.DeleteProcThreadAttributeList(self.buffer)
            self._initialized = False


def _open_std_handles(out_dir: Path):
    stdin = open(os.devnull, "rb")
    stdout = open(out_dir / "stdout.txt", "xb")
    stderr = open(out_dir / "stderr.txt", "xb")
    files = (stdin, stdout, stderr)
    handles = []
    for file in files:
        handle = msvcrt.get_osfhandle(file.fileno())
        os.set_handle_inheritable(handle, True)
        handles.append(handle)
    return files, handles


def _read_capped(path: Path) -> str:
    if is_link_like(path):
        raise LaunchError(f"Fișier output în reparse point neautorizat: {path.name}")
    with path.open("rb") as handle:
        return handle.read(OUTPUT_LIMIT).decode("utf-8", errors="replace")


def _wait(process, job: JobObject, wall_seconds: float, cancel: threading.Event | None):
    deadline = time.monotonic() + wall_seconds
    while True:
        status = w.WaitForSingleObject(process, 50)
        if status == w.WAIT_OBJECT_0:
            return False, False
        if status != w.WAIT_TIMEOUT:
            raise LaunchError("WaitForSingleObject a eșuat.")
        if cancel is not None and cancel.is_set():
            job.terminate(CANCEL_EXIT_CODE)
            return False, True
        if time.monotonic() >= deadline:
            job.terminate(TIMEOUT_EXIT_CODE)
            return True, False


def _create_suspended(executable: Path, argv: list[str], cwd: Path, env: dict[str, str],
                      container_sid, job: JobObject, std_handles: list[int]):
    attributes = _AttributeList(4)
    try:
        caps = w.SECURITY_CAPABILITIES(container_sid, None, 0, 0)
        attributes.add(w.PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES, caps)
        attributes.add(w.PROC_THREAD_ATTRIBUTE_JOB_LIST, (w.HANDLE * 1)(job.handle))
        attributes.add(w.PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY,
                       w.DWORD(w.PROCESS_CREATION_CHILD_PROCESS_RESTRICTED))
        attributes.add(w.PROC_THREAD_ATTRIBUTE_HANDLE_LIST, (w.HANDLE * 3)(*std_handles))
        startup = w.STARTUPINFOEXW()
        startup.StartupInfo.cb = ctypes.sizeof(startup)
        startup.StartupInfo.dwFlags = w.STARTF_USESTDHANDLES
        startup.StartupInfo.hStdInput, startup.StartupInfo.hStdOutput, startup.StartupInfo.hStdError = std_handles
        startup.lpAttributeList = ctypes.addressof(attributes.buffer)
        info = w.PROCESS_INFORMATION()
        command = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(executable), *argv]))
        # DETACHED_PROCESS prevents Windows ConDrv from spawning a child conhost.exe
        # during kernelbase.dll DllMain, which would otherwise collide with
        # PROCESS_CREATION_CHILD_PROCESS_RESTRICTED and ActiveProcessLimit=1 (0xC0000142).
        flags = (w.CREATE_SUSPENDED | w.EXTENDED_STARTUPINFO_PRESENT
                 | w.DETACHED_PROCESS | w.CREATE_UNICODE_ENVIRONMENT)
        environment = _environment_block(env)
        w.check(w.CreateProcessW(str(executable), command, None, None, True, flags,
                                 environment, str(cwd), ctypes.byref(startup), ctypes.byref(info)),
                "CreateProcessW(AppContainer)")
        return info
    finally:
        for handle in std_handles:
            try:
                os.set_handle_inheritable(handle, False)
            except OSError:
                pass
        attributes.close()


def launch_isolated(executable: Path, argv: list[str], *, cwd: Path, env: dict[str, str],
                    container_sid, job: JobObject, out_dir: Path, wall_seconds: float,
                    cancel: threading.Event | None = None) -> LaunchResult:
    files, std_handles = _open_std_handles(out_dir)
    info = None
    try:
        info = _create_suspended(executable, argv, cwd, env, container_sid, job, std_handles)
        token = inspect_token(info.hProcess, container_sid)
        if not job.contains(info.hProcess) or not token.acceptable:
            w.TerminateProcess(info.hProcess, 1)
            raise LaunchError(f"Proces suspendat respins înainte de rulare: {token}")
        started = time.monotonic()
        if w.ResumeThread(info.hThread) == 0xFFFFFFFF:
            w.TerminateProcess(info.hProcess, 1)
            raise LaunchError("ResumeThread a eșuat.")
        timed_out, cancelled = _wait(info.hProcess, job, wall_seconds, cancel)
        w.WaitForSingleObject(info.hProcess, 5000)
        elapsed = time.monotonic() - started
        code = w.DWORD()
        w.check(w.GetExitCodeProcess(info.hProcess, ctypes.byref(code)), "GetExitCodeProcess")
        accounting = job.accounting()
    finally:
        if info is not None:
            for handle in (info.hThread, info.hProcess):
                if handle:
                    w.CloseHandle(handle)
        for file in files:
            file.close()
    return LaunchResult(code.value, timed_out, cancelled, elapsed,
                        _read_capped(out_dir / "stdout.txt"), _read_capped(out_dir / "stderr.txt"),
                        token, accounting)

