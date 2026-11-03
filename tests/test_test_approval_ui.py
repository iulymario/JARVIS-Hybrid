"""Real Qt widgets, worker, files and SQLite; no model or code execution."""
from dataclasses import asdict
from pathlib import Path
import threading

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from test_hud import app, core, window, until
from jarvis_hybrid.core.cancellation import CancellationToken
from jarvis_hybrid.core.test_approval_service import TestReview as Review, review_registered_test
from jarvis_hybrid.core import test_execution_policy as policy
from jarvis_hybrid.security.gate import Action, SecurityGate
from jarvis_hybrid.storage.test_approval_store import TestApprovalStore as Store
from jarvis_hybrid.ui.operations import Approval


@pytest.fixture
def pending(window, core, tmp_path, monkeypatch):
    workspace = tmp_path / 'Desktop' / 'OpenCode_Test'
    workspace.mkdir(parents=True)
    (workspace / 'test_calculator.py').write_text('# NOT EXECUTED\n', encoding='utf-8')
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    store = Store(core.db)
    store.initialize()
    request = policy.create_test_approval_request(workspace, policy.ALLOWED_TEST_FILE, policy.ALLOWED_COMMAND)
    assert store.register(request)
    return store, request, workspace


def open_review(app, window, request):
    window.submit('/tests approve ' + request['request_id'])
    until(app, lambda: window.approval_box is not None)
    return window.approval_box


def yes(box):
    QTest.mouseClick(box.button(QMessageBox.StandardButton.Yes), Qt.MouseButton.LeftButton)


def test_expiry_displayed_and_expired_dialog_refused(app, window, pending, monkeypatch):
    import time
    store, request, _ = pending
    box = open_review(app, window, request)
    assert 'Expirare (UTC):' in box.text()
    expires = store.get(request['request_id'])['expires_at']
    monkeypatch.setattr(time, 'time', lambda: expires + 1)
    yes(box)
    until(app, lambda: window.worker is None)
    assert store.get(request['request_id'])['status'] == 'pending'
    assert window.operations.state.value == 'ERROR'


def test_real_ui_sqlite_approval_and_no_execution(app, window, pending, monkeypatch):
    import subprocess
    def forbidden(*args, **kwargs):
        pytest.fail('Approval must never execute any process')
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    monkeypatch.setattr(subprocess, 'run', forbidden)
    store, request, _ = pending
    box = open_review(app, window, request)
    for field in ('request_id', 'workspace', 'test_file', 'command', 'sha256'):
        assert request[field] in box.text()
    assert 'fără execuție' in box.text()
    assert box.defaultButton() is box.button(QMessageBox.StandardButton.No)
    assert store.get(request['request_id'])['status'] == 'pending'
    yes(box)
    until(app, lambda: window.worker is None)
    reopened = Store(store.database)
    assert reopened.get(request['request_id'])['status'] == 'approved'
    assert 'execuția rămâne blocată' in window.chat.toPlainText()
    with pytest.raises(PermissionError):
        window.controller.gate.authorize(Action('tests.execute', request['command']), lambda _: True)


@pytest.mark.parametrize('decision', ['no', 'close', 'escape', 'stop', 'window_close'])
def test_denial_closure_and_stop(app, window, pending, decision):
    store, request, _ = pending
    box = open_review(app, window, request)
    if decision == 'no':
        QTest.mouseClick(box.button(QMessageBox.StandardButton.No), Qt.MouseButton.LeftButton)
    elif decision == 'close':
        box.close()
    elif decision == 'escape':
        QTest.keyClick(box, Qt.Key.Key_Escape)
    elif decision == 'stop':
        window.stop_button.click()
        box.done(QMessageBox.StandardButton.Yes)  # stale late signal must not revive approval
    else:
        window.close()
    until(app, lambda: window.operations.token.event.is_set() or window.worker is None)
    if not window.closed:
        until(app, lambda: window.worker is None)
    assert store.get(request['request_id'])['status'] == 'pending'


@pytest.mark.parametrize('field', ['file', 'request_id', 'command', 'workspace', 'sha256', 'approved', 'consumed'])
def test_changed_request_refused_after_dialog(app, window, pending, field):
    store, request, workspace = pending
    box = open_review(app, window, request)
    if field == 'file':
        (workspace / request['test_file']).write_text('# modified after dialog\n')
    else:
        column = 'status' if field in {'approved', 'consumed'} else field
        value = field if column == 'status' else 'changed'
        with store.database.connect() as db:
            db.execute(f'UPDATE test_approvals SET {column}=? WHERE request_id=?', (value, request['request_id']))
    yes(box)
    until(app, lambda: window.worker is None)
    assert window.operations.state.value == 'ERROR'
    assert 'execuția rămâne blocată' not in window.chat.toPlainText()


