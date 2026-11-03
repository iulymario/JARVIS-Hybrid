import pytest
from jarvis_hybrid.core.agent_tasks import AgentTaskError
"""Teste pentru recuperarea rapoartelor Coder si Tester."""

import importlib.util
from pathlib import Path
from unittest.mock import Mock, patch


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "tools"
    / "test_coder_tester.py"
)

spec = importlib.util.spec_from_file_location(
    "coder_tester_script", SCRIPT
)

module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def make_message(role, text):
    return {
        "info": {"role": role},
        "parts": [
            {"type": "text", "text": text}
        ],
    }


def test_extract_text():
    response = {
        "parts": [
            {"type": "text", "text": "Prima linie"},
            {"type": "text", "text": "A doua linie"},
        ]
    }

    assert module.extract_text(response) == (
        "Prima linie\nA doua linie"
    )


def test_recover_reports(capsys):
    coder_messages = [
        make_message("user", "Scrie cod"),
        make_message("assistant", "Cod vechi"),
        make_message("assistant", "Cod nou"),
    ]

    tester_messages = [
        make_message("user", "Verifica"),
        make_message("assistant", "Raport Tester"),
    ]

    bridge = Mock()
    bridge.get_session_messages.side_effect = [
        coder_messages,
        tester_messages,
    ]

    with patch.dict(
        "os.environ",
        {"OPENCODE_TEST_PASSWORD": "test-only"},
    ):
        with patch.object(
            module,
            "OpenCodeBridge",
            return_value=bridge,
        ):
            module.recover_reports()

    output = capsys.readouterr().out

    assert "Cod nou" in output
    assert "Cod vechi" not in output
    assert "Raport Tester" in output
    assert "RECUPERARE FINALIZATA" in output
    assert bridge.get_session_messages.call_count == 2


def test_recover_without_reports(capsys):
    bridge = Mock()
    bridge.get_session_messages.side_effect = [[], []]

    with patch.dict(
        "os.environ",
        {"OPENCODE_TEST_PASSWORD": "test-only"},
    ):
        with patch.object(
            module,
            "OpenCodeBridge",
            return_value=bridge,
        ):
            module.recover_reports()

    output = capsys.readouterr().out

    assert output.count("Nu exista raspuns text.") == 2


def test_tracked_task_success():
    from jarvis_hybrid.core.agent_tasks import AgentTaskStatus

    bridge = Mock()
    bridge.send_readonly_message.side_effect = [
        {"parts": [{"type": "text", "text": "def add(a,b): return a+b"}]},
        {"parts": [{"type": "text", "text": "Codul este corect."}]},
    ]

    task = module.run_tracked_task(
        bridge,
        "Creeaza functia add",
        "ses_coder123",
        "ses_tester123",
    )

    assert task.status == AgentTaskStatus.COMPLETED
    assert task.coder_session == "ses_coder123"
    assert task.tester_session == "ses_tester123"
    assert task.coder_result == "def add(a,b): return a+b"
    assert task.tester_report == "Codul este corect."
    assert bridge.send_readonly_message.call_count == 2


def test_tracked_task_coder_error():
    import pytest

    bridge = Mock()
    bridge.send_readonly_message.side_effect = RuntimeError("Coder offline")

    with pytest.raises(AgentTaskError) as exc_info:
        module.run_tracked_task(
            bridge,
            "Creeaza functia add",
            "ses_coder123",
            "ses_tester123",
        )

    assert bridge.send_readonly_message.call_count == 1


def test_tracked_task_empty_coder_response():
    import pytest

    bridge = Mock()
    bridge.send_readonly_message.return_value = {"parts": []}

    with pytest.raises(AgentTaskError) as exc_info:
        module.run_tracked_task(
            bridge,
            "Creeaza functia add",
            "ses_coder123",
            "ses_tester123",
        )

    assert bridge.send_readonly_message.call_count == 1


def test_tracked_task_tester_error():
    import pytest

    bridge = Mock()
    bridge.send_readonly_message.side_effect = [
        {"parts": [{"type": "text", "text": "def add(a,b): return a+b"}]},
        RuntimeError("Tester offline"),
    ]

    with pytest.raises(AgentTaskError) as exc_info:
        module.run_tracked_task(
            bridge,
            "Creeaza functia add",
            "ses_coder123",
            "ses_tester123",
        )

    assert bridge.send_readonly_message.call_count == 2


def test_tracked_task_empty_tester_response():
    import pytest

    bridge = Mock()
    bridge.send_readonly_message.side_effect = [
        {"parts": [{"type": "text", "text": "def add(a,b): return a+b"}]},
        {"parts": []},
    ]

    with pytest.raises(AgentTaskError) as exc_info:
        module.run_tracked_task(
            bridge,
            "Creeaza functia add",
            "ses_coder123",
            "ses_tester123",
        )

    assert bridge.send_readonly_message.call_count == 2


