"""Native widgets + SQLite + real HTTP transport to a FAKE OpenCode server."""
import pytest
from test_hud import app, core, window, until
from test_opencode_safe import server
from test_test_approval_ui import yes


@pytest.mark.parametrize('confirmed', [True, False])
def test_stop_across_controller_http_and_hud(app, core, window, server, confirmed):
    bridge, calls, state = server
    bridge.gate = core.gate
    bridge.task_timeout = 10
    core.opencode = bridge
    state.update(complete=False, abort_result=confirmed)
    window.submit('/opencode probe')
    until(app, lambda: window.approval_box is not None)
    yes(window.approval_box)
    until(app, lambda: bridge.state['status'] == 'RUNNING')
    window.stop_button.click()
    count = len(calls)
    window.submit('/opencode probe')
    until(app, lambda: window.worker is None)
    assert 'CANCELLED' in window.opencode_status.text()
    assert ('ABORT UNCONFIRMED' in window.opencode_status.text()) is (not confirmed)
    assert sum(path.endswith('/prompt_async') for _, path, _ in calls) == 1
    assert any(path.endswith('/abort') for _, path, _ in calls[count:])
    assert 'JARVIS_OPEN_CODE_OK' not in window.chat.toPlainText()
