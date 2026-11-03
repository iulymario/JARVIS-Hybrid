"""Registru SQLite pentru operatiile agentilor JARVIS."""

from datetime import datetime, timezone
from uuid import uuid4

from jarvis_hybrid.storage.database import Database


class AgentOperationStore:
    def __init__(self, database: Database):
        self.database = database

    def initialize(self):
        with self.database.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS agent_operations (
                    operation_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    agent_role TEXT NOT NULL
                        CHECK(agent_role IN ('coder', 'tester')),
                    session_id TEXT NOT NULL,
                    status TEXT NOT NULL
                        CHECK(status IN (
                            'reserved', 'dispatching',
                            'completed', 'unknown'
                        )),
                    created_at TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS
                    idx_agent_operations_task
                ON agent_operations(task_id)
            """)
            db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS
                    idx_agent_operations_task_role_unique
                ON agent_operations(task_id, agent_role)
            """)

            columns = {
                row[1]
                for row in db.execute(
                    "PRAGMA table_info(agent_operations)"
                ).fetchall()
            }

            if "user_message_id" not in columns:
                db.execute("""
                    ALTER TABLE agent_operations
                    ADD COLUMN user_message_id TEXT
                """)

            if "assistant_message_id" not in columns:
                db.execute("""
                    ALTER TABLE agent_operations
                    ADD COLUMN assistant_message_id TEXT
                """)

    def reserve(self, task_id: str, role: str, session_id: str) -> str:
        """Rezerva o operatie fara a apela OpenCode."""
        if not isinstance(task_id, str) or not task_id.strip():
            raise ValueError("Task ID invalid.")

        if role not in ("coder", "tester"):
            raise ValueError("Rol invalid.")

        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError("Session ID invalid.")

        operation_id = uuid4().hex

        with self.database.connect() as db:
            db.execute("""
                INSERT INTO agent_operations (
                    operation_id, task_id, agent_role,
                    session_id, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                operation_id,
                task_id,
                role,
                session_id,
                "reserved",
                datetime.now(timezone.utc).isoformat(),
            ))

        return operation_id

    def get(self, operation_id: str) -> dict | None:
        with self.database.connect() as db:
            db.row_factory = __import__("sqlite3").Row
            row = db.execute("""
                SELECT * FROM agent_operations
                WHERE operation_id = ?
            """, (operation_id,)).fetchone()

        return dict(row) if row else None

    def mark_dispatching(self, operation_id: str) -> bool:
        """Marcheaza intentia de trimitere inainte de apelul HTTP."""
        with self.database.connect() as db:
            changed = db.execute("""
                UPDATE agent_operations
                SET status = 'dispatching'
                WHERE operation_id = ?
                  AND status = 'reserved'
            """, (operation_id,)).rowcount

        return changed == 1

    def mark_unknown(self, operation_id: str) -> bool:
        """Marcheaza un rezultat incert pentru verificare manuala."""
        with self.database.connect() as db:
            changed = db.execute("""
                UPDATE agent_operations
                SET status = 'unknown'
                WHERE operation_id = ?
                  AND status = 'dispatching'
            """, (operation_id,)).rowcount

        return changed == 1

    def save_user_message_id(
        self, operation_id: str, message_id: str
    ) -> bool:
        """Salveaza ID-ul cererii, fara a suprascrie unul existent."""
        if not isinstance(message_id, str) or not message_id.startswith("msg_"):
            raise ValueError("User message ID invalid.")

        with self.database.connect() as db:
            changed = db.execute("""
                UPDATE agent_operations
                SET user_message_id = ?
                WHERE operation_id = ?
                  AND status IN ('dispatching', 'unknown')
                  AND user_message_id IS NULL
            """, (message_id, operation_id)).rowcount

        return changed == 1

    def save_assistant_message_id(
        self, operation_id: str, message_id: str
    ) -> bool:
        """Salveaza ID-ul raspunsului, daca exista cererea asociata."""
        if not isinstance(message_id, str) or not message_id.startswith("msg_"):
            raise ValueError("Assistant message ID invalid.")

        with self.database.connect() as db:
            changed = db.execute("""
                UPDATE agent_operations
                SET assistant_message_id = ?
                WHERE operation_id = ?
                  AND status IN ('dispatching', 'unknown')
                  AND user_message_id IS NOT NULL
                  AND assistant_message_id IS NULL
            """, (message_id, operation_id)).rowcount

        return changed == 1

    def mark_completed(self, operation_id: str) -> bool:
        """Finalizeaza o operatie cu ambele ID-uri salvate."""
        if not isinstance(operation_id, str) or not operation_id.strip():
            raise ValueError("Operation ID invalid.")

        with self.database.connect() as db:
            changed = db.execute("""
                UPDATE agent_operations
                SET status = 'completed'
                WHERE operation_id = ?
                  AND status IN ('dispatching', 'unknown')
                  AND user_message_id IS NOT NULL
                  AND assistant_message_id IS NOT NULL
            """, (operation_id,)).rowcount

        return changed == 1

    def mark_completed_verified(
        self,
        operation_id: str,
        session_id: str,
        user_message_id: str,
        assistant_message_id: str,
    ) -> bool:
        """Salveaza raspunsul si finalizeaza atomic operatia.

        Apelantul trebuie sa fi verificat anterior istoricul OpenCode.
        """
        import re

        if not isinstance(operation_id, str) or not re.fullmatch(
            r"[a-f0-9]{32}", operation_id
        ):
            raise ValueError("Operation ID invalid.")

        for value, prefix in (
            (session_id, "ses_"),
            (user_message_id, "msg_"),
            (assistant_message_id, "msg_"),
        ):
            if not isinstance(value, str) or not re.fullmatch(
                re.escape(prefix) + r"[A-Za-z0-9]+", value
            ):
                raise ValueError("Message sau session ID invalid.")

        with self.database.connect() as db:
            changed = db.execute("""
                UPDATE agent_operations
                SET assistant_message_id = ?,
                    status = 'completed'
                WHERE operation_id = ?
                  AND session_id = ?
                  AND user_message_id = ?
                  AND status IN ('dispatching', 'unknown')
                  AND (
                      assistant_message_id IS NULL
                      OR assistant_message_id = ?
                  )
            """, (
                assistant_message_id,
                operation_id,
                session_id,
                user_message_id,
                assistant_message_id,
            )).rowcount

        return changed == 1

    def list_operations(self, limit: int = 50):
        """Listeaza operatiile din SQLite fara modificari."""
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("Limit trebuie sa fie intre 1 si 500.")

        with self.database.connect() as db:
            db.row_factory = __import__("sqlite3").Row
            rows = db.execute("""
                SELECT
                    operation_id,
                    task_id,
                    agent_role,
                    session_id,
                    status,
                    created_at,
                    user_message_id,
                    assistant_message_id
                FROM agent_operations
                ORDER BY created_at DESC, operation_id DESC
                LIMIT ?
            """, (limit,)).fetchall()

        return [dict(row) for row in rows]
