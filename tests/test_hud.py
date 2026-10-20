import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from jarvis_hybrid.bridges.ollama import OllamaClient
from jarvis_hybrid.config import Settings
from jarvis_hybrid.core.cancellation import CancellationToken, CancelledError
from jarvis_hybrid.core.controller import Controller
from jarvis_hybrid.security.gate import Action, SecurityGate
from jarvis_hybrid.services.projects import scan_project
from jarvis_hybrid.services.system_monitor import SystemMonitor
from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.ui.main_window import MainWindow
from jarvis_hybrid.ui.operations import Operations, State


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def until(app, condition, timeout=5):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    assert condition(), "Condition timed out"


@pytest.fixture
def core(tmp_path):
    db = Database(tmp_path / "memory.sqlite3")
    db.initialize()
    return Controller(Settings(tmp_path), db, SimpleNamespace(chat=lambda messages: "Salut"), SecurityGate())


@pytest.fixture
def window(app, core):
    window = MainWindow(core)
    window.show()
    until(app, lambda: window.history_loaded and window.worker is None)
    yield window
    window.close()
    app.processEvents()


@pytest.mark.parametrize("state", [State.THINKING, State.EXECUTING])
def test_state_transitions_and_signals(app, state):
    ops = Operations(SecurityGate())
    states, results = [], []
    ops.state_changed.connect(states.append)
    ops.result.connect(results.append)
    assert ops.start(state, lambda token, confirm: "ok")
    assert ops.state == state
    until(app, lambda: ops.worker is None)
    assert states == [state, State.IDLE]
    assert results == ["ok"]
    ops.close()


def test_errors_remain_visible_and_recovery(app):
    ops = Operations(SecurityGate())
    errors = []
    ops.failed.connect(errors.append)
    def fail(token, confirm):
        raise RuntimeError("offline")
    ops.start(State.THINKING, fail)
    until(app, lambda: ops.worker is None)
    assert ops.state == State.ERROR and errors == ["offline"]
    assert ops.start(State.EXECUTING, lambda *args: "ok")
    until(app, lambda: ops.worker is None)
    assert ops.state == State.IDLE
    ops.close()


def test_stop_blocks_work_reset_waits_and_discards_late_result(app):
    ops = Operations(SecurityGate())
    release = threading.Event()
    results = []
    ops.result.connect(results.append)
    ops.start(State.THINKING, lambda *args: release.wait(3) or "late")
    ops.stop()
    assert ops.state == State.STOPPED
    assert not ops.start(State.EXECUTING, lambda *args: "forbidden")
    assert not ops.reset()
    release.set()
    until(app, lambda: ops.worker is None)
    assert results == []
    assert ops.state == State.STOPPED
    assert ops.reset()
    assert ops.state == State.IDLE
    ops.close()


def test_cancelled_chat_never_persists_assistant(core):
    token = CancellationToken()
    def late(messages):
        token.cancel()
        return "must not be saved"
    core.model.chat = late
    with pytest.raises(CancelledError):
        core.chat("prompt", token)
    assert core.db.recent_history() == [{"role": "user", "content": "prompt"}]


def test_cancelled_write_rolls_back(core):
    class MidWriteToken:
        def __init__(self):
            self.calls = 0
        def check(self):
            self.calls += 1
            if self.calls == 2:
                raise CancelledError()
    with pytest.raises(CancelledError):
        core.db.add_task("never committed", MidWriteToken())
    assert "never committed" not in core.db.task_list()


def test_cancelled_scan_does_not_traverse(tmp_path):
    token = CancellationToken()
    token.cancel()
    with pytest.raises(CancelledError):
        scan_project(tmp_path, token)


def test_gate_remains_stopped_during_approval():
    gate = SecurityGate()
    def confirm(action):
        gate.stop()
        return True
    with pytest.raises(PermissionError):
        gate.authorize(Action("app.notepad", "notepad.exe"), confirm)
    with pytest.raises(PermissionError):
        gate.authorize(Action("chat.local", "qwen3:4b"))
    gate.reset()
    gate.authorize(Action("chat.local", "qwen3:4b"))


def test_real_signal_wiring_and_tasks(app, window, core):
    window.entry.setText("/task add HUD regression")
    window.button.click()
    assert window.globe.state == State.EXECUTING
    until(app, lambda: window.worker is None)
    assert "HUD regression" in window.tasks_text.toPlainText()
    window.entry.setText("Salut")
    window.entry.returnPressed.emit()
    assert window.globe.state == State.THINKING
    until(app, lambda: window.worker is None)
    assert window.globe.state == State.IDLE
    assert core.db.recent_history()[-1]["content"] == "Salut"