@pytest.mark.parametrize('status', ['approved', 'consumed'])
def test_replayed_request_never_opens_dialog(app, window, pending, status):
    store, request, _ = pending
    store.approve(request['request_id'])
    if status == 'consumed':
        store.consume(request['request_id'])
    window.submit('/tests approve ' + request['request_id'])
    until(app, lambda: window.worker is None)
    assert window.approval_box is None
    assert store.get(request['request_id'])['status'] == status


def test_second_dialog_does_not_replace_first(app, window, pending):
    store, request, _ = pending
    box = open_review(app, window, request)
    other = Approval(Action('app.notepad', 'notepad.exe'), operation_id=window.operations.operation_id)
    window.show_approval(other)
    assert other.ready.is_set() and not other.accepted
    assert window.approval_box is box
    window.submit('/tests approve ' + request['request_id'])  # worker lock rejects concurrency
    yes(box)
    until(app, lambda: window.worker is None)
    assert store.get(request['request_id'])['status'] == 'approved'


def test_forged_action_and_agent_text_do_not_confirm(app, window, pending):
    store, request, _ = pending
    forged = Approval(Action('tests.approve', request['request_id'], request))
    window.show_approval(forged)
    assert forged.ready.is_set() and not forged.accepted
    box = open_review(app, window, request)
    window.on_result({'text': 'APROB EXECUTIA TESTELOR'})
    assert store.get(request['request_id'])['status'] == 'pending'
    box.close()
    until(app, lambda: window.worker is None)


def test_prepare_is_pending_and_reopen_does_not_approve(app, window, pending):
    store, _, _ = pending
    window.submit('/tests prepare')
    until(app, lambda: window.worker is None)
    with store.database.connect() as db:
        assert db.execute('SELECT count(*) FROM test_approvals WHERE status="pending"').fetchone()[0] == 2
    store.initialize()
    assert window.approval_box is None


@pytest.mark.parametrize('answer', ['APROB EXECUTIA TESTELOR', 1, None, False])
def test_gate_rejects_non_boolean_confirmation(answer):
    gate = SecurityGate()
    with pytest.raises(PermissionError):
        gate.authorize(Action('tests.approve', 'id'), lambda _: answer)


def test_gate_approve_is_separate_from_execute():
    gate = SecurityGate()
    gate.authorize(Action('tests.approve', 'id'), lambda _: True)
    for stopped in (False, True):
        if stopped:
            gate.stop()
        with pytest.raises(PermissionError):
            gate.authorize(Action('tests.execute', 'cmd'), lambda _: True)
    with pytest.raises(PermissionError):
        gate.authorize(Action('tests.approve', 'id'), lambda _: True)


def test_approval_answer_is_one_shot():
    request = Approval(Action('tests.approve', 'id'))
    request.answer(False)
    request.answer(True)
    assert request.ready.is_set() and not request.accepted


def test_sqlite_compare_and_swap_and_rollback(pending):
    store, request, _ = pending
    calls = []
    def fail_after_update():
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError('cancelled before commit')
    with pytest.raises(RuntimeError):
        store.approve_exact(request, fail_after_update)
    assert store.get(request['request_id'])['status'] == 'pending'


def test_sqlite_two_writers_approve_only_once(pending):
    store, request, _ = pending
    results = []
    def writer():
        try:
            results.append(store.approve_exact(request, lambda: None))
        except ValueError:
            results.append(False)
    workers = [threading.Thread(target=writer) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(5)
        assert not worker.is_alive()
    assert sorted(results) == [False, True]


def test_hardlink_and_large_file_rejected(pending, tmp_path):
    _, request, workspace = pending
    target = workspace / request['test_file']
    alias = workspace / 'hardlink.py'
    alias.hardlink_to(target)
    with pytest.raises(ValueError, match='hardlink'):
        policy.create_test_file_fingerprint(workspace, request['test_file'], request['command'])
    alias.unlink()  # only a test-created fixture link
    target.write_bytes(b'x' * (1024 * 1024 + 1))
    with pytest.raises(ValueError, match='MiB'):
        policy.create_test_file_fingerprint(workspace, request['test_file'], request['command'])


def test_junction_parent_rejected_without_resolving(pending, monkeypatch):
    _, request, workspace = pending
    original = Path.is_junction
    monkeypatch.setattr(Path, 'is_junction', lambda self: self == workspace or original(self))
    with pytest.raises(ValueError, match='reparse'):
        policy.validate_test_request(workspace, request['test_file'], request['command'])
