import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt, qInstallMessageHandler
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from jarvis_hybrid.bridges.ollama import StreamResult
from jarvis_hybrid.config import Settings
from jarvis_hybrid.core.controller import Controller
from jarvis_hybrid.security.gate import SecurityGate
from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.ui.main_window import MainWindow
from jarvis_hybrid.ui.navigation import SECTIONS
from jarvis_hybrid.ui.operations import State


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def until(app, predicate):
    deadline = time.monotonic() + 5
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    assert predicate()


@pytest.fixture
def window(app, tmp_path):
    database = Database(tmp_path / "memory.sqlite3")
    database.initialize()
    model = SimpleNamespace(chat=lambda messages: "Răspuns de test")
    controller = Controller(Settings(tmp_path), database, model, SecurityGate())
    window = MainWindow(controller)
    window.show()
    until(app, lambda: window.history_loaded and window.worker is None)
    yield window
    window.close()
    app.processEvents()


def test_nine_exclusive_buttons_and_actual_pages(window, app):
    assert window.nav_group.exclusive()
    assert window.nav_group.checkedButton().text() == "Dashboard"
    assert len(window.nav_group.buttons()) == 9
    for index, button in enumerate(window.nav_buttons):
        button.click()
        app.processEvents()
        assert sum(b.isChecked() for b in window.nav_buttons) == 1
        assert button.isChecked()
        assert window.section_stack.currentIndex() == index
        assert window.selected_section == SECTIONS[index]
        button.click()  # A selected button cannot leave all pages unchecked.
        assert button.isChecked()
        assert not button.icon().isNull()


def test_calendar_replaces_dashboard_color_and_hover_does_not_select(window, app):
    dashboard, calendar = window.nav_buttons[0], window.nav_buttons[4]
    window.navigation_scroll.ensureWidgetVisible(calendar)
    app.processEvents()
    QTest.mouseClick(calendar, Qt.MouseButton.LeftButton)
    app.processEvents()
    assert calendar.isChecked() and not dashboard.isChecked()
    selected_color = calendar.grab().toImage().pixelColor(7, 10).name()
    QTest.mouseMove(dashboard, QPoint(10, 10))
    dashboard.setFocus()
    app.processEvents()
    assert calendar.isChecked() and not dashboard.isChecked()
    QTest.mouseMove(window.entry, QPoint(2, 2))
    window.entry.setFocus()
    app.processEvents()
    unselected_color = dashboard.grab().toImage().pixelColor(7, 10).name()
    assert selected_color == "#292516"
    assert unselected_color == "#0b1828"


def test_one_navigation_signal_per_click(window):
    observed = []
    window.nav_group.idClicked.connect(observed.append)
    for button in window.nav_buttons:
        button.click()
    assert observed == list(range(9))


def test_chat_and_draft_are_single_instances_across_pages(window):
    chat, operations, controller = window.chat, window.operations, window.controller
    window.say("Tu", "mesaj păstrat <literal>")
    window.entry.setText("draft nesalvat")
    for name in SECTIONS:
        window.select_nav(name)
        assert window.chat is chat
        assert window.operations is operations
        assert window.controller is controller
        assert "mesaj păstrat <literal>" in window.chat.toPlainText()
        assert window.entry.text() == "draft nesalvat"


@pytest.mark.parametrize("name", ["Agents", "Tasks", "Academic Hub", "Memory"])
def test_detail_pages_reuse_same_panel(window, name, app):
    widget = window.detail_panels[name]
    window.select_nav(name)
    app.processEvents()
    assert window.page_layouts[name].indexOf(widget) == 1
    assert widget.isVisible()
    window.select_nav("Dashboard")
    app.processEvents()
    assert window.grid.indexOf(widget) >= 0 or window.bottom_layout.indexOf(widget) >= 0


@pytest.mark.parametrize("size", [(1600, 900), (1366, 768), (760, 600)])
def test_requested_resolutions_and_all_pages(window, app, size):
    window.setMinimumSize(*size)
    window.resize(*size)
    app.processEvents()
    for name in SECTIONS:
        window.select_nav(name)
        app.processEvents()
        assert window.rect().contains(window.entry.mapTo(window, window.entry.rect().bottomRight()))
        assert window.rect().contains(window.stop_button.mapTo(window, window.stop_button.rect().bottomRight()))
        assert window.rect().contains(window.reset_button.mapTo(window, window.reset_button.rect().bottomRight()))
        assert window.section_scrolls[name].horizontalScrollBar().maximum() == 0
        assert window.entry.width() >= 100
        assert window.stop_button.height() >= 32
    window.setMinimumSize(760, 600)


def test_memory_reports_snapshot_not_invented_total(window, app):
    assert window.history_count_label.text() == "0 mesaje în ultima citire"
    window.submit("Salut")
    until(app, lambda: window.worker is None)
    assert window.history_count_label.text() == "2 mesaje în ultima citire"


def test_navigation_while_streaming_preserves_identity(window, app):
    release = threading.Event()
    def stream(messages, model, mode, token, emit):
        emit({"status": "Responding", "channel": "content", "text": "Primul "})
        release.wait(3)
        token.check()
        emit({"status": "Responding", "channel": "content", "text": "fragment."})
        return StreamResult("Primul fragment.", "", 0.1)
    window.controller.model.stream = stream
    window.submit("Test streaming")
    until(app, lambda: "Primul " in window.chat.toPlainText())
    request = window.active_request
    for name in SECTIONS:
        window.select_nav(name)
        app.processEvents()
        assert window.active_request == request
        assert window.worker is not None
    release.set()
    until(app, lambda: window.worker is None)
    assert "Primul fragment." in window.chat.toPlainText()
    assert window.controller.db.recent_history()[-1]["content"] == "Primul fragment."


def test_stop_reset_work_on_other_page(window, app):
    window.select_nav("Calendar")
    window.stop_button.click()
    assert window.globe.state == State.STOPPED
    assert not window.globe.timer.isActive()
    assert not window.button.isEnabled()
    window.reset_button.click()
    until(app, lambda: window.worker is None)
    assert window.globe.state == State.IDLE
    assert window.button.isEnabled()
    assert window.selected_section == "Calendar"


def test_clock_is_real_and_timers_stop(window):
    window.update_clock()
    assert len(window.clock_label.text()) == 8
    assert window.clock_timer.isActive()
    window.select_nav("Agents")
    assert not window.globe.timer.isActive()
    window.select_nav("Dashboard")
    assert window.globe.timer.isActive()
    window.close()
    assert not window.clock_timer.isActive()
    assert not window.monitor_timer.isActive()
    assert not window.globe.timer.isActive()
    assert not window.operations.timer.isActive()


def test_no_qss_layout_or_painter_warnings(app):
    messages = []
    previous = qInstallMessageHandler(lambda kind, context, message: messages.append(message))
    try:
        window = MainWindow(object())
        window.show()
        for name in SECTIONS:
            window.select_nav(name)
            app.processEvents()
            window.grab()
        window.close()
        app.processEvents()
    finally:
        qInstallMessageHandler(previous)
    assert messages == []
