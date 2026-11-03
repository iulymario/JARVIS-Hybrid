from pathlib import Path

import pytest

from jarvis_hybrid.core import test_execution_policy as policy


@pytest.fixture
def authorized_workspace(tmp_path, monkeypatch):
    desktop = tmp_path / "Desktop"
    workspace = desktop / "OpenCode_Test"
    workspace.mkdir(parents=True)

    (workspace / "test_calculator.py").write_text(
        "import unittest\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return workspace


def test_authorized_request(authorized_workspace):
    result = policy.validate_test_request(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    assert result["authorized"] is True
    assert result["execution_performed"] is False


def test_reject_external_workspace(
    authorized_workspace, tmp_path
):
    external = tmp_path / "External"
    external.mkdir()

    with pytest.raises(ValueError, match="Workspace neautorizat"):
        policy.validate_test_request(
            external,
            "test_calculator.py",
            policy.ALLOWED_COMMAND,
        )


def test_reject_unknown_command(authorized_workspace):
    with pytest.raises(ValueError, match="Comanda"):
        policy.validate_test_request(
            authorized_workspace,
            "test_calculator.py",
            "python -c 'print(123)'",
        )


def test_reject_unknown_test_file(authorized_workspace):
    with pytest.raises(ValueError, match="Fisier de teste neautorizat"):
        policy.validate_test_request(
            authorized_workspace,
            "other_tests.py",
            policy.ALLOWED_COMMAND,
        )


def test_reject_missing_test_file(authorized_workspace):
    (authorized_workspace / "test_calculator.py").unlink()

    with pytest.raises(ValueError, match="nu exista"):
        policy.validate_test_request(
            authorized_workspace,
            "test_calculator.py",
            policy.ALLOWED_COMMAND,
        )


def test_reject_command_with_extra_arguments(authorized_workspace):
    with pytest.raises(ValueError, match="Comanda"):
        policy.validate_test_request(
            authorized_workspace,
            "test_calculator.py",
            policy.ALLOWED_COMMAND + " --extra",
        )


def test_authorized_request_does_not_execute(
    authorized_workspace, monkeypatch
):
    import subprocess

    def forbidden_execution(*args, **kwargs):
        raise AssertionError("Executia nu este permisa.")

    monkeypatch.setattr(subprocess, "run", forbidden_execution)
    monkeypatch.setattr(subprocess, "Popen", forbidden_execution)

    result = policy.validate_test_request(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    assert result["authorized"] is True
    assert result["execution_performed"] is False


def test_fingerprint_valid_file(authorized_workspace):
    result = policy.create_test_file_fingerprint(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    assert len(result["sha256"]) == 64
    assert result["execution_performed"] is False


def test_fingerprint_unchanged_file(authorized_workspace):
    original = policy.create_test_file_fingerprint(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    result = policy.verify_test_file_fingerprint(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
        original["sha256"],
    )

    assert result["integrity_verified"] is True
    assert result["execution_performed"] is False


def test_fingerprint_detects_modification(authorized_workspace):
    original = policy.create_test_file_fingerprint(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    target = authorized_workspace / "test_calculator.py"
    target.write_text(
        "import unittest\n# changed\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="modificat"):
        policy.verify_test_file_fingerprint(
            authorized_workspace,
            "test_calculator.py",
            policy.ALLOWED_COMMAND,
            original["sha256"],
        )


def test_fingerprint_rejects_invalid_digest(authorized_workspace):
    with pytest.raises(ValueError, match="SHA-256 invalida"):
        policy.verify_test_file_fingerprint(
            authorized_workspace,
            "test_calculator.py",
            policy.ALLOWED_COMMAND,
            "invalid",
        )


def test_fingerprint_rejects_unknown_command(authorized_workspace):
    with pytest.raises(ValueError, match="Comanda"):
        policy.create_test_file_fingerprint(
            authorized_workspace,
            "test_calculator.py",
            "python dangerous.py",
        )


def test_fingerprint_rejects_symlink(
    authorized_workspace, tmp_path
):
    target = authorized_workspace / "test_calculator.py"
    target.unlink()

    external = tmp_path / "external_tests.py"
    external.write_text(
        "import unittest\n",
        encoding="utf-8",
    )

    try:
        target.symlink_to(external)
    except (OSError, NotImplementedError):
        pytest.skip(
            "Crearea linkurilor simbolice nu este permisa pe acest sistem."
        )

    with pytest.raises(ValueError):
        policy.create_test_file_fingerprint(
            authorized_workspace,
            "test_calculator.py",
            policy.ALLOWED_COMMAND,
        )


def test_approval_request_initially_denied(authorized_workspace):
    request = policy.create_test_approval_request(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    assert request["approved"] is False
    assert request["execution_performed"] is False
    assert len(request["request_id"]) == 32
    assert len(request["sha256"]) == 64


def test_approval_accepts_explicit_confirmation(authorized_workspace):
    request = policy.create_test_approval_request(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    result = policy.approve_test_request(
        request,
        "APROB EXECUTIA TESTELOR",
        request["request_id"],
    )

    assert result["approved"] is True
    assert result["integrity_verified"] is True
    assert result["execution_performed"] is False


def test_approval_rejects_wrong_confirmation(authorized_workspace):
    request = policy.create_test_approval_request(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    with pytest.raises(ValueError, match="Confirmare"):
        policy.approve_test_request(
            request,
            "DA",
            request["request_id"],
        )


def test_approval_rejects_wrong_request_id(authorized_workspace):
    request = policy.create_test_approval_request(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    with pytest.raises(ValueError, match="Request ID"):
        policy.approve_test_request(
            request,
            "APROB EXECUTIA TESTELOR",
            "incorrect_request_id",
        )


def test_approval_rejects_changed_file(authorized_workspace):
    request = policy.create_test_approval_request(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    target = authorized_workspace / "test_calculator.py"
    target.write_text(
        "import unittest\n# modificat\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="modificat"):
        policy.approve_test_request(
            request,
            "APROB EXECUTIA TESTELOR",
            request["request_id"],
        )


def test_approval_does_not_execute_code(
    authorized_workspace, monkeypatch
):
    import subprocess

    def forbidden_execution(*args, **kwargs):
        raise AssertionError("Executia nu este permisa.")

    monkeypatch.setattr(subprocess, "run", forbidden_execution)
    monkeypatch.setattr(subprocess, "Popen", forbidden_execution)

    request = policy.create_test_approval_request(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    result = policy.approve_test_request(
        request,
        "APROB EXECUTIA TESTELOR",
        request["request_id"],
    )

    assert result["approved"] is True
    assert result["execution_performed"] is False


@pytest.fixture
def registered_approval(authorized_workspace, tmp_path):
    from jarvis_hybrid.storage.database import Database
    from jarvis_hybrid.storage.test_approval_store import (
        TestApprovalStore as ApprovalStore,
    )

    store = ApprovalStore(
        Database(tmp_path / "registered_approvals.db")
    )
    store.initialize()

    request = policy.create_test_approval_request(
        authorized_workspace,
        "test_calculator.py",
        policy.ALLOWED_COMMAND,
    )

    assert store.register(request)
    return store, request


def test_registered_approval_success(registered_approval):
    store, request = registered_approval

    result = policy.approve_registered_test_request(
        store,
        request,
        "APROB EXECUTIA TESTELOR",
        request["request_id"],
    )

    assert result["registered"] is True
    assert result["status"] == "approved"
    assert result["execution_performed"] is False
    assert store.get(request["request_id"])["status"] == "approved"


def test_registered_approval_rejects_changed_command(registered_approval):
    store, request = registered_approval
    changed = dict(request)
    changed["command"] = "python dangerous.py"

    with pytest.raises(ValueError, match="nu corespund"):
        policy.approve_registered_test_request(
            store, changed,
            "APROB EXECUTIA TESTELOR",
            request["request_id"],
        )

    assert store.get(request["request_id"])["status"] == "pending"


def test_registered_approval_rejects_changed_file(registered_approval):
    store, request = registered_approval
    changed = dict(request)
    changed["test_file"] = "other_tests.py"

    with pytest.raises(ValueError, match="nu corespund"):
        policy.approve_registered_test_request(
            store, changed,
            "APROB EXECUTIA TESTELOR",
            request["request_id"],
        )

    assert store.get(request["request_id"])["status"] == "pending"


def test_registered_approval_rejects_wrong_confirmation(registered_approval):
    store, request = registered_approval

    with pytest.raises(ValueError, match="Confirmare"):
        policy.approve_registered_test_request(
            store, request, "DA", request["request_id"],
        )

    assert store.get(request["request_id"])["status"] == "pending"


def test_registered_approval_rejects_wrong_request_id(registered_approval):
    store, request = registered_approval

    with pytest.raises(ValueError, match="Request ID"):
        policy.approve_registered_test_request(
            store, request,
            "APROB EXECUTIA TESTELOR",
            "b" * 32,
        )

    assert store.get(request["request_id"])["status"] == "pending"


def test_registered_approval_rejects_repeated_approval(registered_approval):
    store, request = registered_approval

    policy.approve_registered_test_request(
        store, request,
        "APROB EXECUTIA TESTELOR",
        request["request_id"],
    )

    with pytest.raises(ValueError, match="pending"):
        policy.approve_registered_test_request(
            store, request,
            "APROB EXECUTIA TESTELOR",
            request["request_id"],
        )

    assert store.get(request["request_id"])["status"] == "approved"


def test_registered_approval_rejects_modified_content(
    registered_approval, authorized_workspace
):
    store, request = registered_approval

    (authorized_workspace / "test_calculator.py").write_text(
        "import unittest\n# changed\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="modificat"):
        policy.approve_registered_test_request(
            store, request,
            "APROB EXECUTIA TESTELOR",
            request["request_id"],
        )

    assert store.get(request["request_id"])["status"] == "pending"


@pytest.fixture
def approved_registered_request(registered_approval):
    store, request = registered_approval

    approved = policy.approve_registered_test_request(
        store,
        request,
        "APROB EXECUTIA TESTELOR",
        request["request_id"],
    )

    return store, approved


def test_consume_registered_approval_success(
    approved_registered_request,
):
    store, approved = approved_registered_request

    result = policy.consume_registered_test_approval(
        store, approved
    )

    assert result["status"] == "consumed"
    assert result["execution_performed"] is False
    assert store.get(approved["request_id"])["status"] == "consumed"


def test_consume_registered_approval_rejects_reuse(
    approved_registered_request,
):
    store, approved = approved_registered_request

    policy.consume_registered_test_approval(store, approved)

    with pytest.raises(ValueError, match="disponibila"):
        policy.consume_registered_test_approval(store, approved)

    assert store.get(approved["request_id"])["status"] == "consumed"


def test_consume_registered_approval_rejects_unapproved(
    registered_approval,
):
    store, request = registered_approval

    with pytest.raises(ValueError, match="nu este aprobata"):
        policy.consume_registered_test_approval(store, request)

    assert store.get(request["request_id"])["status"] == "pending"


def test_consume_registered_approval_rejects_changed_command(
    approved_registered_request,
):
    store, approved = approved_registered_request

    changed = dict(approved)
    changed["command"] = "python dangerous.py"

    with pytest.raises(ValueError, match="nu corespunde"):
        policy.consume_registered_test_approval(store, changed)

    assert store.get(approved["request_id"])["status"] == "approved"


def test_consume_registered_approval_rejects_changed_file(
    approved_registered_request, authorized_workspace,
):
    store, approved = approved_registered_request

    (authorized_workspace / "test_calculator.py").write_text(
        "import unittest\n# changed after approval\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="modificat"):
        policy.consume_registered_test_approval(store, approved)

    assert store.get(approved["request_id"])["status"] == "approved"


def test_consume_registered_approval_rejects_missing_registration(
    approved_registered_request,
):
    store, approved = approved_registered_request

    changed = dict(approved)
    changed["registered"] = False

    with pytest.raises(ValueError, match="nu este inregistrata"):
        policy.consume_registered_test_approval(store, changed)

    assert store.get(approved["request_id"])["status"] == "approved"


def test_consume_registered_approval_does_not_execute(
    approved_registered_request, monkeypatch,
):
    import subprocess

    def forbidden_execution(*args, **kwargs):
        raise AssertionError("Executia nu este permisa.")

    monkeypatch.setattr(subprocess, "run", forbidden_execution)
    monkeypatch.setattr(subprocess, "Popen", forbidden_execution)

    store, approved = approved_registered_request

    result = policy.consume_registered_test_approval(
        store, approved
    )

    assert result["status"] == "consumed"
    assert result["execution_performed"] is False


def test_windows_stat_vs_fstat_ctime_divergence_regression(authorized_workspace):
    """Regresie Windows 11 / Python 3.14: Path.stat() expune CreationTime in
    st_ctime_ns, iar os.fstat() expune ChangeTime in st_ctime_ns. Cand fisierul
    nu s-a modificat, dar st_ctime_ns difera intre stat() si fstat(), verificarea
    trebuie sa reuseasca daca st_birthtime_ns, st_mtime_ns, st_size, st_ino,
    st_dev si st_nlink sunt identice, iar st_ctime_ns este stabil in cadrul
    aceleiasi familii API.
    """
    from types import SimpleNamespace

    def make_stat(ctime_ns, mtime_ns=2000, birthtime_ns=1000, size=16):
        return SimpleNamespace(
            st_dev=11,
            st_ino=22,
            st_size=size,
            st_mtime_ns=mtime_ns,
            st_ctime_ns=ctime_ns,
            st_birthtime_ns=birthtime_ns,
            st_nlink=1,
        )

    before = make_stat(ctime_ns=1000)
    opened = make_stat(ctime_ns=1500)
    after = make_stat(ctime_ns=1500)
    current = make_stat(ctime_ns=1000)

    assert policy._identity_unchanged(before, opened, after, current) is True


def test_identity_unchanged_rejects_same_api_ctime_or_birthtime_change():
    from types import SimpleNamespace

    def make_stat(ctime_ns, mtime_ns=2000, birthtime_ns=1000, size=16):
        return SimpleNamespace(
            st_dev=11,
            st_ino=22,
            st_size=size,
            st_mtime_ns=mtime_ns,
            st_ctime_ns=ctime_ns,
            st_birthtime_ns=birthtime_ns,
            st_nlink=1,
        )

    # Modificare intre before.stat() si current.stat()
    assert (
        policy._identity_unchanged(
            make_stat(ctime_ns=1000),
            make_stat(ctime_ns=1500),
            make_stat(ctime_ns=1500),
            make_stat(ctime_ns=1001),
        )
        is False
    )
    # Modificare intre opened.fstat() si after.fstat()
    assert (
        policy._identity_unchanged(
            make_stat(ctime_ns=1000),
            make_stat(ctime_ns=1500),
            make_stat(ctime_ns=1501),
            make_stat(ctime_ns=1000),
        )
        is False
    )
    # Modificare st_birthtime_ns
    assert (
        policy._identity_unchanged(
            make_stat(ctime_ns=1000, birthtime_ns=1000),
            make_stat(ctime_ns=1500, birthtime_ns=9999),
            make_stat(ctime_ns=1500, birthtime_ns=9999),
            make_stat(ctime_ns=1000, birthtime_ns=1000),
        )
        is False
    )


def test_security_paths_detects_reparse_attribute(tmp_path, monkeypatch):
    import os
    from types import SimpleNamespace
    from jarvis_hybrid.security import paths as sec_paths

    target = tmp_path / "reparse_dir"
    target.mkdir()

    fake_stat = SimpleNamespace(
        st_mode=0o040755,
        st_file_attributes=sec_paths.REPARSE_POINT,
    )
    orig_lstat = Path.lstat
    monkeypatch.setattr(
        Path,
        "lstat",
        lambda self: fake_stat if self == target else orig_lstat(self),
    )

    assert sec_paths.is_link_like(target) is True
    with pytest.raises(PermissionError, match="Reparse point"):
        sec_paths.reject_link_chain(target, "Reparse point refuzat.")
