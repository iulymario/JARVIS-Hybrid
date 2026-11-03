"""Registru SQLite pentru aprobari de testare cu utilizare unica."""

import hmac
import math
import re
import sqlite3
import time


class TestApprovalStore:
    __test__ = False

    def __init__(self, database):
        self.database = database

    def initialize(self):
        with self.database.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS test_approvals (
                    request_id TEXT PRIMARY KEY,
                    workspace TEXT NOT NULL,
                    test_file TEXT NOT NULL,
                    command TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK(status IN (
                            'pending', 'approved', 'consumed'
                        ))
                )
            """)
            columns = {row[1] for row in db.execute('PRAGMA table_info(test_approvals)')}
            if 'expires_at' not in columns:
                # Old approvals have no trustworthy lifetime; expire, never renew them.
                db.execute('ALTER TABLE test_approvals ADD COLUMN expires_at REAL NOT NULL DEFAULT 0')
            if 'ticket_id' not in columns:
                db.execute('ALTER TABLE test_approvals ADD COLUMN ticket_id TEXT')
            if 'operation_id' not in columns:
                db.execute('ALTER TABLE test_approvals ADD COLUMN operation_id TEXT')
            if 'consumed_at' not in columns:
                db.execute('ALTER TABLE test_approvals ADD COLUMN consumed_at REAL')

    def register(self, request):
        """Inregistreaza doar o cerere noua, neaprobata."""
        if not isinstance(request, dict):
            raise ValueError("Cerere invalida.")

        request_id = request.get("request_id")
        digest = request.get("sha256")

        if not isinstance(request_id, str) or not re.fullmatch(
            r"[0-9a-f]{32}", request_id
        ):
            raise ValueError("Request ID invalid.")

        if not isinstance(digest, str) or not re.fullmatch(
            r"[0-9a-f]{64}", digest
        ):
            raise ValueError("SHA-256 invalid.")

        if request.get("approved") is not False:
            raise ValueError("Cererea trebuie sa fie neaprobata.")

        fields = ("workspace", "test_file", "command")
        if any(
            not isinstance(request.get(field), str)
            or not request[field]
            for field in fields
        ):
            raise ValueError("Date incomplete.")

        try:
            with self.database.connect() as db:
                db.execute("""
                    INSERT INTO test_approvals
                    (request_id, workspace, test_file,
                     command, sha256, status, expires_at)
                    VALUES (?, ?, ?, ?, ?, 'pending', ?)
                """, (
                    request_id,
                    request["workspace"],
                    request["test_file"],
                    request["command"],
                    digest,
                    time.time() + 900,
                ))
        except sqlite3.IntegrityError:
            return False

        return True

    def get(self, request_id):
        with self.database.connect() as db:
            db.row_factory = sqlite3.Row
            row = db.execute("""
                SELECT * FROM test_approvals
                WHERE request_id = ?
            """, (request_id,)).fetchone()
        return dict(row) if row else None

    def get_latest_valid_approval(self):
        """Returneaza cea mai recenta aprobare neconsumata si neexpirata, sau None."""
        try:
            with self.database.connect() as db:
                db.row_factory = sqlite3.Row
                row = db.execute("""
                    SELECT * FROM test_approvals
                    WHERE status = 'approved'
                      AND ticket_id IS NULL
                      AND expires_at > ?
                    ORDER BY expires_at DESC
                    LIMIT 1
                """, (time.time(),)).fetchone()
            return dict(row) if row else None
        except sqlite3.OperationalError:
            return None

    def approve(self, request_id):
        """Legacy storage primitive, NOT evidence of an authenticated UI approval."""
        with self.database.connect() as db:
            changed = db.execute("""
                UPDATE test_approvals
                SET status = 'approved'
                WHERE request_id = ?
                  AND status = 'pending' AND expires_at > ?
            """, (request_id, time.time())).rowcount
        return changed == 1

    def approve_exact(self, request, check):
        """UI service only: compare every displayed field in the same transaction.

        check() revalidates file integrity/cancellation before and after the write.
        Any exception rolls back; no execution is performed by this store.
        """
        fields = ('request_id', 'workspace', 'test_file', 'command', 'sha256')
        with self.database.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            check()
            changed = db.execute('''UPDATE test_approvals SET status='approved'
                WHERE request_id=? AND workspace=? AND test_file=? AND command=?
                AND sha256=? AND status='pending' AND expires_at > ?
                AND (? IS NULL OR expires_at=?) ''',
                (*[request[field] for field in fields], time.time(),
                 request.get('expires_at'), request.get('expires_at'))).rowcount
            if changed != 1:
                raise ValueError('Cererea s-a modificat sau nu mai este pending.')
            check()
        return True

    def consume(self, request_id):
        """Tranzitie atomica approved -> consumed."""
        with self.database.connect() as db:
            changed = db.execute("""
                UPDATE test_approvals
                SET status = 'consumed'
                WHERE request_id = ?
                  AND status = 'approved' AND expires_at > ?
            """, (request_id, time.time())).rowcount
        return changed == 1

    def consume_exact(self, request, *, ticket_id: str, operation_id: str, check):
        """Consuma atomic o singura data o aprobare valida si neexpirata."""
        if not isinstance(request, dict):
            raise ValueError("Aprobare invalida.")
        if not isinstance(ticket_id, str) or not re.fullmatch(r"[0-9a-f]{32}", ticket_id):
            raise ValueError("Ticket ID invalid.")
        if not isinstance(operation_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", operation_id):
            raise ValueError("Operation ID invalid.")
        fields = ("request_id", "workspace", "test_file", "command", "sha256")
        if any(not isinstance(request.get(f), str) or not request[f] for f in fields):
            raise ValueError("Date de aprobare incomplete.")

        with self.database.connect() as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            check()
            row = db.execute(
                "SELECT * FROM test_approvals WHERE request_id = ?",
                (request["request_id"],),
            ).fetchone()
            if row is None:
                raise PermissionError("Aprobarea nu există în SQLite.")
            saved = dict(row)
            if saved.get("status") == "consumed" or saved.get("ticket_id") is not None:
                raise PermissionError("Aprobarea a fost deja consumată.")
            if saved.get("status") != "approved":
                raise PermissionError("Cererea nu este aprobată.")
            now = time.time()
            expiry = saved.get("expires_at")
            if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry <= now:
                raise ValueError("Aprobarea a expirat.")
            for field in fields:
                if not hmac.compare_digest(str(request[field]), str(saved[field])):
                    raise ValueError(f"Datele aprobării nu corespund: {field}")
            changed = db.execute(
                """UPDATE test_approvals
                   SET status = 'consumed',
                       ticket_id = ?,
                       operation_id = ?,
                       consumed_at = ?
                 WHERE request_id = ?
                   AND workspace = ?
                   AND test_file = ?
                   AND command = ?
                   AND sha256 = ?
                   AND status = 'approved'
                   AND ticket_id IS NULL
                   AND expires_at > ?""",
                (
                    ticket_id,
                    operation_id,
                    now,
                    *[request[field] for field in fields],
                    now,
                ),
            ).rowcount
            if changed != 1:
                raise PermissionError("Aprobarea nu mai este disponibilă pentru consum.")
            check()
            updated = db.execute(
                "SELECT * FROM test_approvals WHERE request_id = ?",
                (request["request_id"],),
            ).fetchone()
        return dict(updated)