def test_tracked_task_preserves_failure_details():
    import pytest
    from jarvis_hybrid.core.agent_tasks import AgentTaskError, AgentTaskStatus

    bridge = Mock()
    bridge.send_readonly_message.side_effect = RuntimeError("Coder offline")

    with pytest.raises(AgentTaskError) as exc_info:
        module.run_tracked_task(
            bridge,
            "Creeaza o functie Python",
            "ses_coder123",
            "ses_tester123",
        )

    error = exc_info.value

    assert error.task.status == AgentTaskStatus.FAILED
    assert error.task.task_id
    assert error.task.coder_session == "ses_coder123"
    assert error.task.tester_session is None
    assert error.summary()["status"] == "failed"
    assert isinstance(error.__cause__, RuntimeError)
    assert str(error.__cause__) == "Coder offline"


def test_tracked_task_sqlite_success(tmp_path):
    from jarvis_hybrid.storage.database import Database
    from jarvis_hybrid.storage.agent_task_store import AgentTaskStore

    database = Database(tmp_path / "agents.db")
    database.initialize()

    store = AgentTaskStore(database)
    store.initialize()

    bridge = Mock()
    bridge.send_readonly_message.side_effect = [
        {
            "parts": [
                {"type": "text", "text": "def add(a, b): return a + b"}
            ]
        },
        {
            "parts": [
                {"type": "text", "text": "Raport: cod corect"}
            ]
        },
    ]

    task = module.run_tracked_task(
        bridge,
        "Creeaza o functie add",
        "ses_coder123",
        "ses_tester123",
        store=store,
    )

    recovered = store.get(task.task_id)

    assert recovered is not None
    assert recovered["status"] == "completed"
    assert recovered["coder_session"] == "ses_coder123"
    assert recovered["tester_session"] == "ses_tester123"
    assert recovered["coder_result"] == "def add(a, b): return a + b"
    assert recovered["tester_report"] == "Raport: cod corect"
    assert recovered["error_message"] is None


def test_tracked_task_sqlite_failure(tmp_path):
    import pytest

    from jarvis_hybrid.core.agent_tasks import AgentTaskError
    from jarvis_hybrid.storage.database import Database
    from jarvis_hybrid.storage.agent_task_store import AgentTaskStore

    database = Database(tmp_path / "agents.db")
    database.initialize()

    store = AgentTaskStore(database)
    store.initialize()

    bridge = Mock()
    bridge.send_readonly_message.side_effect = RuntimeError("Coder offline")

    with pytest.raises(AgentTaskError) as exc_info:
        module.run_tracked_task(
            bridge,
            "Creeaza o functie add",
            "ses_coder123",
            "ses_tester123",
            store=store,
        )

    error = exc_info.value
    recovered = store.get(error.task.task_id)

    assert recovered is not None
    assert recovered["status"] == "failed"
    assert recovered["coder_session"] == "ses_coder123"
    assert recovered["error_message"] == "Coder offline"
    assert str(error.__cause__) == "Coder offline"


def test_tracked_task_save_sequence():
    bridge = Mock()
    bridge.send_readonly_message.side_effect = [
        {"parts": [{"type": "text", "text": "def square(n): return n*n"}]},
        {"parts": [{"type": "text", "text": "Raport Tester"}]},
    ]

    saved = []

    store = Mock()
    store.save.side_effect = (
        lambda task, error_message=None:
        saved.append((task.status.value, error_message))
    )

    task = module.run_tracked_task(
        bridge,
        "Creeaza functia square",
        "ses_coder123",
        "ses_tester123",
        store=store,
    )

    assert [status for status, _ in saved] == [
        "created",
        "coding",
        "testing",
        "completed",
    ]
    assert all(error is None for _, error in saved)
    assert task.status.value == "completed"


def test_tracked_task_failed_save_sequence():
    import pytest
    from jarvis_hybrid.core.agent_tasks import AgentTaskError

    bridge = Mock()
    bridge.send_readonly_message.side_effect = RuntimeError("Coder offline")

    saved = []

    store = Mock()
    store.save.side_effect = (
        lambda task, error_message=None:
        saved.append((task.status.value, error_message))
    )

    with pytest.raises(AgentTaskError):
        module.run_tracked_task(
            bridge,
            "Creeaza functia square",
            "ses_coder123",
            "ses_tester123",
            store=store,
        )

    assert saved == [
        ("created", None),
        ("coding", None),
        ("failed", "Coder offline"),
    ]


def test_tracked_task_sqlite_unavailable_at_creation():
    import sqlite3
    import pytest

    bridge = Mock()
    store = Mock()
    store.save.side_effect = sqlite3.OperationalError(
        "database is locked"
    )

    with pytest.raises(sqlite3.OperationalError):
        module.run_tracked_task(
            bridge,
            "Creeaza o functie Python",
            "ses_coder123",
            "ses_tester123",
            store=store,
        )

    bridge.send_readonly_message.assert_not_called()
    assert store.save.call_count == 1


def test_tracked_task_sqlite_unavailable_before_coder():
    import sqlite3
    import pytest

    bridge = Mock()
    store = Mock()

    # Prima salvare reuseste, a doua esueaza.
    store.save.side_effect = [
        None,
        sqlite3.OperationalError("database is locked"),
        None,
    ]

    from jarvis_hybrid.core.agent_tasks import AgentTaskError

    with pytest.raises(AgentTaskError) as exc_info:
        module.run_tracked_task(
            bridge,
            "Creeaza o functie Python",
            "ses_coder123",
            "ses_tester123",
            store=store,
        )

    bridge.send_readonly_message.assert_not_called()
    assert exc_info.value.task.status.value == "failed"
    assert isinstance(
        exc_info.value.__cause__,
        sqlite3.OperationalError,
    )


