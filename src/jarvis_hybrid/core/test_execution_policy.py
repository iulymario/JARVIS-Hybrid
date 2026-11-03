"""Politica pentru pregatirea testelor controlate JARVIS.

Acest modul valideaza cereri. Nu executa programe.
"""

from pathlib import Path
import os

from jarvis_hybrid.security.paths import is_link_like


ALLOWED_TEST_FILE = "test_calculator.py"
ALLOWED_COMMAND = (
    "python -m unittest discover -p test_calculator.py -v"
)


def _reject_links(path):
    """Reject symlinks, junctions and other Windows reparse points before resolve."""
    for item in (path, *path.parents):
        if is_link_like(item):
            raise ValueError('Linkurile simbolice/reparse points nu sunt permise.')


def _stable_identity(info):
    """Fields that path-based stat() and handle-based fstat() report identically.

    On Windows (CPython 3.12+), os.stat(path) fills st_ctime with the creation
    time, while os.fstat(handle) fills it with the NTFS ChangeTime. They match only
    when creation and the last write fall in the same clock tick, so st_ctime_ns
    must never be compared across the two APIs. st_birthtime_ns is consistent for
    both and is included when the platform provides it.
    """
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink,
            getattr(info, 'st_birthtime_ns', None))


def _identity_unchanged(before, opened, after, current):
    """Detect replacement/modification without mixing incompatible ctime sources."""
    stable = {_stable_identity(item) for item in (before, opened, after, current)}
    # Same-API pairs: ctime is comparable (path/path and handle/handle).
    return (len(stable) == 1
            and before.st_ctime_ns == current.st_ctime_ns
            and opened.st_ctime_ns == after.st_ctime_ns)


def validate_test_request(workspace, test_file, command):
    """Valideaza o cerere de testare fara executare."""
    expected_path = Path.home() / "Desktop" / "OpenCode_Test"
    _reject_links(expected_path)
    _reject_links(Path(workspace).absolute())
    expected_workspace = expected_path.resolve(strict=True)

    actual_workspace = Path(workspace).resolve(strict=True)

    if actual_workspace != expected_workspace:
        raise ValueError("Workspace neautorizat.")

    if test_file != ALLOWED_TEST_FILE:
        raise ValueError("Fisier de teste neautorizat.")

    target = actual_workspace / test_file

    if not target.is_file():
        raise ValueError("Fisierul de teste nu exista.")
    _reject_links(target)

    if target.is_symlink():
        raise ValueError("Linkurile simbolice nu sunt permise.")

    if target.resolve(strict=True).parent != actual_workspace:
        raise ValueError("Fisierul este in afara workspace-ului.")

    if command != ALLOWED_COMMAND:
        raise ValueError("Comanda de testare neautorizata.")

    if target.stat().st_nlink != 1:
        raise ValueError('Fișierele cu hardlink nu sunt permise.')

    return {
        "authorized": True,
        "workspace": str(actual_workspace),
        "test_file": test_file,
        "command": command,
        "execution_performed": False,
    }


def create_test_file_fingerprint(workspace, test_file, command):
    """Valideaza cererea si calculeaza amprenta fisierului."""
    import hashlib

    result = validate_test_request(
        workspace, test_file, command
    )

    target = Path(result["workspace"]) / test_file

    if target.is_symlink():
        raise ValueError("Link simbolic neautorizat.")

    # Bounded read and identity checks detect replacement during ordinary I/O.
    # This is a file snapshot check, NOT a sandbox or an atomic execution lease.
    before = target.stat()
    with target.open('rb') as stream:
        opened = os.fstat(stream.fileno())
        if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError('Fișier înlocuit în timpul verificării.')
        data = stream.read(1024 * 1024 + 1)
        after = os.fstat(stream.fileno())
    if len(data) > 1024 * 1024:
        raise ValueError('Fișierul de teste depășește 1 MiB.')
    _reject_links(target)
    current = target.stat()
    if not _identity_unchanged(before, opened, after, current):
        raise ValueError('Fișier modificat în timpul verificării.')
    digest = hashlib.sha256(data).hexdigest()

    return {
        **result,
        "sha256": digest,
    }


def verify_test_file_fingerprint(
    workspace, test_file, command, expected_sha256
):
    """Verifica daca fisierul s-a modificat dupa validare."""
    import hmac
    import re

    if not isinstance(expected_sha256, str) or not re.fullmatch(
        r"[a-fA-F0-9]{64}", expected_sha256
    ):
        raise ValueError("Amprenta SHA-256 invalida.")

    current = create_test_file_fingerprint(
        workspace, test_file, command
    )

    if not hmac.compare_digest(
        current["sha256"], expected_sha256.lower()
    ):
        raise ValueError(
            "Fisierul de teste a fost modificat."
        )

    return {
        **current,
        "integrity_verified": True,
        "execution_performed": False,
    }


