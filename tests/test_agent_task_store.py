"""Teste SQLite pentru sarcinile agentilor JARVIS."""

import sqlite3

import pytest

from jarvis_hybrid.core.agent_tasks import AgentTask
from jarvis_hybrid.storage.agent_task_store import AgentTaskStore
from jarvis_hybrid.storage.database import Database


@pytest.fixture
def store(tmp_path):
    database = Database(tmp_path / "test.db")
    database.initialize()

    result = AgentTaskStore(database)
    result.initialize()
    return result


def test_save_and_get_task(store):
    task = AgentTask("Creeaza cod Python")
    store.save(task)

    recovered = store.get(task.task_id)

    assert recovered["task_id"] == task.task_id
    assert recovered["description"] == task.description
    assert recovered["status"] == "created"


def test_update_task_status(store):
    task = AgentTask("Testeaza cod")
    store.save(task)

    task.start_coding("ses_coder123")
    store.save(task)

    recovered = store.get(task.task_id)

    assert recovered["status"] == "coding"
    assert recovered["coder_session"] == "ses_coder123"


def test_save_completed_task(store):
    task = AgentTask("Verifica functia")
    task.start_coding("ses_coder123")
    task.start_testing("def add(a,b): return a+b", "ses_tester123")
    task.complete("Cod verificat")

    store.save(task)
    recovered = store.get(task.task_id)

    assert recovered["status"] == "completed"
    assert recovered["coder_result"] == "def add(a,b): return a+b"
    assert recovered["tester_report"] == "Cod verificat"


def test_save_failed_task(store):
    task = AgentTask("Sarcina esuata")
    task.start_coding("ses_coder123")
    task.fail()

    store.save(task, error_message="Coder offline")

    recovered = store.get(task.task_id)

    assert recovered["status"] == "failed"
    assert recovered["error_message"] == "Coder offline"


def test_missing_task_returns_none(store):
    assert store.get("task_inexistent") is None


def test_list_tasks_and_limit(store):
    for index in range(3):
        store.save(AgentTask(f"Sarcina {index}"))

    assert len(store.list_tasks()) == 3
    assert len(store.list_tasks(limit=2)) == 2

    with pytest.raises(ValueError):
        store.list_tasks(limit=0)


def test_duplicate_task_id_updates_existing_record(store):
    task = AgentTask("Sarcina originala")
    store.save(task)

    task.start_coding("ses_coder123")
    store.save(task)

    records = store.list_tasks()

    assert len(records) == 1
    assert records[0]["task_id"] == task.task_id
    assert records[0]["status"] == "coding"


def test_separate_task_ids_create_separate_records(store):
    first = AgentTask("Prima sarcina")
    second = AgentTask("A doua sarcina")

    store.save(first)
    store.save(second)

    records = store.list_tasks()

    assert len(records) == 2
    assert {item["task_id"] for item in records} == {
        first.task_id,
        second.task_id,
    }