def test_preserve_coder_error_when_sqlite_fails():
    import sqlite3
    import pytest
    from jarvis_hybrid.core.agent_tasks import AgentTaskError

    bridge = Mock()
    bridge.send_readonly_message.side_effect = RuntimeError(
        "Coder offline"
    )

    store = Mock()
    store.save.side_effect = [
        None,  # CREATED
        None,  # CODING
        sqlite3.OperationalError("database is locked"),  # FAILED
    ]

    with pytest.raises(AgentTaskError) as exc_info:
        module.run_tracked_task(
            bridge,
            "Creeaza o functie Python",
            "ses_coder123",
            "ses_tester123",
            store=store,
        )

    error = exc_info.value

    assert error.task.status.value == "failed"
    assert isinstance(error.__cause__, RuntimeError)
    assert str(error.__cause__) == "Coder offline"
    assert bridge.send_readonly_message.call_count == 1


def test_storage_error_is_preserved():
    import sqlite3
    import pytest
    from jarvis_hybrid.core.agent_tasks import AgentTaskError

    bridge = Mock()
    bridge.send_readonly_message.side_effect = RuntimeError("Coder offline")

    store = Mock()
    store.save.side_effect = [
        None,
        None,
        sqlite3.OperationalError("database is locked"),
    ]

    with pytest.raises(AgentTaskError) as exc_info:
        module.run_tracked_task(
            bridge,
            "Creeaza o functie",
            "ses_coder123",
            "ses_tester123",
            store=store,
        )

    error = exc_info.value

    assert error.task.status.value == "failed"
    assert str(error.__cause__) == "Coder offline"
    assert isinstance(error.storage_error, sqlite3.OperationalError)
    assert str(error.storage_error) == "database is locked"
    assert bridge.send_readonly_message.call_count == 1


def test_storage_error_is_none_when_save_succeeds():
    import pytest
    from jarvis_hybrid.core.agent_tasks import AgentTaskError

    bridge = Mock()
    bridge.send_readonly_message.side_effect = RuntimeError("Coder offline")

    store = Mock()

    with pytest.raises(AgentTaskError) as exc_info:
        module.run_tracked_task(
            bridge,
            "Creeaza o functie",
            "ses_coder123",
            "ses_tester123",
            store=store,
        )

    error = exc_info.value

    assert error.task.status.value == "failed"
    assert str(error.__cause__) == "Coder offline"
    assert error.storage_error is None
    assert store.save.call_count == 3


def test_reserve_agent_operation_success():
    store = Mock()

    store.reserve.return_value = "op_test123"
    store.get.return_value = {
        "operation_id": "op_test123",
        "status": "reserved",
    }

    result = module.reserve_agent_operation(
        store,
        "task123",
        "coder",
        "ses_coder123",
    )

    assert result == "op_test123"
    store.reserve.assert_called_once_with(
        task_id="task123",
        role="coder",
        session_id="ses_coder123",
    )


def test_reserve_agent_operation_duplicate():
    import sqlite3
    import pytest

    store = Mock()
    store.reserve.side_effect = sqlite3.IntegrityError(
        "UNIQUE constraint failed"
    )

    with pytest.raises(RuntimeError, match="exista deja"):
        module.reserve_agent_operation(
            store,
            "task123",
            "coder",
            "ses_coder123",
        )

    store.get.assert_not_called()


def test_reserve_agent_operation_missing_record():
    import pytest

    store = Mock()
    store.reserve.return_value = "op_test123"
    store.get.return_value = None

    with pytest.raises(RuntimeError, match="nu a fost confirmata"):
        module.reserve_agent_operation(
            store,
            "task123",
            "coder",
            "ses_coder123",
        )


def test_reserve_agent_operation_invalid_status():
    import pytest

    store = Mock()
    store.reserve.return_value = "op_test123"
    store.get.return_value = {
        "operation_id": "op_test123",
        "status": "dispatching",
    }

    with pytest.raises(RuntimeError, match="nu a fost confirmata"):
        module.reserve_agent_operation(
            store,
            "task123",
            "coder",
            "ses_coder123",
        )


def test_prepare_dispatch_success():
    store = Mock()
    store.get.return_value = {"status": "reserved"}
    store.mark_dispatching.return_value = True

    result = module.prepare_agent_dispatch(store, "op_test123")

    assert result == "op_test123"
    store.mark_dispatching.assert_called_once_with("op_test123")


def test_prepare_dispatch_invalid_id():
    import pytest

    store = Mock()

    with pytest.raises(ValueError, match="Operation ID invalid"):
        module.prepare_agent_dispatch(store, "")

    store.get.assert_not_called()


