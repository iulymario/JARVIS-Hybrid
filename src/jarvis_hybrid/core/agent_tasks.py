"""Identificarea sarcinilor și interfața de orchestrare Coder -> Tester -> Sandbox (Faza 2.3A)."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from uuid import uuid4

from jarvis_hybrid.core.cancellation import CancellationToken
from jarvis_hybrid.core.test_approval_service import (
    _reject_agent_activation,
    issue_execution_ticket,
    review_registered_test,
)
from jarvis_hybrid.core.test_execution_policy import (
    ALLOWED_COMMAND,
    ALLOWED_TEST_FILE,
    create_test_approval_request,
)
from jarvis_hybrid.core.test_execution_report import (
    IsolatedExecutionReport,
    combine_static_and_execution_report,
)
from jarvis_hybrid.security.gate import SecurityGate


class AgentTaskStatus(str, Enum):
    CREATED = "created"
    CODING = "coding"
    TESTING = "testing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class AgentTask:
    description: str
    task_id: str = field(
        default_factory=lambda: uuid4().hex
    )
    status: AgentTaskStatus = AgentTaskStatus.CREATED
    coder_session: str | None = None
    tester_session: str | None = None
    coder_result: str | None = None
    tester_report: str | None = None
    tests_executed: bool = False
    verified_test_result: dict | None = None
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    def __post_init__(self):
        if not isinstance(self.description, str):
            raise ValueError("Descrierea trebuie sa fie text.")

        if not self.description.strip():
            raise ValueError("Descrierea sarcinii este obligatorie.")

        if self.tests_executed is not False or self.verified_test_result is not None:
            raise PermissionError(
                "Execuția testelor este dezactivată până la izolarea completă."
            )

    def start_coding(self, session_id: str):
        if self.status != AgentTaskStatus.CREATED:
            raise ValueError("Tranzitie de stare invalida.")

        self.coder_session = session_id
        self.status = AgentTaskStatus.CODING

    def start_testing(self, code: str, session_id: str):
        if self.status != AgentTaskStatus.CODING:
            raise ValueError("Tranzitie de stare invalida.")

        if not isinstance(code, str) or not code.strip():
            raise ValueError("Rezultatul Coder este gol.")

        self.coder_result = code
        self.tester_session = session_id
        self.status = AgentTaskStatus.TESTING

    def complete(self, report: str):
        if self.status != AgentTaskStatus.TESTING:
            raise ValueError("Tranzitie de stare invalida.")

        if not isinstance(report, str) or not report.strip():
            raise ValueError("Raportul Tester este gol.")

        # Raportul Tester este strict o analiza AI read-only, nu un rezultat
        # obtinut prin rularea efectiva a testelor.
        self.tester_report = report
        self.tests_executed = False
        self.verified_test_result = None
        self.status = AgentTaskStatus.COMPLETED

    def fail(self):
        if self.status == AgentTaskStatus.COMPLETED:
            raise ValueError("Sarcina finalizata nu poate esua.")

        self.status = AgentTaskStatus.FAILED

    def summary(self) -> dict:
        """Returneaza starea curenta a sarcinii."""
        return {
            "task_id": self.task_id,
            "description": self.description,
            "status": self.status.value,
            "coder_session": self.coder_session,
            "tester_session": self.tester_session,
            "has_coder_result": bool(self.coder_result),
            "has_tester_report": bool(self.tester_report),
            "tests_executed": False,
            "has_verified_test_result": False,
            "verification_mode": "ai_static_review_only",
            "created_at": self.created_at.isoformat(),
        }


class AgentTaskError(RuntimeError):
    """Eroare de orchestrare care pastreaza sarcina esuata."""

    def __init__(self, message: str, task: AgentTask):
        super().__init__(message)
        self.task = task

    def summary(self) -> dict:
        return self.task.summary()


class OrchestrationStage(str, Enum):
    CREATED = "created"
    CODER_GENERATED = "coder_generated"
    TESTER_STATIC_REVIEWED = "tester_static_reviewed"
    TEST_PROPOSED = "test_proposed"
    HUMAN_APPROVED = "human_approved"
    SANDBOX_EXECUTED = "sandbox_executed"
    RETURNED_TO_TESTER = "returned_to_tester"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class TesterFeedbackEnvelope:
    __test__ = False

    task_id: str
    stage: str
    ai_static_analysis: str | None
    sandbox_report: IsolatedExecutionReport | None
    execution_performed: bool
    overall_tests_passed: bool

    def to_dict(self) -> dict[str, object]:
        combined = combine_static_and_execution_report(
            self.ai_static_analysis, self.sandbox_report
        )
        ai_review = dict(combined["ai_static_analysis"])  # type: ignore[arg-type]
        ai_review["trusted_for_pass_fail"] = False
        return {
            "task_id": self.task_id,
            "stage": self.stage,
            "ai_static_review": ai_review,
            "sandbox_execution_evidence": combined["executed_test_result"],
            "execution_performed": combined["execution_performed"],
            "overall_tests_passed": combined["tests_passed"],
        }


@dataclass(frozen=True, slots=True)
class CoderTesterSandboxPipeline:
    """Interfață imutabilă pentru fluxul Coder -> Tester -> Propunere -> Aprobare -> Sandbox -> Tester.

    Nicio tranziție nu declanșează autonom pasul următor, iar Coder/Tester nu pot
    emite confirmarea operatorului uman.
    """

    task_id: str
    description: str
    workspace: str
    stage: OrchestrationStage = OrchestrationStage.CREATED
    coder_session: str | None = None
    tester_session: str | None = None
    proposed_code: str | None = None
    tester_static_report: str | None = None
    request_id: str | None = None
    sandbox_report: IsolatedExecutionReport | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.task_id, str) or not self.task_id.strip():
            raise ValueError("Task ID obligatoriu.")
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError("Descrierea sarcinii este obligatorie.")
        if not isinstance(self.workspace, str) or not self.workspace.strip():
            raise ValueError("Workspace obligatoriu.")

    def record_coder_changes(
        self,
        *,
        coder_session: str,
        proposed_code: str,
    ) -> CoderTesterSandboxPipeline:
        if self.stage != OrchestrationStage.CREATED:
            raise ValueError("Stare invalidă pentru înregistrarea modificărilor Coder.")
        if not isinstance(coder_session, str) or not coder_session.strip():
            raise ValueError("Sesiune Coder invalidă.")
        if not isinstance(proposed_code, str) or not proposed_code.strip():
            raise ValueError("Codul propus de Coder este gol.")
        return replace(
            self,
            stage=OrchestrationStage.CODER_GENERATED,
            coder_session=coder_session,
            proposed_code=proposed_code,
        )

    def record_tester_static_review(
        self,
        *,
        tester_session: str,
        static_report: str,
    ) -> CoderTesterSandboxPipeline:
        if self.stage != OrchestrationStage.CODER_GENERATED:
            raise ValueError("Stare invalidă pentru analiza statică Tester.")
        if not isinstance(tester_session, str) or not tester_session.strip():
            raise ValueError("Sesiune Tester invalidă.")
        if not isinstance(static_report, str) or not static_report.strip():
            raise ValueError("Raportul static Tester este gol.")
        return replace(
            self,
            stage=OrchestrationStage.TESTER_STATIC_REVIEWED,
            tester_session=tester_session,
            tester_static_report=static_report,
        )

    def propose_test_for_approval(
        self,
        approval_store,
        *,
        test_file: str = ALLOWED_TEST_FILE,
        command: str = ALLOWED_COMMAND,
    ) -> CoderTesterSandboxPipeline:
        if self.stage != OrchestrationStage.TESTER_STATIC_REVIEWED:
            raise ValueError("Testul poate fi propus doar după analiza statică Tester.")
        req = create_test_approval_request(self.workspace, test_file, command)
        if not approval_store.register(req):
            raise ValueError("Înregistrarea propunerii de test în SQLite a eșuat.")
        return replace(
            self,
            stage=OrchestrationStage.TEST_PROPOSED,
            request_id=req["request_id"],
        )

    def record_human_approval(
        self,
        approval_store,
        *,
        gate: SecurityGate,
        confirm,
        token=None,
        caller_source: str = "local_human_workflow",
    ) -> CoderTesterSandboxPipeline:
        _reject_agent_activation(caller_source, self)
        if self.stage != OrchestrationStage.TEST_PROPOSED or not self.request_id:
            raise ValueError("Nu există o propunere de test în așteptarea aprobării umane.")
        review_registered_test(
            approval_store,
            self.request_id,
            gate,
            token or CancellationToken(),
            confirm,
        )
        return replace(self, stage=OrchestrationStage.HUMAN_APPROVED)

    def execute_approved_in_sandbox(
        self,
        approval_store,
        sandbox,
        *,
        gate: SecurityGate,
        confirm,
        token=None,
        execution_store=None,
        sandbox_root: Path | None = None,
        limits=None,
        caller_source: str = "local_human_workflow",
    ) -> CoderTesterSandboxPipeline:
        _reject_agent_activation(caller_source, self)
        if self.stage != OrchestrationStage.HUMAN_APPROVED or not self.request_id:
            raise PermissionError("Execuția în sandbox necesită o aprobare umană prealabilă.")
        approved = approval_store.get(self.request_id)
        if approved is None or approved.get("status") != "approved":
            raise PermissionError("Aprobarea nu este validă în SQLite.")
        ticket = issue_execution_ticket(
            approval_store,
            approved,
            operation_id=f"op-{uuid4().hex[:12]}",
            gate=gate,
            token=token,
            task_id=self.task_id,
            caller_source=caller_source,
        )
        report = sandbox.execute_approved_test(
            ticket,
            gate=gate,
            confirm=confirm,
            token=token,
            execution_store=execution_store,
            sandbox_root=sandbox_root,
            limits=limits,
            ai_static_analysis=self.tester_static_report,
            caller_source=caller_source,
        )
        return replace(
            self,
            stage=OrchestrationStage.RETURNED_TO_TESTER,
            sandbox_report=report,
        )

    def build_tester_feedback(self) -> TesterFeedbackEnvelope:
        combined = combine_static_and_execution_report(
            self.tester_static_report,
            self.sandbox_report,
        )
        return TesterFeedbackEnvelope(
            task_id=self.task_id,
            stage=self.stage.value,
            ai_static_analysis=self.tester_static_report,
            sandbox_report=self.sandbox_report,
            execution_performed=bool(combined["execution_performed"]),
            overall_tests_passed=bool(combined["tests_passed"]),
        )

