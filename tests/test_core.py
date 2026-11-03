import sqlite3
import pytest
from jarvis_hybrid.config import Settings
from jarvis_hybrid.core.controller import Controller
from jarvis_hybrid.security.gate import Action, SecurityGate
from jarvis_hybrid.services import process_runner
from jarvis_hybrid.services.projects import scan_project
from jarvis_hybrid.storage.database import Database


@pytest.mark.parametrize("kind", ["shell", "codex", "file.write", "app.unknown", ""])
def test_unknown_denied(kind):
    with pytest.raises(PermissionError):
        SecurityGate().authorize(Action(kind, "anything"), lambda _: True)


@pytest.mark.parametrize("approval", [None, False, 1, "yes"])
def test_confirmation_explicit(approval):
    with pytest.raises(PermissionError):
        SecurityGate().authorize(Action("app.notepad", "notepad.exe"), lambda _: approval)


def test_denied_launch_does_not_spawn(monkeypatch, tmp_path):
    monkeypatch.setattr(process_runner, "resolve_executable", lambda _: tmp_path / "notepad.exe")
    def forbidden(*args, **kwargs):
        pytest.fail("Process must not start")
    monkeypatch.setattr(process_runner.subprocess, "Popen", forbidden)
    with pytest.raises(PermissionError):
        process_runner.open_app("notepad", None, SecurityGate(), lambda _: False)


def test_exact_confirmed_arguments(monkeypatch, tmp_path):
    executable = tmp_path / "Code.exe"
    monkeypatch.setattr(process_runner, "resolve_executable", lambda _: executable)
    calls, approvals = [], []
    monkeypatch.setattr(process_runner.subprocess, "Popen", lambda *a, **kw: calls.append((a, kw)))
    process_runner.open_app("vscode", tmp_path, SecurityGate(), lambda a: approvals.append(a) or True)
    assert calls[0][0][0] == [str(executable), str(tmp_path)]
    assert calls[0][1]["shell"] is False
    assert approvals[0].kind == "app.vscode"


def test_legacy_database_preserved(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, description TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, ts TEXT NOT NULL)")
        conn.execute("INSERT INTO tasks VALUES (7, 'existing', 0, '2026-10-01')")
    db = Database(path)
    db.initialize()
    db.initialize()
    assert "#7 [ ] existing" in db.task_list()
    db.add_task("test ' SQL")
    assert db.finish_task(7)
    assert not db.finish_task(999)
    db.add_history("user", "salut")
    assert db.recent_history() == [{"role": "user", "content": "salut"}]


def test_commands_and_chat(tmp_path):
    settings = Settings(tmp_path)
    db = Database(settings.database)
    db.initialize()
    class Model:
        def chat(self, messages):
            assert messages[-1]["content"] == "Salut"
            return "Bună"
    core = Controller(settings, db, Model(), SecurityGate())
    def command(text):
        return core.command(text, lambda: str(tmp_path), lambda _: True)
    assert "/brief" in command("/help")
    assert "configurat" in command("/project")
    assert "adăugat" in command("/task add verificare")
    assert "verificare" in command("/tasks")
    assert "finalizat" in command("/task done 1")
    assert "Folosește" in command("/task done invalid")
    assert "TASKURI" in command("/brief")
    assert "Fișiere numărate" in command("/scan")
    assert "necunoscută" in command("/unknown")
    assert core.chat("Salut") == "Bună"
    assert db.recent_history()[-1]["role"] == "assistant"


def test_scan_exclusions(tmp_path):
    (tmp_path / "a.py").write_text("pass")
    (tmp_path / ".env").write_text("secret")
    (tmp_path / "secret.pem").write_text("secret")
    (tmp_path / "NODE_MODULES").mkdir()
    (tmp_path / "NODE_MODULES" / "b.js").write_text("ignored")
    assert "Fișiere numărate: 1" in scan_project(tmp_path)


def test_resolve_executable_rejects_unknown_and_links(tmp_path, monkeypatch):
    with pytest.raises(PermissionError, match="neaprobată"):
        process_runner.resolve_executable("powershell")

    fake_sys = tmp_path / "System32"
    fake_sys.mkdir()
    notepad = fake_sys / "notepad.exe"
    notepad.write_text("binary", encoding="utf-8")

    monkeypatch.setenv("SystemRoot", str(tmp_path))
    assert process_runner.resolve_executable("notepad") == notepad.resolve()

    monkeypatch.setattr(
        process_runner,
        "reject_link_chain",
        lambda path, message="": (_ for _ in ()).throw(PermissionError("Link refuzat")),
    )
    with pytest.raises(FileNotFoundError, match="Executabil indisponibil: notepad"):
        process_runner.resolve_executable("notepad")


def test_scan_project_limits_and_oserror_resilience(tmp_path, monkeypatch):
    for idx in range(5):
        (tmp_path / f"f{idx}.py").write_text("x = 1\n", encoding="utf-8")

    report = scan_project(tmp_path, max_files=2)
    assert "Fișiere numărate: 2 (limită atinsă)" in report

    # Simulam un link / reparse point care trebuie omis fara sa opreasca scanarea
    monkeypatch.setattr(
        "jarvis_hybrid.services.projects.is_link_like",
        lambda p: p.name == "f0.py",
    )
    report_skipped = scan_project(tmp_path)
    assert "Fișiere numărate: 4" in report_skipped
    assert "Intrări omise (link, reparse point sau inaccesibile): 1" in report_skipped