def test_prepare_dispatch_missing_operation():
    import pytest

    store = Mock()
    store.get.return_value = None

    with pytest.raises(RuntimeError, match="nu exista"):
        module.prepare_agent_dispatch(store, "op_missing")

    store.mark_dispatching.assert_not_called()


def test_prepare_dispatch_prevents_duplicate():
    import pytest

    store = Mock()
    store.get.return_value = {"status": "dispatching"}

    with pytest.raises(RuntimeError, match="Nu retrimitem"):
        module.prepare_agent_dispatch(store, "op_test123")

    store.mark_dispatching.assert_not_called()


def test_prepare_dispatch_unconfirmed_transition():
    import pytest

    store = Mock()
    store.get.return_value = {"status": "reserved"}
    store.mark_dispatching.return_value = False

    with pytest.raises(RuntimeError, match="nu a fost confirmata"):
        module.prepare_agent_dispatch(store, "op_test123")


def test_mark_operation_unknown_success():
    store = Mock()
    store.get.side_effect = [
        {"status": "dispatching"},
        {"status": "unknown"},
    ]
    store.mark_unknown.return_value = True

    result = module.mark_agent_operation_unknown(store, "op_test123")

    assert result["status"] == "unknown"
    store.mark_unknown.assert_called_once_with("op_test123")


def test_mark_operation_unknown_idempotent():
    store = Mock()
    store.get.return_value = {"status": "unknown"}

    result = module.mark_agent_operation_unknown(store, "op_test123")

    assert result["status"] == "unknown"
    store.mark_unknown.assert_not_called()


def test_mark_operation_unknown_invalid_id():
    import pytest

    store = Mock()

    with pytest.raises(ValueError, match="Operation ID invalid"):
        module.mark_agent_operation_unknown(store, "")

    store.get.assert_not_called()


def test_mark_operation_unknown_reject_reserved():
    import pytest

    store = Mock()
    store.get.return_value = {"status": "reserved"}

    with pytest.raises(RuntimeError, match="dispatching"):
        module.mark_agent_operation_unknown(store, "op_test123")

    store.mark_unknown.assert_not_called()


def test_mark_operation_unknown_unconfirmed():
    import pytest

    store = Mock()
    store.get.return_value = {"status": "dispatching"}
    store.mark_unknown.return_value = False

    with pytest.raises(RuntimeError, match="nu a fost confirmata"):
        module.mark_agent_operation_unknown(store, "op_test123")


def test_inspect_operation_history_found():
    operation_id = "a" * 32
    bridge = Mock()
    bridge.get_session_messages.return_value = [
        make_message("user", f"Operation ID: {operation_id}"),
    ]

    result = module.inspect_agent_operation_history(
        bridge, "ses_coder123", operation_id
    )

    assert result["found"] is True
    assert len(result["matches"]) == 1
    assert result["matches"][0]["role"] == "user"


def test_inspect_operation_history_not_found():
    bridge = Mock()
    bridge.get_session_messages.return_value = [
        make_message("user", "Alta operatie"),
    ]

    result = module.inspect_agent_operation_history(
        bridge, "ses_coder123", "a" * 32
    )

    assert result["found"] is False
    assert result["matches"] == []


def test_inspect_operation_history_invalid_id():
    import pytest

    bridge = Mock()

    with pytest.raises(ValueError, match="Operation ID invalid"):
        module.inspect_agent_operation_history(
            bridge, "ses_coder123", "invalid"
        )

    bridge.get_session_messages.assert_not_called()


def test_inspect_operation_history_no_partial_match():
    operation_id = "a" * 32

    bridge = Mock()
    bridge.get_session_messages.return_value = [
        make_message("user", "f" + operation_id + "b"),
    ]

    result = module.inspect_agent_operation_history(
        bridge, "ses_coder123", operation_id
    )

    assert result["found"] is False


def test_inspect_operation_history_multiple_matches():
    operation_id = "a" * 32

    bridge = Mock()
    bridge.get_session_messages.return_value = [
        make_message("user", f"Operation ID: {operation_id}"),
        make_message("assistant", f"Raport operatie {operation_id}"),
    ]

    result = module.inspect_agent_operation_history(
        bridge, "ses_coder123", operation_id
    )

    assert result["found"] is True
    assert len(result["matches"]) == 2
    assert {item["role"] for item in result["matches"]} == {
        "user",
        "assistant",
    }


def test_correlate_response_success():
    messages = [
        {
            "info": {"id": "msg_user1", "role": "user"},
            "parts": [{"type": "text", "text": "Scrie cod"}],
        },
        {
            "info": {
                "id": "msg_assistant1",
                "role": "assistant",
                "parentID": "msg_user1",
                "finish": "stop",
            },
            "parts": [{"type": "text", "text": "Cod generat"}],
        },
    ]

    result = module.correlate_agent_response(messages, "msg_user1")

    assert result["found"] is True
    assert result["completed"] is True
    assert result["text"] == "Cod generat"


def test_correlate_response_missing_user():
    result = module.correlate_agent_response([], "msg_missing")

    assert result["found"] is False
    assert result["completed"] is False
    assert result["reason"] == "user_message_missing_or_ambiguous"


