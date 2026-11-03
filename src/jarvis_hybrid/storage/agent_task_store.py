"""Persistenta SQLite pentru sarcinile agentilor JARVIS."""

from jarvis_hybrid.core.agent_tasks import AgentTask, AgentTaskStatus
from jarvis_hybrid.storage.database import Database


class AgentTaskStore:
    def __init__(self, database: Database):
        self.database = database

    def initialize(self):
        """Creeaza tabela separata, fara a altera tabelele existente."""
        with self.database.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS agent_tasks (
                    task_id TEXT PRIMARY KEY,
                    description TEXT NOT NULL,
                    status TEXT NOT NULL,
                    coder_session TEXT,
                    tester_session TEXT,
                    coder_result TEXT,
                    tester_report TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL
                )
            """)

    def save(self, task: AgentTask, error_message: str | None = None):
        """Salveaza sau actualizeaza o sarcina."""
        with self.database.connect() as db:
            db.execute("""
                INSERT INTO agent_tasks (
                    task_id, description, status,
                    coder_session, tester_session,
                    coder_result, tester_report,
                    error_message, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    description=excluded.description,
                    status=excluded.status,
                    coder_session=excluded.coder_session,
                    tester_session=excluded.tester_session,
                    coder_result=excluded.coder_result,
                    tester_report=excluded.tester_report,
                    error_message=excluded.error_message
            """, (
                task.task_id,
                task.description,
                task.status.value,
                task.coder_session,
                task.tester_session,
                task.coder_result,
                task.tester_report,
                error_message,
                task.created_at.isoformat(),
            ))

    def get(self, task_id: str) -> dict | None:
        """Recupereaza o sarcina dupa ID."""
        with self.database.connect() as db:
            db.row_factory = __import__("sqlite3").Row

            row = db.execute("""
                SELECT * FROM agent_tasks
                WHERE task_id = ?
            """, (task_id,)).fetchone()

        return dict(row) if row else None

    def list_tasks(self, limit: int = 50) -> list[dict]:
        """Returneaza ultimele sarcini salvate."""
        if not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("Limit invalid.")

        with self.database.connect() as db:
            db.row_factory = __import__("sqlite3").Row

            rows = db.execute("""
                SELECT * FROM agent_tasks
                ORDER BY created_at DESC, task_id DESC
                LIMIT ?
            """, (limit,)).fetchall()

        return [dict(row) for row in rows]
