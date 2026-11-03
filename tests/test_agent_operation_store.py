"""Teste pentru registrul SQLite al operatiilor agentilor."""

import pytest

from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.storage.agent_operation_store import AgentOperationStore


@pytest.fixture
def store(tmp_path):
    database = Database(tmp_path / "operations.db")
    result = AgentOperationStore(database)
    result.initialize()
    return result


def test_reserve_operation(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )

    operation = store.get(operation_id)

    assert operation["operation_id"] == operation_id
    assert operation["task_id"] == "task123"
    assert operation["agent_role"] == "coder"
    assert operation["status"] == "reserved"


def test_unique_operation_ids(store):
    first = store.reserve("task1", "coder", "ses_coder123")
    second = store.reserve("task2", "tester", "ses_tester123")

    assert first != second


def test_reject_invalid_role(store):
    with pytest.raises(ValueError):
        store.reserve("task123", "admin", "ses_test123")


def test_reject_empty_task_id(store):
    with pytest.raises(ValueError):
        store.reserve(" ", "coder", "ses_test123")


def test_reject_empty_session_id(store):
    with pytest.raises(ValueError):
        store.reserve("task123", "coder", "")


def test_dispatch_only_once(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )

    assert store.mark_dispatching(operation_id) is True
    assert store.mark_dispatching(operation_id) is False
    assert store.get(operation_id)["status"] == "dispatching"


def test_mark_unknown_only_from_dispatching(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )

    assert store.mark_unknown(operation_id) is False
    assert store.mark_dispatching(operation_id) is True
    assert store.mark_unknown(operation_id) is True
    assert store.mark_unknown(operation_id) is False

    assert store.get(operation_id)["status"] == "unknown"


def test_missing_operation(store):
    assert store.get("nonexistent") is None
    assert store.mark_dispatching("nonexistent") is False
    assert store.mark_unknown("nonexistent") is False


def test_reject_duplicate_task_role(store):
    import sqlite3

    store.reserve("task123", "coder", "ses_coder123")

    with pytest.raises(sqlite3.IntegrityError):
        store.reserve("task123", "coder", "ses_coder123")


def test_allow_coder_and_tester_for_same_task(store):
    coder_id = store.reserve("task123", "coder", "ses_coder123")
    tester_id = store.reserve("task123", "tester", "ses_tester123")

    assert coder_id != tester_id
    assert store.get(coder_id)["agent_role"] == "coder"
    assert store.get(tester_id)["agent_role"] == "tester"


def test_save_user_message_id(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )
    assert store.mark_dispatching(operation_id)

    assert store.save_user_message_id(
        operation_id, "msg_user123"
    ) is True

    assert store.get(operation_id)["user_message_id"] == "msg_user123"


def test_prevent_user_message_id_overwrite(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )
    store.mark_dispatching(operation_id)

    assert store.save_user_message_id(operation_id, "msg_first")
    assert not store.save_user_message_id(operation_id, "msg_second")

    assert store.get(operation_id)["user_message_id"] == "msg_first"


def test_save_assistant_message_id(store):
    operation_id = store.reserve(
        "task123", "tester", "ses_tester123"
    )
    store.mark_dispatching(operation_id)
    store.save_user_message_id(operation_id, "msg_user123")

    assert store.save_assistant_message_id(
        operation_id, "msg_assistant123"
    ) is True

    assert store.get(operation_id)["assistant_message_id"] == (
        "msg_assistant123"
    )


def test_assistant_id_requires_user_id(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )
    store.mark_dispatching(operation_id)

    assert not store.save_assistant_message_id(
        operation_id, "msg_assistant123"
    )


def test_reject_message_ids_in_reserved_state(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )

    assert not store.save_user_message_id(
        operation_id, "msg_user123"
    )


def test_reject_invalid_message_ids(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )
    store.mark_dispatching(operation_id)

    with pytest.raises(ValueError):
        store.save_user_message_id(operation_id, "invalid")

    with pytest.raises(ValueError):
        store.save_assistant_message_id(operation_id, "invalid")


def test_mark_completed_success(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )

    assert store.mark_dispatching(operation_id)
    assert store.save_user_message_id(operation_id, "msg_user123")
    assert store.save_assistant_message_id(
        operation_id, "msg_assistant123"
    )

    assert store.mark_completed(operation_id) is True
    assert store.get(operation_id)["status"] == "completed"


def test_mark_completed_requires_both_ids(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )
    store.mark_dispatching(operation_id)

    assert store.mark_completed(operation_id) is False

    store.save_user_message_id(operation_id, "msg_user123")

    assert store.mark_completed(operation_id) is False
    assert store.get(operation_id)["status"] == "dispatching"


def test_mark_completed_from_unknown(store):
    operation_id = store.reserve(
        "task123", "tester", "ses_tester123"
    )
    store.mark_dispatching(operation_id)
    store.save_user_message_id(operation_id, "msg_user123")
    store.save_assistant_message_id(
        operation_id, "msg_assistant123"
    )

    store.mark_unknown(operation_id)

    assert store.mark_completed(operation_id) is True
    assert store.get(operation_id)["status"] == "completed"


def test_mark_completed_cannot_repeat(store):
    operation_id = store.reserve(
        "task123", "coder", "ses_coder123"
    )
    store.mark_dispatching(operation_id)
    store.save_user_message_id(operation_id, "msg_user123")
    store.save_assistant_message_id(
        operation_id, "msg_assistant123"
    )

    assert store.mark_completed(operation_id) is True
    assert store.mark_completed(operation_id) is False


def test_mark_completed_reject_invalid_operation(store):
    with pytest.raises(ValueError):
        store.mark_completed("")

    assert store.mark_completed("nonexistent") is False


def test_list_operations_empty(store):
    assert store.list_operations() == []


def test_list_operations_returns_saved_data(store):
    operation_id = store.reserve(
        "task_list", "coder", "ses_coder123"
    )

    operations = store.list_operations()

    assert len(operations) == 1
    assert operations[0]["operation_id"] == operation_id
    assert operations[0]["task_id"] == "task_list"
    assert operations[0]["status"] == "reserved"
    assert operations[0]["user_message_id"] is None


def test_list_operations_limit(store):
    for index in range(5):
        store.reserve(
            f"task_list_{index}",
            "coder",
            "ses_coder123",
        )

    assert len(store.list_operations(limit=2)) == 2
    assert len(store.list_operations(limit=5)) == 5


def test_list_operations_rejects_invalid_limit(store):
    for limit in (0, -1, 501, True, "10", 2.5):
        with pytest.raises(ValueError):
            store.list_operations(limit=limit)


def test_list_operations_sorted_by_date(store):
    first = store.reserve(
        "task_first", "coder", "ses_coder123"
    )
    second = store.reserve(
        "task_second", "tester", "ses_tester123"
    )

    operations = store.list_operations()

    assert len(operations) == 2

    dates_and_ids = [
        (item["created_at"], item["operation_id"])
        for item in operations
    ]

    assert dates_and_ids == sorted(
        dates_and_ids, reverse=True
    )

    assert {item["operation_id"] for item in operations} == {
        first, second
    }


def test_list_operations_is_read_only(store):
    operation_id = store.reserve(
        "task_readonly", "coder", "ses_coder123"
    )

    before = store.get(operation_id)
    operations = store.list_operations()
    after = store.get(operation_id)

    assert len(operations) == 1
    assert before == after
    assert after["status"] == "reserved"