def test_correlate_response_missing_assistant():
    messages = [
        {
            "info": {"id": "msg_user1", "role": "user"},
            "parts": [{"type": "text", "text": "Scrie cod"}],
        }
    ]

    result = module.correlate_agent_response(messages, "msg_user1")

    assert result["found"] is False
    assert result["reason"] == "assistant_missing_or_ambiguous"


def test_correlate_response_incomplete():
    messages = [
        {
            "info": {"id": "msg_user1", "role": "user"},
            "parts": [{"type": "text", "text": "Scrie cod"}],
        },
        {
            "info": {
                "id": "msg_assistant1",
                "role": "assistant",
                "parentID": "msg_user1",
                "finish": "length",
            },
            "parts": [{"type": "text", "text": "Cod partial"}],
        },
    ]

    result = module.correlate_agent_response(messages, "msg_user1")

    assert result["found"] is True
    assert result["completed"] is False
    assert result["reason"] == "incomplete"


def test_correlate_response_ambiguous():
    messages = [
        {
            "info": {"id": "msg_user1", "role": "user"},
            "parts": [],
        },
        {
            "info": {
                "id": "msg_a1",
                "role": "assistant",
                "parentID": "msg_user1",
                "finish": "stop",
            },
            "parts": [{"type": "text", "text": "Raspuns 1"}],
        },
        {
            "info": {
                "id": "msg_a2",
                "role": "assistant",
                "parentID": "msg_user1",
                "finish": "stop",
            },
            "parts": [{"type": "text", "text": "Raspuns 2"}],
        },
    ]

    result = module.correlate_agent_response(messages, "msg_user1")

    assert result["found"] is False
    assert result["reason"] == "assistant_missing_or_ambiguous"


def test_correlate_response_invalid_id():
    import pytest

    with pytest.raises(ValueError, match="User message ID invalid"):
        module.correlate_agent_response([], "")


def make_operation_messages(
    session_id="ses_coder123",
    finish="stop",
):
    return [
        {
            "info": {
                "id": "msg_user123",
                "role": "user",
                "sessionID": session_id,
            },
            "parts": [
                {"type": "text", "text": "Scrie cod"}
            ],
        },
        {
            "info": {
                "id": "msg_assistant123",
                "role": "assistant",
                "parentID": "msg_user123",
                "sessionID": session_id,
                "finish": finish,
            },
            "parts": [
                {"type": "text", "text": "Cod generat"}
            ],
        },
    ]


def make_operation_store(
    status="dispatching",
    assistant_id=None,
):
    store = Mock()
    store.get.return_value = {
        "status": status,
        "session_id": "ses_coder123",
        "user_message_id": "msg_user123",
        "assistant_message_id": assistant_id,
    }
    return store


def test_verify_agent_response_success():
    bridge = Mock()
    bridge.get_session_messages.return_value = (
        make_operation_messages()
    )
    store = make_operation_store()

    result = module.verify_agent_operation_response(
        bridge, store, "a" * 32
    )

    assert result["verified"] is True
    assert result["assistant_message_id"] == "msg_assistant123"


def test_verify_agent_response_wrong_session():
    import pytest

    bridge = Mock()
    bridge.get_session_messages.return_value = (
        make_operation_messages(session_id="ses_other123")
    )
    store = make_operation_store()

    with pytest.raises(RuntimeError, match="Session ID"):
        module.verify_agent_operation_response(
            bridge, store, "a" * 32
        )


def test_verify_agent_response_incomplete():
    import pytest

    bridge = Mock()
    bridge.get_session_messages.return_value = (
        make_operation_messages(finish="length")
    )
    store = make_operation_store()

    with pytest.raises(RuntimeError, match="neconfirmat"):
        module.verify_agent_operation_response(
            bridge, store, "a" * 32
        )


def test_verify_agent_response_conflicting_id():
    import pytest

    bridge = Mock()
    bridge.get_session_messages.return_value = (
        make_operation_messages()
    )
    store = make_operation_store(
        assistant_id="msg_different123"
    )

    with pytest.raises(RuntimeError, match="nu corespunde"):
        module.verify_agent_operation_response(
            bridge, store, "a" * 32
        )


def test_verify_agent_response_missing_operation():
    import pytest

    bridge = Mock()
    store = Mock()
    store.get.return_value = None

    with pytest.raises(RuntimeError, match="nu exista"):
        module.verify_agent_operation_response(
            bridge, store, "a" * 32
        )

    bridge.get_session_messages.assert_not_called()


def test_verify_agent_response_invalid_state():
    import pytest

    bridge = Mock()
    store = make_operation_store(status="reserved")

    with pytest.raises(RuntimeError, match="nu permite"):
        module.verify_agent_operation_response(
            bridge, store, "a" * 32
        )

    bridge.get_session_messages.assert_not_called()


def test_complete_verified_operation_success():
    bridge = Mock()
    store = Mock()
    store.mark_completed_verified.return_value = True

    verified = {
        "operation_id": "a" * 32,
        "session_id": "ses_coder123",
        "user_message_id": "msg_user123",
        "assistant_message_id": "msg_assistant123",
        "verified": True,
    }

    with patch.object(
        module, "verify_agent_operation_response",
        return_value=verified,
    ):
        result = module.complete_verified_agent_operation(
            bridge, store, "a" * 32
        )

    assert result["status"] == "completed"
    store.mark_completed_verified.assert_called_once_with(
        "a" * 32, "ses_coder123",
        "msg_user123", "msg_assistant123",
    )
    store.save_assistant_message_id.assert_not_called()
    store.mark_completed.assert_not_called()


