import pytest

from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.storage.test_approval_store import TestApprovalStore as ApprovalStore


@pytest.fixture
def store(tmp_path):
    approval_store = ApprovalStore(
        Database(tmp_path / "approvals.db")
    )
    approval_store.initialize()
    return approval_store


@pytest.fixture
def request_data():
    return {
        "request_id": "a" * 32,
        "workspace": "C:/Example/OpenCode_Test",
        "test_file": "test_calculator.py",
        "command": (
            "python -m unittest discover "
            "-p test_calculator.py -v"
        ),
        "sha256": "b" * 64,
        "approved": False,
    }


def test_register_approval_request(store, request_data):
    assert store.register(request_data) is True

    saved = store.get(request_data["request_id"])

    assert saved is not None
    assert saved["status"] == "pending"
    assert saved["sha256"] == request_data["sha256"]


def test_expired_requests_cannot_approve_or_consume(store, request_data):
    store.register(request_data)
    with store.database.connect() as db:
        db.execute('UPDATE test_approvals SET expires_at=0')
    assert not store.approve(request_data['request_id'])
    with store.database.connect() as db:
        db.execute("UPDATE test_approvals SET status='approved'")
    assert not store.consume(request_data['request_id'])


def test_legacy_schema_migration_expires_existing_rows(tmp_path):
    database = Database(tmp_path / 'legacy.db')
    with database.connect() as db:
        db.execute('CREATE TABLE test_approvals (request_id TEXT PRIMARY KEY, status TEXT)')
        db.execute("INSERT INTO test_approvals VALUES ('old', 'approved')")
    registry = ApprovalStore(database)
    registry.initialize()
    registry.initialize()
    assert registry.get('old')['expires_at'] == 0
    assert not registry.consume('old')


def test_reject_duplicate_request(store, request_data):
    assert store.register(request_data) is True
    assert store.register(request_data) is False


def test_reject_consume_before_approval(store, request_data):
    store.register(request_data)

    assert store.consume(request_data["request_id"]) is False
    assert store.get(request_data["request_id"])["status"] == "pending"


def test_approve_request_once(store, request_data):
    store.register(request_data)

    assert store.approve(request_data["request_id"]) is True
    assert store.approve(request_data["request_id"]) is False

    assert store.get(request_data["request_id"])["status"] == "approved"


def test_consume_approval_once(store, request_data):
    store.register(request_data)
    store.approve(request_data["request_id"])

    assert store.consume(request_data["request_id"]) is True
    assert store.consume(request_data["request_id"]) is False

    assert store.get(request_data["request_id"])["status"] == "consumed"


def test_reject_invalid_request_id(store, request_data):
    request_data["request_id"] = "invalid"

    with pytest.raises(ValueError, match="Request ID"):
        store.register(request_data)


def test_reject_already_approved_request(store, request_data):
    request_data["approved"] = True

    with pytest.raises(ValueError, match="neaprobata"):
        store.register(request_data)


def test_approval_persists_after_reopening(tmp_path, request_data):
    path = tmp_path / "persistent_approvals.db"

    first = ApprovalStore(Database(path))
    first.initialize()
    assert first.register(request_data)
    assert first.approve(request_data["request_id"])

    second = ApprovalStore(Database(path))
    second.initialize()

    assert second.get(request_data["request_id"])["status"] == "approved"
    assert second.consume(request_data["request_id"]) is True

    third = ApprovalStore(Database(path))
    third.initialize()

    assert third.get(request_data["request_id"])["status"] == "consumed"
    assert third.consume(request_data["request_id"]) is False
