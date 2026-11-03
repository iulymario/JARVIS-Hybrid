"""UI-2 comprehensive tests: AI Core premium, real data, Workspaces, and Responsive."""
from __future__ import annotations

import os
from pathlib import Path
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

from test_hud import app, core, window, until
from jarvis_hybrid.ui.operations import State


def test_ai_core_premium_states_and_transitions(app, window):
    globe = window.globe
    for state in (State.IDLE, State.THINKING, State.RESPONDING, State.EXECUTING, State.STOPPED):
        window.on_state(state)
        app.processEvents()
        assert globe.state == state
        assert globe.accessibleName() == f"AI Core — {state.value}"
        assert window.status.text() == state.value
        assert window.state_labels[state.value].property("active") is True
        if state == State.STOPPED:
            assert not globe.timer.isActive()
        else:
            assert globe.timer.isActive()


def test_ai_core_reduce_motion(app, window):
    globe = window.globe
    assert window.reduce_motion is False
    window.reduce_motion = True
    app.processEvents()
    assert window.reduce_motion is True
    assert globe.reduce_motion is True
    assert not globe.timer.isActive()
    old_phase = globe.phase
    globe.tick()
    assert globe.phase == old_phase
    window.reduce_motion = False
    app.processEvents()
    assert window.reduce_motion is False
    assert globe.timer.isActive()


def test_dashboard_has_no_fake_demo_data(app, window):
    from PySide6.QtWidgets import QLabel
    # Verify no fake files or tests when no project is loaded
    assert window.proj_files_lbl.text() == "📄 Fișiere: —"
    assert window.proj_tests_lbl.text() == "🧪 Teste: —"
    assert window.proj_commit_lbl.text() == "🕒 Ultimul commit: —"
    assert window.proj_branch_lbl.text() == "🌿 Branch: —"

    # Verify no hardcoded 65% fake task on empty state
    assert window.dashboard_empty_tasks.isVisible()
    lbl = window.dashboard_empty_tasks.findChild(QLabel)
    assert lbl is not None and "Nu există sarcini active" in lbl.text()

    # Verify no fake 482 conversations or 3,380 items
    assert "482" not in window.mem_conversations_lbl.text()
    assert "3,380" not in (window.memory_badge_label.text() if window.memory_badge_label else "")

    # Verify GaugeWidget uses N/A for GPU and real or None for Disk
    assert window.gauge_widget.gpu is None


def test_dashboard_real_data_population_on_snapshot(app, window, core):
    window.entry.setText("/task add UI2 Integration Task")
    window.button.click()
    until(app, lambda: window.worker is None)
    app.processEvents()

    assert "UI2 Integration Task" in window.tasks_text.toPlainText()
    assert not window.dashboard_empty_tasks.isVisible()
    assert window.dashboard_tasks_box.count() >= 1

    # Memory panel should reflect the real task in SQLite
    window.update_memory_stats()
    assert "📋 Sarcini: 1" in window.mem_tasks_lbl.text()


def test_agents_workspace_functionality(app, window):
    window.select_nav("Agents")
    app.processEvents()
    assert window.selected_section == "Agents"
    assert window.agents_workspace_panel.isVisible()
    assert window.agents_history_tabs.isVisible()

    history_text = window.agents_history_tabs.toPlainText()
    assert "AgentOperationStore" in history_text
    assert "TestExecutionStore" in history_text
    assert window.agents_active_approval_label.isVisible()

    window.select_nav("Dashboard")
    app.processEvents()
    assert window.selected_section == "Dashboard"


def test_tasks_workspace_functionality(app, window):
    window._raw_tasks = "#1 [ ] UI2 active task\n#2 [x] UI2 done task"
    window.refresh_tasks_workspace(window._raw_tasks)
    window.select_nav("Tasks")
    app.processEvents()
    assert window.selected_section == "Tasks"
    assert window.tasks_workspace_panel.isVisible()
    assert window.tasks_view.isVisible()
    assert window.task_inspector.isVisible()

    # Search filter testing
    window.tasks_search.setText("UI2")
    app.processEvents()
    assert "UI2" in window.tasks_view.toPlainText()

    window.tasks_search.setText("NonExistentTaskXYZ")
    app.processEvents()
    assert "Nicio sarcină găsită" in window.tasks_view.toPlainText()

    window.tasks_search.clear()
    app.processEvents()

    # Filter buttons
    window.tasks_filter_active.click()
    app.processEvents()
    assert "#1 [ ]" in window.tasks_view.toPlainText()
    assert "#2 [x]" not in window.tasks_view.toPlainText()

    window.tasks_filter_done.click()
    app.processEvents()
    assert "#2 [x]" in window.tasks_view.toPlainText()
    assert "#1 [ ]" not in window.tasks_view.toPlainText()

    window.tasks_filter_all.click()
    app.processEvents()
    assert "#1 [ ]" in window.tasks_view.toPlainText()
    assert "#2 [x]" in window.tasks_view.toPlainText()

    window.select_nav("Dashboard")
    app.processEvents()


def test_chat_page_and_mode_selector(app, window):
    window.select_nav("Chat")
    app.processEvents()
    assert window.selected_section == "Chat"
    assert window.chat.isVisible()
    assert window.entry.hasFocus()

    # Mode selector
    window.mode_selector.setCurrentText("DEEP")
    app.processEvents()
    until(app, lambda: window.worker is None)
    assert window.mode_selector.currentText() == "DEEP"

    window.mode_selector.setCurrentText("FAST")
    app.processEvents()
    until(app, lambda: window.worker is None)
    assert window.mode_selector.currentText() == "FAST"

    window.select_nav("Dashboard")
    app.processEvents()


@pytest.mark.parametrize("size", [(1920, 1080), (1600, 900), (1366, 768), (1280, 800)])
def test_responsive_resolutions_ui2(app, window, size):
    window.resize(*size)
    QTest.qWait(120)
    app.processEvents()

    # Dashboard scroll must remain at 0 with no horizontal bar
    assert window.scroll.horizontalScrollBar().maximum() == 0
    assert window.globe.rect().width() >= 100

    # Ensure no panels collide on Dashboard
    panels = [
        window.core_panel,
        window.tasks_panel,
        window.agent_panel,
        window.project_panel,
        window.quick_panel,
    ]
    for i, p1 in enumerate(panels):
        for p2 in panels[i + 1 :]:
            assert not p1.geometry().intersects(p2.geometry())