def test_complete_verified_operation_rejects_incomplete():
    bridge = Mock()
    store = Mock()

    with patch.object(
        module, "verify_agent_operation_response",
        side_effect=RuntimeError("Raspuns neconfirmat"),
    ):
        with pytest.raises(RuntimeError, match="neconfirmat"):
            module.complete_verified_agent_operation(
                bridge, store, "a" * 32
            )

    store.mark_completed_verified.assert_not_called()


def test_complete_verified_operation_rejects_conflicting_id():
    bridge = Mock()
    store = Mock()

    with patch.object(
        module, "verify_agent_operation_response",
        side_effect=RuntimeError(
            "Assistant message ID nu corespunde."
        ),
    ):
        with pytest.raises(RuntimeError, match="nu corespunde"):
            module.complete_verified_agent_operation(
                bridge, store, "a" * 32
            )

    store.mark_completed_verified.assert_not_called()


def test_complete_verified_operation_rejects_missing_operation():
    bridge = Mock()
    store = Mock()

    with patch.object(
        module, "verify_agent_operation_response",
        side_effect=RuntimeError("Operatia nu exista."),
    ):
        with pytest.raises(RuntimeError, match="nu exista"):
            module.complete_verified_agent_operation(
                bridge, store, "a" * 32
            )

    store.mark_completed_verified.assert_not_called()


def test_complete_verified_operation_rejects_save_failure():
    bridge = Mock()
    store = Mock()
    store.mark_completed_verified.return_value = False

    verified = {
        "operation_id": "a" * 32,
        "session_id": "ses_coder123",
        "user_message_id": "msg_user123",
        "assistant_message_id": "msg_assistant123",
        "verified": True,
    }

    with patch.object(
        module, "verify_agent_operation_response",
        return_value=verified,
    ):
        with pytest.raises(RuntimeError, match="atomica.*respinsa"):
            module.complete_verified_agent_operation(
                bridge, store, "a" * 32
            )

    store.mark_completed_verified.assert_called_once()


def test_complete_verified_operation_rejects_transition_failure():
    bridge = Mock()
    store = Mock()
    store.mark_completed_verified.return_value = False

    verified = {
        "operation_id": "a" * 32,
        "session_id": "ses_coder123",
        "user_message_id": "msg_user123",
        "assistant_message_id": "msg_assistant123",
        "verified": True,
    }

    with patch.object(
        module, "verify_agent_operation_response",
        return_value=verified,
    ):
        with pytest.raises(RuntimeError, match="respinsa"):
            module.complete_verified_agent_operation(
                bridge, store, "a" * 32
            )

    store.mark_completed.assert_not_called()
    store.mark_completed_verified.assert_called_once()



def test_recover_unknown_operation_success(tmp_path):
    """Operatie unknown recuperata din istoricul OpenCode."""
    from jarvis_hybrid.storage.database import Database
    from jarvis_hybrid.storage.agent_operation_store import AgentOperationStore

    store = AgentOperationStore(
        Database(tmp_path / "recover_success.db")
    )
    store.initialize()

    operation_id = store.reserve(
        "task_recover", "coder", "ses_coder123"
    )
    assert store.mark_dispatching(operation_id)
    assert store.save_user_message_id(
        operation_id, "msg_user123"
    )
    assert store.mark_unknown(operation_id)

    bridge = Mock()
    bridge.get_session_messages.return_value = (
        make_operation_messages()
    )

    result = module.complete_verified_agent_operation(
        bridge, store, operation_id
    )

    assert result["status"] == "completed"
    assert store.get(operation_id)["status"] == "completed"
    assert store.get(operation_id)["assistant_message_id"] == (
        "msg_assistant123"
    )

    bridge.get_session_messages.assert_called_once_with(
        "ses_coder123"
    )
    bridge.send_readonly_message.assert_not_called()


def test_recover_unknown_operation_rejects_incomplete(tmp_path):
    """Raspuns incomplet: operatia ramane unknown."""
    from jarvis_hybrid.storage.database import Database
    from jarvis_hybrid.storage.agent_operation_store import AgentOperationStore

    store = AgentOperationStore(
        Database(tmp_path / "recover_incomplete.db")
    )
    store.initialize()

    operation_id = store.reserve(
        "task_incomplete", "coder", "ses_coder123"
    )
    assert store.mark_dispatching(operation_id)
    assert store.save_user_message_id(
        operation_id, "msg_user123"
    )
    assert store.mark_unknown(operation_id)

    bridge = Mock()
    bridge.get_session_messages.return_value = (
        make_operation_messages(finish="length")
    )

    with pytest.raises(RuntimeError, match="neconfirmat"):
        module.complete_verified_agent_operation(
            bridge, store, operation_id
        )

    saved = store.get(operation_id)
    assert saved["status"] == "unknown"
    assert saved["assistant_message_id"] is None

    bridge.send_readonly_message.assert_not_called()