def create_test_approval_request(workspace, test_file, command):
    """Pregateste o solicitare, fara a autoriza executia."""
    import uuid

    fingerprint = create_test_file_fingerprint(
        workspace, test_file, command
    )

    return {
        "request_id": uuid.uuid4().hex,
        "workspace": fingerprint["workspace"],
        "test_file": fingerprint["test_file"],
        "command": fingerprint["command"],
        "sha256": fingerprint["sha256"],
        "approved": False,
        "execution_performed": False,
    }


def approve_test_request(request, confirmation, expected_request_id):
    """Valideaza o confirmare explicita pentru o singura cerere."""
    import hmac

    if not isinstance(request, dict):
        raise ValueError("Cerere invalida.")

    if request.get("approved") is not False:
        raise ValueError("Cererea nu este in starea initiala.")

    request_id = request.get("request_id")

    if not isinstance(request_id, str) or not isinstance(
        expected_request_id, str
    ):
        raise ValueError("Request ID invalid.")

    if not hmac.compare_digest(request_id, expected_request_id):
        raise ValueError("Request ID nu corespunde.")

    if confirmation != "APROB EXECUTIA TESTELOR":
        raise ValueError("Confirmare explicita lipsa.")

    verified = verify_test_file_fingerprint(
        request["workspace"],
        request["test_file"],
        request["command"],
        request["sha256"],
    )

    return {
        **request,
        "approved": True,
        "integrity_verified": verified["integrity_verified"],
        "execution_performed": False,
    }


def approve_registered_test_request(
    store, request, confirmation, expected_request_id
):
    """Valideaza cererea inainte de aprobarea din SQLite."""
    import hmac

    if not isinstance(request, dict):
        raise ValueError("Cerere invalida.")

    request_id = request.get("request_id")

    if not isinstance(request_id, str):
        raise ValueError("Request ID invalid.")

    saved = store.get(request_id)

    if saved is None:
        raise ValueError("Cererea nu este inregistrata.")

    if saved["status"] != "pending":
        raise ValueError("Cererea nu mai este pending.")

    fields = (
        "workspace",
        "test_file",
        "command",
        "sha256",
    )

    for field in fields:
        current = request.get(field)
        recorded = saved.get(field)

        if not isinstance(current, str) or not isinstance(
            recorded, str
        ):
            raise ValueError("Datele cererii sunt invalide.")

        if not hmac.compare_digest(current, recorded):
            raise ValueError(
                f"Datele cererii nu corespund: {field}"
            )

    approved = approve_test_request(
        request,
        confirmation,
        expected_request_id,
    )

    if not approved["integrity_verified"]:
        raise ValueError("Integritatea nu este confirmata.")

    if not store.approve(request_id):
        raise RuntimeError(
            "Tranzitia pending -> approved a fost respinsa."
        )

    return {
        **approved,
        "registered": True,
        "status": "approved",
        "execution_performed": False,
    }


def consume_registered_test_approval(store, approved_request):
    """Consuma o aprobare verificata, fara executarea testelor."""
    import hmac

    if not isinstance(approved_request, dict):
        raise ValueError("Aprobare invalida.")

    if approved_request.get("approved") is not True:
        raise ValueError("Cererea nu este aprobata.")

    if approved_request.get("integrity_verified") is not True:
        raise ValueError("Integritatea nu este confirmata.")

    if approved_request.get("registered") is not True:
        raise ValueError("Cererea nu este inregistrata.")

    request_id = approved_request.get("request_id")

    if not isinstance(request_id, str):
        raise ValueError("Request ID invalid.")

    saved = store.get(request_id)

    if saved is None or saved["status"] != "approved":
        raise ValueError("Aprobarea nu este disponibila.")

    for field in ("workspace", "test_file", "command", "sha256"):
        current = approved_request.get(field)
        recorded = saved.get(field)

        if not isinstance(current, str) or not isinstance(
            recorded, str
        ):
            raise ValueError("Date de aprobare invalide.")

        if not hmac.compare_digest(current, recorded):
            raise ValueError(
                f"Aprobarea nu corespunde: {field}"
            )

    verify_test_file_fingerprint(
        saved["workspace"],
        saved["test_file"],
        saved["command"],
        saved["sha256"],
    )

    if not store.consume(request_id):
        raise RuntimeError(
            "Aprobarea a fost deja consumata sau modificata."
        )

    return {
        "request_id": request_id,
        "status": "consumed",
        "execution_performed": False,
    }
