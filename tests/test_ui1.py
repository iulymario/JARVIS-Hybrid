"""UI-1 real Qt layout, wheel propagation and page routing checks."""
from pathlib import Path
import os
import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from test_hud import app, core, window, until


def wheel(widget, delta=-120):
    center = widget.rect().center()
    event = QWheelEvent(QPointF(center), QPointF(widget.mapToGlobal(center)),
                        QPoint(0, 0), QPoint(0, delta), Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(widget, event)
    return event


@pytest.mark.parametrize('size', [(1920, 1080), (1600, 900), (1366, 768), (1280, 800)])
def test_ai_core_wheel_and_layout(app, window, size):
    window.resize(*size)
    QTest.qWait(120)  # Let resize/layout requests settle before injecting wheel input.
    window.globe.timer.stop()
    before = (window.globe.mapToGlobal(QPoint()), window.globe.size(), window.globe.phase)
    bar = window.scroll.verticalScrollBar()
    position = bar.value()
    for widget in (window.globe, window.core_panel):
        for delta in (-120, 120, -480):
            assert wheel(widget, delta).isAccepted()
            app.processEvents()
    assert (window.globe.mapToGlobal(QPoint()), window.globe.size(), window.globe.phase) == before
    assert bar.value() == position
    assert window.scroll.horizontalScrollBar().maximum() == 0
    assert window.globe.rect().width() >= 200
    assert window.globe.isVisible() and window.button.isVisible()
    panels = [window.core_panel, window.tasks_panel, window.agent_panel,
              window.project_panel, window.quick_panel]
    for i, panel in enumerate(panels):
        for other in panels[i+1:]:
            assert not panel.geometry().intersects(other.geometry())
    if os.environ.get('JARVIS_UI1_CAPTURE') == '1':
        for name in ('canvas', 'core_panel', 'globe', 'agent_panel', 'quick_panel', 'bottom_strip'):
            widget = getattr(window, name)
            print(name, widget.size().toTuple(), widget.minimumSizeHint().toTuple())
        destination = Path('artifacts') / f'ui1-{size[0]}x{size[1]}.png'
        assert window.grab().save(str(destination))


def test_other_scroll_and_navigation_remain_functional(app, window):
    window.chat.setPlainText('\n'.join(f'Local test line {i}' for i in range(200)))
    bar = window.chat.verticalScrollBar()
    bar.setValue(0)
    wheel(window.chat.viewport(), -480)
    assert bar.value() > 0
    for button in window.nav_buttons:
        button.click()
        app.processEvents()
        assert window.selected_section == button.text()
    window.header_settings.click()
    assert window.selected_section == 'Settings'
    window.search.setText('Tasks')
    window.search.returnPressed.emit()
    assert window.selected_section == 'Tasks'
