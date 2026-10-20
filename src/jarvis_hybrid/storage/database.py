"""Legacy-compatible schema, initialized explicitly."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime


class Database:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def initialize(self):
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, ts TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, description TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, ts TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS history_meta (
                history_id INTEGER PRIMARY KEY, account TEXT NOT NULL,
                conversation TEXT NOT NULL, model TEXT NOT NULL,
                mode TEXT NOT NULL, thinking TEXT NOT NULL DEFAULT '')""")
            db.execute("CREATE INDEX IF NOT EXISTS history_meta_scope ON history_meta(account,conversation)")

    def add_history(self, role, content, token=None, request=None, thinking=""):
        with self.connect() as db:
            if token:
                token.check()
            cursor = db.execute("INSERT INTO history(role,content,ts) VALUES(?,?,?)",
                                (role, content, datetime.now().isoformat()))
            if request:
                db.execute("INSERT INTO history_meta VALUES(?,?,?,?,?,?)",
                           (cursor.lastrowid, request.account, request.conversation,
                            request.model, request.mode.value, thinking))
            if token:
                token.check()

    def recent_history(self, limit=16, account="local", conversation="default", metadata=False):
        with self.connect() as db:
            rows = db.execute("""SELECT h.role,h.content,coalesce(m.model,''),coalesce(m.mode,''),
                coalesce(m.thinking,'') FROM history h LEFT JOIN history_meta m ON h.id=m.history_id
                WHERE coalesce(m.account,'local')=? AND coalesce(m.conversation,'default')=?
                ORDER BY h.id DESC LIMIT ?""", (account, conversation, limit)).fetchall()
        return [dict(role=role, content=content, **(
            {"model": model, "mode": mode, "thinking": thinking} if metadata else {}))
            for role, content, model, mode, thinking in reversed(rows)]

    def add_task(self, description, token=None):
        if not description.strip() or len(description) > 300:
            raise ValueError("Descrierea trebuie să aibă între 1 și 300 de caractere.")
        with self.connect() as db:
            if token:
                token.check()
            db.execute("INSERT INTO tasks(description,ts) VALUES(?,?)",
                       (description, datetime.now().isoformat()))
            if token:
                token.check()

    def finish_task(self, task_id, token=None):
        with self.connect() as db:
            if token:
                token.check()
            changed = bool(db.execute("UPDATE tasks SET done=1 WHERE id=?", (task_id,)).rowcount)
            if token:
                token.check()
            return changed

    def task_list(self):
        with self.connect() as db:
            rows = db.execute("SELECT id,description,done FROM tasks ORDER BY done,id").fetchall()
        return "\n".join(f"#{num} [{'x' if done else ' '}] {desc}" for num, desc, done in rows) or "Nu există taskuri."