def test_recover_unknown_operation_rejects_wrong_session(tmp_path):
    """Istoric din alta sesiune: recuperare blocata."""
    from jarvis_hybrid.storage.database import Database
    from jarvis_hybrid.storage.agent_operation_store import AgentOperationStore

    store = AgentOperationStore(
        Database(tmp_path / "recover_session.db")
    )
    store.initialize()

    operation_id = store.reserve(
        "task_session", "tester", "ses_coder123"
    )
    assert store.mark_dispatching(operation_id)
    assert store.save_user_message_id(
        operation_id, "msg_user123"
    )
    assert store.mark_unknown(operation_id)

    bridge = Mock()
    bridge.get_session_messages.return_value = (
        make_operation_messages(session_id="ses_other123")
    )

    with pytest.raises(RuntimeError, match="Session ID"):
        module.complete_verified_agent_operation(
            bridge, store, operation_id
        )

    assert store.get(operation_id)["status"] == "unknown"
    bridge.send_readonly_message.assert_not_called()


def test_diagnose_operation_missing():
    store = Mock()
    store.get.return_value = None

    result = module.diagnose_agent_operation(
        store, "missing_operation"
    )

    assert result["state"] == "missing"
    assert result["safe_to_resend"] is False
    assert result["action"] == "investigate"


def test_diagnose_operation_reserved():
    store = Mock()
    store.get.return_value = {
        "status": "reserved",
        "user_message_id": None,
    }

    result = module.diagnose_agent_operation(store, "op_reserved")

    assert result["state"] == "reserved"
    assert result["safe_to_resend"] is False
    assert result["action"] == "inspect_before_dispatch"


def test_diagnose_operation_unresolved_dispatch():
    store = Mock()
    store.get.return_value = {
        "status": "dispatching",
        "user_message_id": None,
    }

    result = module.diagnose_agent_operation(store, "op_dispatch")

    assert result["state"] == "unresolved_dispatch"
    assert result["safe_to_resend"] is False
    assert result["action"] == "manual_reconciliation"


def test_diagnose_operation_unknown_without_id():
    store = Mock()
    store.get.return_value = {
        "status": "unknown",
        "user_message_id": None,
    }

    result = module.diagnose_agent_operation(store, "op_unknown")

    assert result["state"] == "unresolved_dispatch"
    assert result["safe_to_resend"] is False
    assert result["action"] == "manual_reconciliation"


def test_diagnose_operation_recoverable():
    store = Mock()
    store.get.return_value = {
        "status": "unknown",
        "user_message_id": "msg_user123",
    }

    result = module.diagnose_agent_operation(store, "op_recover")

    assert result["state"] == "recoverable"
    assert result["safe_to_resend"] is False
    assert result["action"] == "inspect_opencode_history"


def test_diagnose_operation_completed():
    store = Mock()
    store.get.return_value = {
        "status": "completed",
        "user_message_id": "msg_user123",
    }

    result = module.diagnose_agent_operation(store, "op_completed")

    assert result["state"] == "completed"
    assert result["safe_to_resend"] is False
    assert result["action"] == "none"


def make_report_operation(
    operation_id, status, user_message_id=None
):
    return {
        "operation_id": operation_id,
        "task_id": "task_" + operation_id,
        "agent_role": "coder",
        "session_id": "ses_coder123",
        "status": status,
        "user_message_id": user_message_id,
    }


def test_operations_report_empty():
    report = module.build_agent_operations_report([])

    assert report["total"] == 0
    assert all(count == 0 for count in report["counts"].values())


def test_operations_report_completed():
    report = module.build_agent_operations_report([
        make_report_operation("op1", "completed", "msg_user123"),
    ])

    assert report["counts"]["completed"] == 1
    assert report["total"] == 1


def test_operations_report_recoverable():
    report = module.build_agent_operations_report([
        make_report_operation("op1", "unknown", "msg_user123"),
    ])

    assert report["counts"]["recoverable"] == 1
    assert report["categories"]["recoverable"][0][
        "safe_to_resend"
    ] is False


def test_operations_report_manual_reconciliation():
    report = module.build_agent_operations_report([
        make_report_operation("op1", "dispatching"),
    ])

    assert report["counts"]["manual_reconciliation"] == 1


def test_operations_report_reserved():
    report = module.build_agent_operations_report([
        make_report_operation("op1", "reserved"),
    ])

    assert report["counts"]["reserved"] == 1


def test_operations_report_invalid_status():
    report = module.build_agent_operations_report([
        make_report_operation("op1", "invalid_status"),
    ])

    assert report["counts"]["investigate"] == 1


def test_operations_report_never_authorizes_resend():
    operations = [
        make_report_operation("op1", "completed", "msg_user1"),
        make_report_operation("op2", "unknown", "msg_user2"),
        make_report_operation("op3", "unknown"),
        make_report_operation("op4", "reserved"),
        make_report_operation("op5", "invalid_status"),
    ]

    report = module.build_agent_operations_report(operations)

    assert report["total"] == 5
    assert all(
        item["safe_to_resend"] is False
        for items in report["categories"].values()
        for item in items
    )