def test_quick_commands_and_prepare_task(app, window):
    window.quick_buttons[0].click()
    until(app, lambda: window.worker is None)
    assert "/task add" in window.chat.toPlainText()
    window.add_task_button.click()
    assert window.entry.text() == "/task add "


def test_stop_button_and_reset(app, window):
    window.stop_button.click()
    assert window.globe.state == State.STOPPED
    assert not window.button.isEnabled()
    assert all(not button.isEnabled() for button in window.quick_buttons)
    window.entry.setText("blocked")
    window.send()
    assert window.worker is None
    window.reset_button.click()
    until(app, lambda: window.worker is None)
    assert window.button.isEnabled()
    assert window.globe.state == State.IDLE


def test_nonmodal_approval_cancelled_by_stop(app, window, core, monkeypatch, tmp_path):
    from jarvis_hybrid.services import process_runner
    monkeypatch.setattr(process_runner, "resolve_executable", lambda _: tmp_path / "notepad.exe")
    launched = []
    monkeypatch.setattr(process_runner.subprocess, "Popen", lambda *a, **kw: launched.append(a))
    window.submit("/open notepad")
    until(app, lambda: window.approval_box is not None)
    assert not window.approval_box.isModal()
    window.stop_button.click()
    until(app, lambda: window.worker is None)
    assert launched == []


def test_approved_windows_action_still_uses_gate(app, window, monkeypatch, tmp_path):
    from jarvis_hybrid.services import process_runner
    monkeypatch.setattr(process_runner, "resolve_executable", lambda _: tmp_path / "notepad.exe")
    launched = []
    monkeypatch.setattr(process_runner.subprocess, "Popen", lambda *a, **kw: launched.append(a))
    window.submit("/open notepad")
    until(app, lambda: window.approval_box is not None)
    window.approval_box.done(QMessageBox.StandardButton.Yes)
    until(app, lambda: window.worker is None)
    assert len(launched) == 1


def test_slow_scan_keeps_event_loop_alive(app, window, monkeypatch):
    from jarvis_hybrid.core import controller
    from jarvis_hybrid.config import save_project
    save_project(window.controller.settings.project_config, window.controller.settings.data_dir)
    entered = threading.Event()
    def slow(path, token):
        entered.set()
        while not token.event.wait(0.01):
            pass
        token.check()
    monkeypatch.setattr(controller, "scan_project", slow)
    ticks = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start(10)
    window.submit("/scan")
    until(app, lambda: entered.is_set() and len(ticks) >= 5)
    window.stop_button.click()
    until(app, lambda: window.worker is None)
    timer.stop()
    assert len(ticks) >= 5
    assert window.globe.state == State.STOPPED


@pytest.mark.parametrize("size", [(1920, 1080), (1280, 800), (1000, 760), (800, 600)])
def test_layout_has_no_horizontal_overflow(app, window, size):
    window.resize(*size)
    app.processEvents()
    assert window.scroll.horizontalScrollBar().maximum() == 0
    assert window.entry.width() >= 150
    assert window.globe.width() >= 200
    assert window.stop_button.isVisible()
    assert window.rect().contains(window.entry.mapTo(window, window.entry.rect().bottomRight()))
    assert window.rect().contains(window.stop_button.mapTo(window, window.stop_button.rect().bottomRight()))
    for button in window.quick_buttons:
        assert button.height() >= 34


def test_monitor_values_are_from_psutil(monkeypatch):
    from jarvis_hybrid.services import system_monitor
    monkeypatch.setattr(system_monitor.psutil, "cpu_percent", lambda interval: 23.5)
    monkeypatch.setattr(system_monitor.psutil, "virtual_memory",
                        lambda: SimpleNamespace(percent=61.2, used=12 * 1024**3, total=24 * 1024**3))
    monitor = SystemMonitor()
    assert monitor.sample()["cpu"] is None
    sample = monitor.sample()
    assert sample == {"cpu": 23.5, "ram": 61.2, "used_gb": 12, "total_gb": 24}


def test_monitor_error_not_fake_data(window, monkeypatch):
    def fail():
        raise OSError("no sample")
    monkeypatch.setattr(window.monitor, "sample", fail)
    window.update_monitor()
    assert "indisponibil" in window.cpu_label.text()
    assert "no sample" in window.monitor_detail.text()


def test_close_while_chat_pending_is_safe(app, window, core):
    release = threading.Event()
    started = threading.Event()
    def model(messages):
        started.set()
        release.wait(3)
        return "late"
    core.model.chat = model
    window.submit("pending")
    until(app, started.is_set)
    thread = window.worker
    window.close()
    release.set()
    thread.join(3)
    assert not thread.is_alive()
    assert core.db.recent_history()[-1]["role"] == "user"
