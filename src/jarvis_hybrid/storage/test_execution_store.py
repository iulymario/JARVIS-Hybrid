"""Persistență SQLite cu tranzacții atomice pentru execuțiile izolate de teste (Faza 2.2C)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import sqlite3

from jarvis_hybrid.core.test_execution_report import (
    ACTIVE_EXECUTION_STATES,
    IsolatedExecutionReport,
    TERMINAL_EXECUTION_STATES,
    TestExecutionStatus,
)
from jarvis_hybrid.storage.database import Database

ALLOWED_STATUS_VALUES = tuple(s.value for s in TestExecutionStatus)
TERMINAL_STATUS_VALUES = frozenset(s.value for s in TERMINAL_EXECUTION_STATES)
ACTIVE_STATUS_VALUES = frozenset(s.value for s in ACTIVE_EXECUTION_STATES)


class TestExecutionStore:
    __test__ = False

    def __init__(self, database: Database):
        self.database = database

    def initialize(self) -> None:
        with self.database.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS test_executions (
                    execution_id TEXT PRIMARY KEY,
                    task_id TEXT,
                    request_id TEXT NOT NULL,
                    ticket_id TEXT,
                    operation_id TEXT,
                    workspace TEXT NOT NULL,
                    test_file TEXT NOT NULL,
                    command TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    final_status TEXT NOT NULL
                        CHECK(final_status IN (
                            'Pending Approval',
                            'Approved',
                            'Preparing',
                            'Running',
                            'Completed',
                            'Failed',
                            'Cancelled',
                            'Isolation Failed'
                        )),
                    started_at TEXT,
                    finished_at TEXT,
                    exit_code INTEGER,
                    timed_out INTEGER NOT NULL DEFAULT 0,
                    resource_usage_json TEXT NOT NULL DEFAULT '{}',
                    isolation_result_json TEXT NOT NULL DEFAULT '{}',
                    ai_static_analysis TEXT,
                    execution_performed INTEGER NOT NULL DEFAULT 0,
                    tests_passed INTEGER NOT NULL DEFAULT 0,
                    stdout TEXT NOT NULL DEFAULT '',
                    stderr TEXT NOT NULL DEFAULT '',
                    error_message TEXT,
                    updated_at TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_test_executions_request
                ON test_executions(request_id)
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_test_executions_task
                ON test_executions(task_id)
            """)

    def record_state(
        self,
        execution_id: str,
        *,
        request_id: str,
        workspace: str,
        test_file: str,
        command: str,
        sha256: str,
        status: TestExecutionStatus | str,
        task_id: str | None = None,
        ticket_id: str | None = None,
        operation_id: str | None = None,
        ai_static_analysis: str | None = None,
        error_message: str | None = None,
    ) -> bool:
        """Actualizează atomic starea unei execuții fără a suprascrie stările terminale."""
        if not isinstance(execution_id, str) or not re.fullmatch(r"[0-9a-f]{32}", execution_id):
            raise ValueError("Execution ID invalid.")
        if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_id):
            raise ValueError("Request ID invalid.")
        if not isinstance(sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise ValueError("SHA-256 invalid.")
        resolved_status = TestExecutionStatus(status).value
        now_iso = datetime.now(timezone.utc).isoformat()

        with self.database.connect() as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT final_status, started_at FROM test_executions WHERE execution_id = ?",
                (execution_id,),
            ).fetchone()
            if existing is not None:
                if existing["final_status"] in TERMINAL_STATUS_VALUES:
                    return False
                started_at = existing["started_at"] or (
                    now_iso if resolved_status == TestExecutionStatus.RUNNING.value else None
                )
                finished_at = now_iso if resolved_status in TERMINAL_STATUS_VALUES else None
                changed = db.execute(
                    """UPDATE test_executions
                          SET final_status = ?,
                              task_id = coalesce(?, task_id),
                              ticket_id = coalesce(?, ticket_id),
                              operation_id = coalesce(?, operation_id),
                              started_at = coalesce(?, started_at),
                              finished_at = coalesce(?, finished_at),
                              ai_static_analysis = coalesce(?, ai_static_analysis),
                              error_message = coalesce(?, error_message),
                              updated_at = ?
                        WHERE execution_id = ?
                          AND final_status NOT IN ('Completed', 'Failed', 'Cancelled', 'Isolation Failed')""",
                    (
                        resolved_status,
                        task_id,
                        ticket_id,
                        operation_id,
                        started_at,
                        finished_at,
                        ai_static_analysis,
                        error_message,
                        now_iso,
                        execution_id,
                    ),
                ).rowcount
                return changed == 1

            started_at = now_iso if resolved_status in {
                TestExecutionStatus.PREPARING.value,
                TestExecutionStatus.RUNNING.value,
                *TERMINAL_STATUS_VALUES,
            } else None
            finished_at = now_iso if resolved_status in TERMINAL_STATUS_VALUES else None
            db.execute(
                """INSERT INTO test_executions (
                       execution_id, task_id, request_id, ticket_id, operation_id,
                       workspace, test_file, command, sha256, final_status,
                       started_at, finished_at, ai_static_analysis, error_message, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    execution_id,
                    task_id,
                    request_id,
                    ticket_id,
                    operation_id,
                    workspace,
                    test_file,
                    command,
                    sha256,
                    resolved_status,
                    started_at,
                    finished_at,
                    ai_static_analysis,
                    error_message,
                    now_iso,
                ),
            )
            return True

    def save_report(self, report: IsolatedExecutionReport) -> bool:
        """Salvează atomic raportul final; refuză suprascrierea unei execuții deja anulate/finalizate."""
        if not isinstance(report, IsolatedExecutionReport):
            raise ValueError("Raport de execuție invalid.")
        now_iso = datetime.now(timezone.utc).isoformat()
        res_json = json.dumps(report.resource_usage.to_dict(), ensure_ascii=False)
        iso_json = json.dumps(report.isolation_result.to_dict(), ensure_ascii=False)

        with self.database.connect() as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT final_status, exit_code FROM test_executions WHERE execution_id = ?",
                (report.execution_id,),
            ).fetchone()
            if existing is not None:
                if (
                    existing["final_status"] == TestExecutionStatus.CANCELLED.value
                    and report.final_status == TestExecutionStatus.CANCELLED
                    and existing["exit_code"] is None
                ):
                    changed = db.execute(
                        """UPDATE test_executions
                              SET finished_at = ?,
                                  exit_code = ?,
                                  timed_out = ?,
                                  resource_usage_json = ?,
                                  isolation_result_json = ?,
                                  execution_performed = ?,
                                  tests_passed = 0,
                                  stdout = ?,
                                  stderr = ?,
                                  error_message = coalesce(?, error_message),
                                  updated_at = ?
                            WHERE execution_id = ?
                              AND final_status = 'Cancelled'
                              AND exit_code IS NULL""",
                        (
                            report.finished_at,
                            report.exit_code,
                            int(report.timed_out),
                            res_json,
                            iso_json,
                            int(report.execution_performed),
                            report.stdout,
                            report.stderr,
                            report.error_message,
                            now_iso,
                            report.execution_id,
                        ),
                    ).rowcount
                    return changed == 1
                if existing["final_status"] in TERMINAL_STATUS_VALUES:
                    return False
                changed = db.execute(
                    """UPDATE test_executions
                          SET task_id = coalesce(?, task_id),
                              ticket_id = coalesce(?, ticket_id),
                              operation_id = coalesce(?, operation_id),
                              workspace = ?,
                              test_file = ?,
                              command = ?,
                              sha256 = ?,
                              final_status = ?,
                              started_at = ?,
                              finished_at = ?,
                              exit_code = ?,
                              timed_out = ?,
                              resource_usage_json = ?,
                              isolation_result_json = ?,
                              ai_static_analysis = coalesce(?, ai_static_analysis),
                              execution_performed = ?,
                              tests_passed = ?,
                              stdout = ?,
                              stderr = ?,
                              error_message = ?,
                              updated_at = ?
                        WHERE execution_id = ?
                          AND final_status NOT IN ('Completed', 'Failed', 'Cancelled', 'Isolation Failed')""",
                    (
                        report.task_id,
                        report.ticket_id,
                        report.operation_id,
                        report.workspace,
                        report.test_file,
                        report.command,
                        report.sha256,
                        report.final_status.value,
                        report.started_at,
                        report.finished_at,
                        report.exit_code,
                        int(report.timed_out),
                        res_json,
                        iso_json,
                        report.ai_static_analysis,
                        int(report.execution_performed),
                        int(report.tests_passed),
                        report.stdout,
                        report.stderr,
                        report.error_message,
                        now_iso,
                        report.execution_id,
                    ),
                ).rowcount
                return changed == 1

            db.execute(
                """INSERT INTO test_executions (
                       execution_id, task_id, request_id, ticket_id, operation_id,
                       workspace, test_file, command, sha256, final_status,
                       started_at, finished_at, exit_code, timed_out,
                       resource_usage_json, isolation_result_json, ai_static_analysis,
                       execution_performed, tests_passed, stdout, stderr, error_message, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    report.execution_id,
                    report.task_id,
                    report.request_id,
                    report.ticket_id,
                    report.operation_id,
                    report.workspace,
                    report.test_file,
                    report.command,
                    report.sha256,
                    report.final_status.value,
                    report.started_at,
                    report.finished_at,
                    report.exit_code,
                    int(report.timed_out),
                    res_json,
                    iso_json,
                    report.ai_static_analysis,
                    int(report.execution_performed),
                    int(report.tests_passed),
                    report.stdout,
                    report.stderr,
                    report.error_message,
                    now_iso,
                ),
            )
            return True

    def cancel_active_executions(self, reason: str = "Emergency Stop activ.") -> int:
        """Trece atomic toate execuțiile active în starea Cancelled la Emergency Stop."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.database.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                """UPDATE test_executions
                      SET final_status = 'Cancelled',
                          finished_at = coalesce(finished_at, ?),
                          tests_passed = 0,
                          error_message = coalesce(error_message, ?),
                          updated_at = ?
                    WHERE final_status IN ('Pending Approval', 'Approved', 'Preparing', 'Running')""",
                (now_iso, reason, now_iso),
            ).rowcount
        return changed

    def reconcile_interrupted_executions(
        self,
        reason: str = "Execuție întreruptă la repornirea aplicației.",
    ) -> int:
        """Marchează atomic execuțiile rămase în Preparing/Running drept Failed la repornire."""
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.database.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                """UPDATE test_executions
                      SET final_status = 'Failed',
                          finished_at = coalesce(finished_at, ?),
                          tests_passed = 0,
                          error_message = coalesce(error_message, ?),
                          updated_at = ?
                    WHERE final_status IN ('Preparing', 'Running')""",
                (now_iso, reason, now_iso),
            ).rowcount
        return changed

    def _deserialize(self, row: sqlite3.Row | None) -> dict[str, object] | None:
        if row is None:
            return None
        data = dict(row)
        data["timed_out"] = bool(data.get("timed_out"))
        data["execution_performed"] = bool(data.get("execution_performed"))
        data["tests_passed"] = bool(data.get("tests_passed"))
        data["resource_usage"] = json.loads(data.get("resource_usage_json") or "{}")
        data["isolation_result"] = json.loads(data.get("isolation_result_json") or "{}")
        return data

    def get(self, execution_id: str) -> dict[str, object] | None:
        with self.database.connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute(
                "SELECT * FROM test_executions WHERE execution_id = ?",
                (execution_id,),
            ).fetchone()
        return self._deserialize(row)

    def get_by_request(self, request_id: str) -> list[dict[str, object]]:
        with self.database.connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT * FROM test_executions WHERE request_id = ? ORDER BY updated_at DESC",
                (request_id,),
            ).fetchall()
        return [self._deserialize(r) for r in rows if r is not None]

    def list_executions(self, limit: int = 50) -> list[dict[str, object]]:
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("Limit trebuie să fie între 1 și 500.")
        with self.database.connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT * FROM test_executions ORDER BY updated_at DESC, execution_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._deserialize(r) for r in rows if r is not None]