def test_stored_report_empty():
    store = Mock()
    store.list_operations.return_value = []

    report = module.build_stored_agent_operations_report(
        store, limit=10
    )

    assert report["total"] == 0
    assert report["source"] == "sqlite"
    assert report["truncated"] is False
    store.list_operations.assert_called_once_with(limit=10)


def test_stored_report_classification():
    store = Mock()
    store.list_operations.return_value = [
        make_report_operation("op1", "completed", "msg_user1"),
        make_report_operation("op2", "unknown", "msg_user2"),
        make_report_operation("op3", "unknown"),
        make_report_operation("op4", "reserved"),
    ]

    report = module.build_stored_agent_operations_report(
        store, limit=10
    )

    assert report["total"] == 4
    assert report["counts"]["completed"] == 1
    assert report["counts"]["recoverable"] == 1
    assert report["counts"]["manual_reconciliation"] == 1
    assert report["counts"]["reserved"] == 1


def test_stored_report_limit_reached():
    store = Mock()
    store.list_operations.return_value = [
        make_report_operation("op1", "completed", "msg_user1"),
        make_report_operation("op2", "reserved"),
    ]

    report = module.build_stored_agent_operations_report(
        store, limit=2
    )

    assert report["total"] == 2
    assert report["truncated"] is True
    store.list_operations.assert_called_once_with(limit=2)


def test_stored_report_is_read_only():
    operations = [
        make_report_operation("op1", "unknown", "msg_user1"),
    ]
    original = [dict(item) for item in operations]

    store = Mock()
    store.list_operations.return_value = operations

    report = module.build_stored_agent_operations_report(
        store, limit=10
    )

    assert operations == original
    assert report["total"] == 1
    store.mark_completed_verified.assert_not_called()
    store.mark_unknown.assert_not_called()
    store.reserve.assert_not_called()


def test_stored_report_never_authorizes_resend():
    store = Mock()
    store.list_operations.return_value = [
        make_report_operation("op1", "completed", "msg_user1"),
        make_report_operation("op2", "unknown", "msg_user2"),
        make_report_operation("op3", "dispatching"),
        make_report_operation("op4", "reserved"),
    ]

    report = module.build_stored_agent_operations_report(
        store, limit=10
    )

    assert all(
        item["safe_to_resend"] is False
        for items in report["categories"].values()
        for item in items
    )


def test_verify_agent_response_rejects_tool_parts():
    bridge = Mock()
    messages = make_operation_messages()
    messages[1]["parts"].append({"type": "tool", "name": "bash"})
    bridge.get_session_messages.return_value = messages
    store = make_operation_store()

    with pytest.raises(RuntimeError, match="instrument nepermisa"):
        module.verify_agent_operation_response(
            bridge, store, "a" * 32
        )


def test_reconcile_agent_operation_to_task_coder_and_tester(tmp_path):
    from jarvis_hybrid.core.agent_tasks import AgentTask
    from jarvis_hybrid.storage.database import Database
    from jarvis_hybrid.storage.agent_operation_store import AgentOperationStore
    from jarvis_hybrid.storage.agent_task_store import AgentTaskStore

    db = Database(tmp_path / "reconcile.db")
    db.initialize()
    op_store = AgentOperationStore(db)
    op_store.initialize()
    task_store = AgentTaskStore(db)
    task_store.initialize()

    task = AgentTask("Implementeaza is_even")
    task.start_coding("ses_coder123")
    task_store.save(task)

    coder_op = op_store.reserve(task.task_id, "coder", "ses_coder123")
    op_store.mark_dispatching(coder_op)
    op_store.save_user_message_id(coder_op, "msg_user123")
    op_store.mark_unknown(coder_op)

    bridge = Mock()
    bridge.get_session_messages.return_value = make_operation_messages(
        session_id="ses_coder123"
    )

    rec_coder = module.reconcile_agent_operation_to_task(
        bridge,
        op_store,
        task_store,
        coder_op,
        tester_session="ses_tester123",
    )
    assert rec_coder["status"] == "completed"
    assert rec_coder["task_status"] == "testing"
    assert rec_coder["tests_executed"] is False
    assert rec_coder["safe_to_resend"] is False
    assert task_store.get(task.task_id)["coder_result"] == "Cod generat"

    tester_op = op_store.reserve(task.task_id, "tester", "ses_tester123")
    op_store.mark_dispatching(tester_op)
    op_store.save_user_message_id(tester_op, "msg_user123")
    op_store.mark_unknown(tester_op)

    bridge.get_session_messages.return_value = make_operation_messages(
        session_id="ses_tester123"
    )

    rec_tester = module.reconcile_agent_operation_to_task(
        bridge,
        op_store,
        task_store,
        tester_op,
    )
    assert rec_tester["status"] == "completed"
    assert rec_tester["task_status"] == "completed"
    assert rec_tester["tests_executed"] is False
    assert rec_tester["verification_mode"] == "ai_static_review_only"
    assert task_store.get(task.task_id)["status"] == "completed"
    bridge.send_readonly_message.assert_not_called()
