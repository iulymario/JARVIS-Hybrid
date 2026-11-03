"""Format structurat pentru raportarea unei execuții izolate (Faza 2.2C).

Păstrează strict separate:
1. Analiza statică a modelului AI (`ai_static_analysis`, `ai_static_review_only`).
2. Rezultatul testelor executate efectiv în sandbox (`execution_performed`, `tests_passed`).
Un test nu este NICIODATĂ marcat drept trecut pe baza afirmațiilor modelului Tester.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import re


class TestExecutionStatus(str, Enum):
    __test__ = False
    PENDING_APPROVAL = "Pending Approval"
    APPROVED = "Approved"
    PREPARING = "Preparing"
    RUNNING = "Running"
    COMPLETED = "Completed"
    FAILED = "Failed"
    CANCELLED = "Cancelled"
    ISOLATION_FAILED = "Isolation Failed"


TERMINAL_EXECUTION_STATES = frozenset({
    TestExecutionStatus.COMPLETED,
    TestExecutionStatus.FAILED,
    TestExecutionStatus.CANCELLED,
    TestExecutionStatus.ISOLATION_FAILED,
})

ACTIVE_EXECUTION_STATES = frozenset({
    TestExecutionStatus.PENDING_APPROVAL,
    TestExecutionStatus.APPROVED,
    TestExecutionStatus.PREPARING,
    TestExecutionStatus.RUNNING,
})


@dataclass(frozen=True, slots=True)
class ResourceUsageReport:
    elapsed_seconds: float = 0.0
    user_seconds: float = 0.0
    kernel_seconds: float = 0.0
    peak_process_memory_bytes: int = 0
    peak_job_memory_bytes: int = 0
    total_processes: int = 0
    active_processes: int = 0
    terminated_processes: int = 0
    tmp_bytes_used: int = 0
    tmp_bytes_limit: int = 32 * 1024 * 1024

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class IsolationVerificationReport:
    verified: bool = False
    is_appcontainer: bool = False
    appcontainer_sid_matches: bool = False
    integrity_rid: int | None = None
    capability_count: int | None = None
    job_enforced: bool = False
    dacl_protected: bool = False
    staging_cleaned: bool = False
    failure_reason: str | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class IsolatedExecutionReport:
    execution_id: str
    task_id: str | None
    request_id: str
    test_file: str
    sha256: str
    started_at: str
    finished_at: str
    exit_code: int | None
    timed_out: bool
    resource_usage: ResourceUsageReport = field(default_factory=ResourceUsageReport)
    isolation_result: IsolationVerificationReport = field(default_factory=IsolationVerificationReport)
    final_status: TestExecutionStatus = TestExecutionStatus.FAILED
    ticket_id: str | None = None
    operation_id: str | None = None
    workspace: str = ""
    command: str = ""
    ai_static_analysis: str | None = None
    execution_performed: bool = False
    tests_passed: bool = False
    stdout: str = ""
    stderr: str = ""
    error_message: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.execution_id, str) or not re.fullmatch(r"[0-9a-f]{32}", self.execution_id):
            raise ValueError("Execution ID invalid.")
        if not isinstance(self.request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", self.request_id):
            raise ValueError("Request ID invalid.")
        if not isinstance(self.sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", self.sha256):
            raise ValueError("SHA-256 invalid.")
        if not isinstance(self.test_file, str) or not self.test_file.strip():
            raise ValueError("Fișier de test invalid.")
        status = TestExecutionStatus(self.final_status)
        object.__setattr__(self, "final_status", status)

        verified_pass = (
            self.execution_performed is True
            and self.isolation_result.verified is True
            and self.timed_out is False
            and self.exit_code == 0
            and status == TestExecutionStatus.COMPLETED
        )
        if self.tests_passed is True and not verified_pass:
            raise ValueError(
                "Un test nu poate fi marcat drept trecut fără execuție izolată verificată cu exit_code 0."
            )
        if status == TestExecutionStatus.COMPLETED and not (
            self.execution_performed is True
            and self.isolation_result.verified is True
            and self.timed_out is False
            and self.exit_code == 0
        ):
            raise ValueError(
                "Starea Completed necesită execuție izolată verificată fără timeout și exit_code 0."
            )

    @property
    def verification_mode(self) -> str:
        if self.execution_performed and self.isolation_result.verified:
            return "isolated_sandbox_execution"
        return "ai_static_review_only"

    def to_dict(self) -> dict[str, object]:
        return {
            "execution_id": self.execution_id,
            "task_id": self.task_id,
            "request_id": self.request_id,
            "ticket_id": self.ticket_id,
            "operation_id": self.operation_id,
            "workspace": self.workspace,
            "test_file": self.test_file,
            "command": self.command,
            "sha256": self.sha256,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "exit_code": self.exit_code,
            "timed_out": self.timed_out,
            "resource_usage": self.resource_usage.to_dict(),
            "isolation_result": self.isolation_result.to_dict(),
            "final_status": self.final_status.value,
            "execution_performed": self.execution_performed,
            "tests_passed": self.tests_passed,
            "verification_mode": self.verification_mode,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "error_message": self.error_message,
            "ai_static_review": {
                "analysis": self.ai_static_analysis,
                "authoritative_for_pass": False,
            },
            "executed_test_result": {
                "execution_performed": self.execution_performed,
                "tests_passed": self.tests_passed,
                "exit_code": self.exit_code,
                "timed_out": self.timed_out,
                "isolation_verified": self.isolation_result.verified,
                "final_status": self.final_status.value,
            },
        }


def combine_static_and_execution_report(
    ai_static_analysis: str | None,
    execution_report: IsolatedExecutionReport | None,
) -> dict[str, object]:
    """Păstrează separat analiza statică AI și rezultatul testelor executate efectiv."""
    executed_passed = bool(
        execution_report is not None
        and execution_report.execution_performed is True
        and execution_report.tests_passed is True
        and execution_report.isolation_result.verified is True
        and execution_report.exit_code == 0
        and execution_report.final_status == TestExecutionStatus.COMPLETED
    )
    return {
        "ai_static_analysis": {
            "text": ai_static_analysis,
            "verification_mode": "ai_static_review_only",
            "tests_executed": False,
            "authoritative_for_pass": False,
        },
        "executed_test_result": (
            execution_report.to_dict() if execution_report is not None else None
        ),
        "execution_performed": bool(
            execution_report is not None and execution_report.execution_performed
        ),
        "tests_passed": executed_passed,
        "final_status": (
            execution_report.final_status.value
            if execution_report is not None
            else TestExecutionStatus.PENDING_APPROVAL.value
        ),
    }
