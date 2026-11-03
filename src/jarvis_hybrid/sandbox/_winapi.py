"""ctypes bindings for documented Win32 APIs used by the native sandbox.

Every function has explicit argtypes/restype. Failures raise ``WinApiError``;
callers must treat any exception as "do not launch" (fail closed).
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

if sys.platform != "win32":  # pragma: no cover - import guard
    raise ImportError("jarvis_hybrid.sandbox necesită Windows.")

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
userenv = ctypes.WinDLL("userenv", use_last_error=True)

HANDLE = wintypes.HANDLE
DWORD = wintypes.DWORD
BOOL = wintypes.BOOL
PSID = ctypes.c_void_p
SIZE_T = ctypes.c_size_t
HRESULT = ctypes.c_long

INVALID_HANDLE_VALUE = HANDLE(-1).value
WAIT_OBJECT_0 = 0x0
WAIT_TIMEOUT = 0x102
WAIT_FAILED = 0xFFFFFFFF
ERROR_INSUFFICIENT_BUFFER = 122
HRESULT_ALREADY_EXISTS = ctypes.c_long(0x800700B7).value

# Job object information classes and flags (winnt.h).
JobObjectBasicAccountingInformation = 1
JobObjectBasicUIRestrictions = 4
JobObjectExtendedLimitInformation = 9
JobObjectCpuRateControlInformation = 15
JOB_OBJECT_LIMIT_JOB_TIME = 0x00000004
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400
JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x00000800
JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK = 0x00001000
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_CPU_RATE_CONTROL_ENABLE = 0x1
JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP = 0x4
JOB_OBJECT_UILIMIT_ALL = 0x000000FF

# Process creation.
CREATE_SUSPENDED = 0x00000004
DETACHED_PROCESS = 0x00000008
CREATE_UNICODE_ENVIRONMENT = 0x00000400
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
CREATE_NO_WINDOW = 0x08000000
STARTF_USESTDHANDLES = 0x00000100
PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES = 0x00020009
PROC_THREAD_ATTRIBUTE_JOB_LIST = 0x0002000D
PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY = 0x0002000E
PROCESS_CREATION_CHILD_PROCESS_RESTRICTED = 0x01

# Tokens.
TOKEN_QUERY = 0x0008
TokenUser = 1
TokenIntegrityLevel = 25
TokenIsAppContainer = 29
TokenCapabilities = 30
TokenAppContainerSid = 31
SECURITY_MANDATORY_LOW_RID = 0x1000

# ACLs.
SE_FILE_OBJECT = 1
DACL_SECURITY_INFORMATION = 0x00000004
PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000
SE_DACL_PRESENT = 0x0004
SE_DACL_PROTECTED = 0x1000
SET_ACCESS = 2
NO_INHERITANCE = 0x0
OBJECT_INHERIT_ACE = 0x1
CONTAINER_INHERIT_ACE = 0x2
TRUSTEE_IS_SID = 0
TRUSTEE_IS_UNKNOWN = 0
GENERIC_ALL = 0x10000000
FILE_GENERIC_READ = 0x00120089
FILE_GENERIC_WRITE = 0x00120116
FILE_GENERIC_EXECUTE = 0x001200A0
DELETE = 0x00010000
FILE_DELETE_CHILD = 0x00000040


class WinApiError(OSError):
    """A Win32 call failed; the sandbox must not launch."""


class LARGE_INTEGER(ctypes.Structure):
    _fields_ = [("QuadPart", ctypes.c_longlong)]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", DWORD),
        ("MinimumWorkingSetSize", SIZE_T),
        ("MaximumWorkingSetSize", SIZE_T),
        ("ActiveProcessLimit", DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", DWORD),
        ("SchedulingClass", DWORD),
    ]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", SIZE_T),
        ("JobMemoryLimit", SIZE_T),
        ("PeakProcessMemoryUsed", SIZE_T),
        ("PeakJobMemoryUsed", SIZE_T),
    ]


class JOBOBJECT_CPU_RATE_CONTROL_INFORMATION(ctypes.Structure):
    _fields_ = [("ControlFlags", DWORD), ("CpuRate", DWORD)]


class JOBOBJECT_BASIC_UI_RESTRICTIONS(ctypes.Structure):
    _fields_ = [("UIRestrictionsClass", DWORD)]


class JOBOBJECT_BASIC_ACCOUNTING_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_longlong),
        ("TotalKernelTime", ctypes.c_longlong),
        ("ThisPeriodTotalUserTime", ctypes.c_longlong),
        ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
        ("TotalPageFaultCount", DWORD),
        ("TotalProcesses", DWORD),
        ("ActiveProcesses", DWORD),
        ("TotalTerminatedProcesses", DWORD),
    ]


class SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Sid", PSID), ("Attributes", DWORD)]


class SECURITY_CAPABILITIES(ctypes.Structure):
    _fields_ = [
        ("AppContainerSid", PSID),
        ("Capabilities", ctypes.POINTER(SID_AND_ATTRIBUTES)),
        ("CapabilityCount", DWORD),
        ("Reserved", DWORD),
    ]


class TOKEN_GROUPS_HEADER(ctypes.Structure):
    _fields_ = [("GroupCount", DWORD)]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR), ("dwX", DWORD), ("dwY", DWORD),
        ("dwXSize", DWORD), ("dwYSize", DWORD), ("dwXCountChars", DWORD),
        ("dwYCountChars", DWORD), ("dwFillAttribute", DWORD), ("dwFlags", DWORD),
        ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.c_void_p), ("hStdInput", HANDLE),
        ("hStdOutput", HANDLE), ("hStdError", HANDLE),
    ]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", HANDLE), ("hThread", HANDLE),
                ("dwProcessId", DWORD), ("dwThreadId", DWORD)]


class TRUSTEE_W(ctypes.Structure):
    _fields_ = [
        ("pMultipleTrustee", ctypes.c_void_p), ("MultipleTrusteeOperation", ctypes.c_int),
        ("TrusteeForm", ctypes.c_int), ("TrusteeType", ctypes.c_int),
        ("ptstrName", ctypes.c_void_p),
    ]


class EXPLICIT_ACCESS_W(ctypes.Structure):
    _fields_ = [("grfAccessPermissions", DWORD), ("grfAccessMode", ctypes.c_int),
                ("grfInheritance", DWORD), ("Trustee", TRUSTEE_W)]


def _bind(dll, name, restype, *argtypes):
    function = getattr(dll, name)
    function.restype = restype
    function.argtypes = argtypes
    return function


CreateJobObjectW = _bind(kernel32, "CreateJobObjectW", HANDLE, ctypes.c_void_p, wintypes.LPCWSTR)
SetInformationJobObject = _bind(kernel32, "SetInformationJobObject", BOOL, HANDLE, ctypes.c_int, ctypes.c_void_p, DWORD)
QueryInformationJobObject = _bind(kernel32, "QueryInformationJobObject", BOOL, HANDLE, ctypes.c_int, ctypes.c_void_p, DWORD, ctypes.POINTER(DWORD))
TerminateJobObject = _bind(kernel32, "TerminateJobObject", BOOL, HANDLE, ctypes.c_uint)
IsProcessInJob = _bind(kernel32, "IsProcessInJob", BOOL, HANDLE, HANDLE, ctypes.POINTER(BOOL))
CloseHandle = _bind(kernel32, "CloseHandle", BOOL, HANDLE)
InitializeProcThreadAttributeList = _bind(kernel32, "InitializeProcThreadAttributeList", BOOL, ctypes.c_void_p, DWORD, DWORD, ctypes.POINTER(SIZE_T))
UpdateProcThreadAttribute = _bind(kernel32, "UpdateProcThreadAttribute", BOOL, ctypes.c_void_p, DWORD, SIZE_T, ctypes.c_void_p, SIZE_T, ctypes.c_void_p, ctypes.c_void_p)
DeleteProcThreadAttributeList = _bind(kernel32, "DeleteProcThreadAttributeList", None, ctypes.c_void_p)
CreateProcessW = _bind(kernel32, "CreateProcessW", BOOL, wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, BOOL, DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOEXW), ctypes.POINTER(PROCESS_INFORMATION))
ResumeThread = _bind(kernel32, "ResumeThread", DWORD, HANDLE)
TerminateProcess = _bind(kernel32, "TerminateProcess", BOOL, HANDLE, ctypes.c_uint)
WaitForSingleObject = _bind(kernel32, "WaitForSingleObject", DWORD, HANDLE, DWORD)
GetExitCodeProcess = _bind(kernel32, "GetExitCodeProcess", BOOL, HANDLE, ctypes.POINTER(DWORD))
GetCurrentProcess = _bind(kernel32, "GetCurrentProcess", HANDLE)
LocalFree = _bind(kernel32, "LocalFree", ctypes.c_void_p, ctypes.c_void_p)

OpenProcessToken = _bind(advapi32, "OpenProcessToken", BOOL, HANDLE, DWORD, ctypes.POINTER(HANDLE))
GetTokenInformation = _bind(advapi32, "GetTokenInformation", BOOL, HANDLE, ctypes.c_int, ctypes.c_void_p, DWORD, ctypes.POINTER(DWORD))
GetSidSubAuthorityCount = _bind(advapi32, "GetSidSubAuthorityCount", ctypes.POINTER(ctypes.c_ubyte), PSID)
GetSidSubAuthority = _bind(advapi32, "GetSidSubAuthority", ctypes.POINTER(DWORD), PSID, DWORD)
EqualSid = _bind(advapi32, "EqualSid", BOOL, PSID, PSID)
ConvertSidToStringSidW = _bind(advapi32, "ConvertSidToStringSidW", BOOL, PSID, ctypes.POINTER(wintypes.LPWSTR))
ConvertStringSidToSidW = _bind(advapi32, "ConvertStringSidToSidW", BOOL, wintypes.LPCWSTR, ctypes.POINTER(PSID))
FreeSid = _bind(advapi32, "FreeSid", ctypes.c_void_p, PSID)
SetEntriesInAclW = _bind(advapi32, "SetEntriesInAclW", DWORD, ctypes.c_ulong, ctypes.POINTER(EXPLICIT_ACCESS_W), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
SetNamedSecurityInfoW = _bind(advapi32, "SetNamedSecurityInfoW", DWORD, wintypes.LPWSTR, ctypes.c_int, DWORD, PSID, PSID, ctypes.c_void_p, ctypes.c_void_p)
GetNamedSecurityInfoW = _bind(advapi32, "GetNamedSecurityInfoW", DWORD, wintypes.LPCWSTR, ctypes.c_int, DWORD, ctypes.POINTER(PSID), ctypes.POINTER(PSID), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p))
GetSecurityDescriptorControl = _bind(advapi32, "GetSecurityDescriptorControl", BOOL, ctypes.c_void_p, ctypes.POINTER(wintypes.WORD), ctypes.POINTER(DWORD))

CreateAppContainerProfile = _bind(userenv, "CreateAppContainerProfile", HRESULT, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(SID_AND_ATTRIBUTES), DWORD, ctypes.POINTER(PSID))
DeleteAppContainerProfile = _bind(userenv, "DeleteAppContainerProfile", HRESULT, wintypes.LPCWSTR)
DeriveAppContainerSidFromAppContainerName = _bind(userenv, "DeriveAppContainerSidFromAppContainerName", HRESULT, wintypes.LPCWSTR, ctypes.POINTER(PSID))


def check(ok, what: str):
    """Raise WinApiError with GetLastError when a BOOL/handle call failed."""
    if not ok:
        code = ctypes.get_last_error()
        raise WinApiError(code, f"{what} a eșuat (Win32 {code}).")
    return ok


def check_hresult(hr: int, what: str) -> None:
    if hr != 0:
        raise WinApiError(hr & 0xFFFFFFFF, f"{what} a eșuat (HRESULT 0x{hr & 0xFFFFFFFF:08X}).")


def check_status(status: int, what: str) -> None:
    if status != 0:
        raise WinApiError(status, f"{what} a eșuat (Win32 {status}).")


def sid_to_string(sid) -> str:
    text = wintypes.LPWSTR()
    check(ConvertSidToStringSidW(sid, ctypes.byref(text)), "ConvertSidToStringSidW")
    try:
        return text.value
    finally:
        LocalFree(text)


def token_information(token, info_class: int) -> ctypes.Array:
    """Return the raw buffer for GetTokenInformation(info_class)."""
    needed = DWORD(0)
    GetTokenInformation(token, info_class, None, 0, ctypes.byref(needed))
    if needed.value == 0:
        check(False, "GetTokenInformation(size)")
    buffer = (ctypes.c_byte * needed.value)()
    check(GetTokenInformation(token, info_class, buffer, needed, ctypes.byref(needed)),
          "GetTokenInformation")
    return buffer

