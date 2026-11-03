"""Generate real Windows captures of Dashboard, Agents, Tasks, and Chat for UI-2."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import time

from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

# Ensure workspace is on sys.path
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
sys.path.insert(0, str(root / "tests"))

from jarvis_hybrid.config import Settings
from jarvis_hybrid.core.controller import Controller
from jarvis_hybrid.security.gate import SecurityGate
from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.storage.agent_operation_store import AgentOperationStore
from jarvis_hybrid.storage.test_execution_store import TestExecutionStore
from jarvis_hybrid.core.test_execution_report import IsolatedExecutionReport, TestExecutionStatus
from jarvis_hybrid.ui.main_window import MainWindow
from jarvis_hybrid.ui.operations import State


def main():
    os.environ["QT_QPA_PLATFORM"] = "windows"
    app = QApplication.instance() or QApplication(sys.argv)

    tmp_dir = Path(tempfile.mkdtemp(prefix="jarvis_ui2_capture_"))
    db = Database(tmp_dir / "memory.sqlite3")
    db.initialize()

    # Pre-populate sample real records so UI demonstrates functional capabilities
    db.add_task("Configurare profil local și sincronizare securitate")
    db.add_task("Verificare sandbox AppContainer și Job Object")
    db.finish_task(1)

    op_store = AgentOperationStore(db)
    op_store.initialize()
    op_store.reserve("task-1", "coder", "session-coder-01")

    test_store = TestExecutionStore(db)
    test_store.initialize()
    from uuid import uuid4
    from jarvis_hybrid.core.test_execution_report import IsolationVerificationReport
    now_iso = "2026-10-30T01:00:00Z"
    report = IsolatedExecutionReport(
        execution_id=uuid4().hex,
        request_id=uuid4().hex,
        task_id="task-1",
        ticket_id="ticket-abc-123",
        workspace="c:\\workspace\\test",
        test_file="test_calculator.py",
        command=".venv\\Scripts\\python.exe test_calculator.py",
        sha256="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        started_at=now_iso,
        finished_at=now_iso,
        final_status=TestExecutionStatus.COMPLETED,
        tests_passed=True,
        execution_performed=True,
        timed_out=False,
        exit_code=0,
        isolation_result=IsolationVerificationReport(verified=True),
    )
    test_store.save_report(report)

    settings = Settings(tmp_dir)
    gate = SecurityGate()
    from types import SimpleNamespace
    dummy_model = SimpleNamespace(
        chat=lambda msgs: "Răspuns local generat de JARVIS.",
        available=lambda: True,
    )
    ctrl = Controller(settings, db, dummy_model, gate)

    window = MainWindow(ctrl)
    window.show()
    QTest.qWait(600)
    app.processEvents()

    artifacts_dir = root / "artifacts"
    artifacts_dir.mkdir(exist_ok=True)

    # 1. Dashboard 1920x1080
    window.resize(1920, 1080)
    window.select_nav("Dashboard")
    window.on_state(State.IDLE)
    QTest.qWait(400)
    app.processEvents()
    window.grab().save(str(artifacts_dir / "ui2-dashboard-1920x1080.png"))
    print("Saved ui2-dashboard-1920x1080.png")

    # 2. Dashboard 1366x768
    window.resize(1366, 768)
    QTest.qWait(400)
    app.processEvents()
    window.grab().save(str(artifacts_dir / "ui2-dashboard-1366x768.png"))
    print("Saved ui2-dashboard-1366x768.png")

    # 3. Agents Workspace 1920x1080
    window.resize(1920, 1080)
    window.select_nav("Agents")
    QTest.qWait(400)
    app.processEvents()
    window.grab().save(str(artifacts_dir / "ui2-agents-1920x1080.png"))
    print("Saved ui2-agents-1920x1080.png")

    # 4. Tasks Workspace 1920x1080
    window.select_nav("Tasks")
    QTest.qWait(400)
    app.processEvents()
    window.grab().save(str(artifacts_dir / "ui2-tasks-1920x1080.png"))
    print("Saved ui2-tasks-1920x1080.png")

    # 5. Chat Workspace 1920x1080
    window.select_nav("Chat")
    window.say("Tu", "Salut JARVIS! Care este starea sistemului?")
    window.say("JARVIS", "Sistemul este complet operațional. Toate verificările SecurityGate sunt active.")
    QTest.qWait(400)
    app.processEvents()
    window.grab().save(str(artifacts_dir / "ui2-chat-1920x1080.png"))
    print("Saved ui2-chat-1920x1080.png")

    window.close()
    app.processEvents()
    print("All captures completed successfully.")


if __name__ == "__main__":
    main()
