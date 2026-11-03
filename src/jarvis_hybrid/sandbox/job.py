"""Windows Job Object enforcing the sandbox resource contract.

Limits are applied and then READ BACK from the kernel; any mismatch or any
failed SetInformationJobObject call raises, so no process is ever launched
into a partially configured job.
"""
from __future__ import annotations

import ctypes
import os
from dataclasses import dataclass

from jarvis_hybrid.sandbox import _winapi as w

REQUIRED_FLAGS = (
    w.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
    | w.JOB_OBJECT_LIMIT_PROCESS_MEMORY
    | w.JOB_OBJECT_LIMIT_JOB_MEMORY
    | w.JOB_OBJECT_LIMIT_JOB_TIME
    | w.JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
    | w.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
)
FORBIDDEN_FLAGS = w.JOB_OBJECT_LIMIT_BREAKAWAY_OK | w.JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK


class JobObjectError(RuntimeError):
    """The job could not be created or its limits could not be verified."""


@dataclass(frozen=True, slots=True)
class JobAccounting:
    total_processes: int
    active_processes: int
    terminated_processes: int
    user_seconds: float
    kernel_seconds: float
    peak_job_memory: int
    peak_process_memory: int


def cpu_rate_for(cpu_percent: int) -> int:
    """CpuRate is in 1/100 % of ALL logical processors (documented semantics)."""
    if not 1 <= cpu_percent <= 100:
        raise ValueError("cpu_percent invalid.")
    return cpu_percent * 100


class JobObject:
    def __init__(self, *, memory_bytes: int, cpu_percent: int, cpu_seconds: float):
        self.memory_bytes = memory_bytes
        self.cpu_percent = cpu_percent
        self.cpu_seconds = cpu_seconds
        self.handle = None

    def create(self) -> "JobObject":
        handle = w.CreateJobObjectW(None, None)
        w.check(handle, "CreateJobObjectW")
        self.handle = handle
        try:
            self._apply_limits()
            self._apply_cpu_rate()
            self._apply_ui_restrictions()
            self.verify()
        except Exception:
            self.close()
            raise
        return self

    def _set(self, info_class: int, struct) -> None:
        ok = w.SetInformationJobObject(self.handle, info_class, ctypes.byref(struct), ctypes.sizeof(struct))
        if not ok:
            code = ctypes.get_last_error()
            raise JobObjectError(f"SetInformationJobObject({info_class}) a eșuat (Win32 {code}).")

    def _query(self, info_class: int, struct):
        ok = w.QueryInformationJobObject(self.handle, info_class, ctypes.byref(struct), ctypes.sizeof(struct), None)
        if not ok:
            code = ctypes.get_last_error()
            raise JobObjectError(f"QueryInformationJobObject({info_class}) a eșuat (Win32 {code}).")
        return struct

    def _apply_limits(self) -> None:
        info = w.JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        basic = info.BasicLimitInformation
        basic.LimitFlags = REQUIRED_FLAGS
        basic.ActiveProcessLimit = 1
        basic.PerJobUserTimeLimit = int(self.cpu_seconds * 10_000_000)
        info.ProcessMemoryLimit = self.memory_bytes
        info.JobMemoryLimit = self.memory_bytes
        self._set(w.JobObjectExtendedLimitInformation, info)

    def _apply_cpu_rate(self) -> None:
        info = w.JOBOBJECT_CPU_RATE_CONTROL_INFORMATION()
        info.ControlFlags = w.JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | w.JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP
        info.CpuRate = cpu_rate_for(self.cpu_percent)
        self._set(w.JobObjectCpuRateControlInformation, info)

    def _apply_ui_restrictions(self) -> None:
        info = w.JOBOBJECT_BASIC_UI_RESTRICTIONS(w.JOB_OBJECT_UILIMIT_ALL)
        self._set(w.JobObjectBasicUIRestrictions, info)

    def verify(self) -> None:
        """Read the limits back from the kernel; mismatch = refuse to launch."""
        info = self._query(w.JobObjectExtendedLimitInformation, w.JOBOBJECT_EXTENDED_LIMIT_INFORMATION())
        flags = info.BasicLimitInformation.LimitFlags
        problems = []
        if flags & REQUIRED_FLAGS != REQUIRED_FLAGS:
            problems.append(f"flags 0x{flags:08X}")
        if flags & FORBIDDEN_FLAGS:
            problems.append("breakaway permis")
        if info.BasicLimitInformation.ActiveProcessLimit != 1:
            problems.append("ActiveProcessLimit")
        if info.JobMemoryLimit != self.memory_bytes or info.ProcessMemoryLimit != self.memory_bytes:
            problems.append("memorie")
        cpu = self._query(w.JobObjectCpuRateControlInformation, w.JOBOBJECT_CPU_RATE_CONTROL_INFORMATION())
        expected = w.JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | w.JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP
        if cpu.ControlFlags & expected != expected or cpu.CpuRate != cpu_rate_for(self.cpu_percent):
            problems.append("CPU rate")
        ui = self._query(w.JobObjectBasicUIRestrictions, w.JOBOBJECT_BASIC_UI_RESTRICTIONS())
        if ui.UIRestrictionsClass & w.JOB_OBJECT_UILIMIT_ALL != w.JOB_OBJECT_UILIMIT_ALL:
            problems.append("UI restrictions")
        if problems:
            raise JobObjectError("Limitele Job Object nu au fost confirmate: " + ", ".join(problems))

    def accounting(self) -> JobAccounting:
        acct = self._query(w.JobObjectBasicAccountingInformation, w.JOBOBJECT_BASIC_ACCOUNTING_INFORMATION())
        ext = self._query(w.JobObjectExtendedLimitInformation, w.JOBOBJECT_EXTENDED_LIMIT_INFORMATION())
        return JobAccounting(
            acct.TotalProcesses, acct.ActiveProcesses, acct.TotalTerminatedProcesses,
            acct.TotalUserTime / 1e7, acct.TotalKernelTime / 1e7,
            ext.PeakJobMemoryUsed, ext.PeakProcessMemoryUsed)

    def contains(self, process_handle) -> bool:
        result = w.BOOL(0)
        w.check(w.IsProcessInJob(process_handle, self.handle, ctypes.byref(result)), "IsProcessInJob")
        return bool(result.value)

    def terminate(self, exit_code: int) -> None:
        if self.handle:
            w.check(w.TerminateJobObject(self.handle, exit_code), "TerminateJobObject")

    def close(self) -> None:
        """Closing the last handle kills every process (KILL_ON_JOB_CLOSE)."""
        handle, self.handle = self.handle, None
        if handle:
            w.check(w.CloseHandle(handle), "CloseHandle(job)")

    def __enter__(self) -> "JobObject":
        return self.create()

    def __exit__(self, *exc_info) -> None:
        self.close()


def logical_processors() -> int:
    return max(1, os.cpu_count() or 1)

