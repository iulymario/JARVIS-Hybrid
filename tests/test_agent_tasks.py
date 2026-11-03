"""Teste pentru gestionarea sarcinilor agentilor JARVIS."""

import pytest

from jarvis_hybrid.core.agent_tasks import AgentTask, AgentTaskStatus


def test_new_task():
    task = AgentTask("Creeaza o functie Python")

    assert task.task_id
    assert task.status == AgentTaskStatus.CREATED
    assert task.coder_session is None
    assert task.tester_session is None


def test_unique_task_ids():
    first = AgentTask("Sarcina A")
    second = AgentTask("Sarcina B")

    assert first.task_id != second.task_id


def test_reject_empty_description():
    with pytest.raises(ValueError):
        AgentTask("   ")


def test_start_coding():
    task = AgentTask("Creeaza cod")
    task.start_coding("ses_coder123")

    assert task.status == AgentTaskStatus.CODING
    assert task.coder_session == "ses_coder123"


def test_start_testing():
    task = AgentTask("Testeaza cod")
    task.start_coding("ses_coder123")
    task.start_testing("def add(a, b): return a + b", "ses_tester123")

    assert task.status == AgentTaskStatus.TESTING
    assert task.tester_session == "ses_tester123"
    assert "def add" in task.coder_result


def test_complete_task():
    task = AgentTask("Verifica functia")
    task.start_coding("ses_coder123")
    task.start_testing("def add(a, b): return a + b", "ses_tester123")
    task.complete("Raport: codul este corect")

    assert task.status == AgentTaskStatus.COMPLETED
    assert task.tester_report == "Raport: codul este corect"


def test_reject_testing_before_coding():
    task = AgentTask("Sarcina")

    with pytest.raises(ValueError):
        task.start_testing("cod", "ses_tester123")


def test_reject_empty_coder_result():
    task = AgentTask("Sarcina")
    task.start_coding("ses_coder123")

    with pytest.raises(ValueError):
        task.start_testing("  ", "ses_tester123")


def test_reject_complete_before_testing():
    task = AgentTask("Sarcina")

    with pytest.raises(ValueError):
        task.complete("Raport")


def test_reject_empty_tester_report():
    task = AgentTask("Sarcina")
    task.start_coding("ses_coder123")
    task.start_testing("cod", "ses_tester123")

    with pytest.raises(ValueError):
        task.complete("   ")


def test_fail_task():
    task = AgentTask("Sarcina")
    task.fail()

    assert task.status == AgentTaskStatus.FAILED


def test_reject_fail_completed_task():
    task = AgentTask("Sarcina")
    task.start_coding("ses_coder123")
    task.start_testing("cod", "ses_tester123")
    task.complete("Raport")

    with pytest.raises(ValueError):
        task.fail()


def test_task_summary_created():
    task = AgentTask("Creeaza o functie")

    summary = task.summary()

    assert summary["task_id"] == task.task_id
    assert summary["description"] == "Creeaza o functie"
    assert summary["status"] == "created"
    assert summary["coder_session"] is None
    assert summary["tester_session"] is None
    assert summary["has_coder_result"] is False
    assert summary["has_tester_report"] is False


def test_task_summary_coding():
    task = AgentTask("Creeaza cod")
    task.start_coding("ses_coder123")

    summary = task.summary()

    assert summary["status"] == "coding"
    assert summary["coder_session"] == "ses_coder123"


def test_task_summary_completed():
    task = AgentTask("Testeaza cod")
    task.start_coding("ses_coder123")
    task.start_testing("def add(a,b): return a+b", "ses_tester123")
    task.complete("Toate verificarile au trecut")

    summary = task.summary()

    assert summary["status"] == "completed"
    assert summary["has_coder_result"] is True
    assert summary["has_tester_report"] is True
    assert summary["tester_session"] == "ses_tester123"


def test_task_summary_failed():
    task = AgentTask("Sarcina esuata")
    task.start_coding("ses_coder123")
    task.fail()

    summary = task.summary()

    assert summary["status"] == "failed"
    assert summary["coder_session"] == "ses_coder123"
    assert summary["has_tester_report"] is False


def test_task_explicitly_separates_ai_report_from_test_execution():
    task = AgentTask("Verifica separarea executiei")
    task.start_coding("ses_coder123")
    task.start_testing("def f(): return 1", "ses_tester123")
    task.complete("Raport static AI")

    summary = task.summary()
    assert task.tests_executed is False
    assert task.verified_test_result is None
    assert summary["tests_executed"] is False
    assert summary["has_verified_test_result"] is False
    assert summary["verification_mode"] == "ai_static_review_only"

    with pytest.raises(PermissionError, match="dezactivată"):
        AgentTask("Interzis", tests_executed=True)
