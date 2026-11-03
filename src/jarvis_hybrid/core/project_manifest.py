"""Manifest SHA-256 cu allowlist explicit pentru proiecte multifile (Faza 2.3A).

Acest modul implementează exclusiv structura și validarea manifestului;
nu execută cod și nu extinde executorul activ la fișiere arbitrare.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import hashlib
import hmac
import os
from pathlib import Path
import re
from uuid import uuid4

from jarvis_hybrid.core.test_execution_policy import (
    ALLOWED_COMMAND,
    ALLOWED_TEST_FILE,
    _identity_unchanged,
    _reject_links,
)
from jarvis_hybrid.security.paths import is_link_like

MAX_MANIFEST_FILE_BYTES = 1024 * 1024
MAX_MANIFEST_FILES = 64
SAFE_RELATIVE_PY_PATH = re.compile(
    r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}(?:/[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}){0,4}\.py$"
)
SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
FORBIDDEN_PACKAGE_TOKENS = frozenset({
    "pip", "pip3", "uv", "poetry", "pipenv", "conda", "easy_install", "ensurepip", "virtualenv",
})


@dataclass(frozen=True, slots=True)
class ManifestFileEntry:
    relative_path: str
    sha256: str
    size_bytes: int
    role: str = "module"  # "module" | "test"

    def __post_init__(self) -> None:
        if not isinstance(self.relative_path, str) or not SAFE_RELATIVE_PY_PATH.fullmatch(self.relative_path):
            raise ValueError(f"Cale relativă neautorizată în manifest: {self.relative_path!r}")
        if ".." in self.relative_path.split("/"):
            raise ValueError(f"Traversare de cale interzisă în manifest: {self.relative_path!r}")
        if not isinstance(self.sha256, str) or not SHA256_HEX.fullmatch(self.sha256):
            raise ValueError(f"SHA-256 invalidă pentru {self.relative_path!r}.")
        if type(self.size_bytes) is not int or not (0 <= self.size_bytes <= MAX_MANIFEST_FILE_BYTES):
            raise ValueError(f"Dimensiune invalidă pentru {self.relative_path!r}.")
        if self.role not in ("module", "test"):
            raise ValueError(f"Rol de fișier invalid în manifest: {self.role!r}")

    def to_dict(self) -> dict[str, object]:
        return {
            "relative_path": self.relative_path,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "role": self.role,
        }


@dataclass(frozen=True, slots=True)
class ProjectTestManifest:
    manifest_id: str
    workspace: str
    entry_test_file: str
    command: str
    files: tuple[ManifestFileEntry, ...]
    allowed_files: frozenset[str]
    manifest_sha256: str
    allow_original_dir_imports: bool = False
    allow_package_install: bool = False
    execution_performed: bool = False

    def __post_init__(self) -> None:
        if self.allow_original_dir_imports is not False:
            raise PermissionError("Importurile din directorul original al utilizatorului sunt interzise.")
        if self.allow_package_install is not False:
            raise PermissionError("Instalarea automată de pachete în sandbox este interzisă.")
        if self.execution_performed is not False:
            raise PermissionError("Manifestul nu autorizează și nu efectuează execuția.")
        if not isinstance(self.manifest_id, str) or not re.fullmatch(r"[0-9a-f]{32}", self.manifest_id):
            raise ValueError("Manifest ID invalid.")
        if not isinstance(self.manifest_sha256, str) or not SHA256_HEX.fullmatch(self.manifest_sha256):
            raise ValueError("Amprenta SHA-256 a manifestului este invalidă.")
        if self.command != ALLOWED_COMMAND:
            raise ValueError("Comanda de testare neautorizată în manifest.")
        if self.entry_test_file != ALLOWED_TEST_FILE:
            raise ValueError("Fișierul principal de test nu este în allowlist.")
        if not isinstance(self.allowed_files, frozenset) or not self.allowed_files:
            raise ValueError("Allowlist-ul de fișiere este gol sau invalid.")
        if self.entry_test_file not in self.allowed_files:
            raise ValueError("Fișierul principal de test lipsește din allowlist.")
        if not isinstance(self.files, tuple) or not (1 <= len(self.files) <= MAX_MANIFEST_FILES):
            raise ValueError("Lista de fișiere din manifest este invalidă.")

    def to_dict(self) -> dict[str, object]:
        return {
            "manifest_id": self.manifest_id,
            "workspace": self.workspace,
            "entry_test_file": self.entry_test_file,
            "command": self.command,
            "files": [f.to_dict() for f in self.files],
            "allowed_files": sorted(self.allowed_files),
            "manifest_sha256": self.manifest_sha256,
            "allow_original_dir_imports": False,
            "allow_package_install": False,
            "execution_performed": False,
        }


def _normalize_allowed_files(allowed_files: Iterable[str]) -> frozenset[str]:
    if isinstance(allowed_files, (str, bytes)) or not isinstance(allowed_files, Iterable):
        raise ValueError("Allowlist-ul de fișiere trebuie să fie o colecție de căi relative.")
    normalized: set[str] = set()
    for raw in allowed_files:
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError("Cale relativă goală în allowlist.")
        clean = raw.replace("\\", "/")
        if not SAFE_RELATIVE_PY_PATH.fullmatch(clean) or ".." in clean.split("/"):
            raise ValueError(f"Cale relativă neautorizată în allowlist: {raw!r}")
        normalized.add(clean)
    if not normalized or len(normalized) > MAX_MANIFEST_FILES:
        raise ValueError("Număr invalid de fișiere în allowlist.")
    return frozenset(normalized)


def _validate_command_and_workspace(workspace: Path | str, command: str, entry_test_file: str) -> Path:
    if not isinstance(command, str):
        raise ValueError("Comanda de testare invalidă.")
    tokens = {tok.lower().strip("\"'") for tok in command.split()}
    if tokens & FORBIDDEN_PACKAGE_TOKENS:
        raise ValueError("Instalarea de pachete sau comanda de pachete este neautorizată.")
    if command != ALLOWED_COMMAND:
        raise ValueError("Comanda de testare neautorizată.")
    if entry_test_file != ALLOWED_TEST_FILE:
        raise ValueError("Fișier de teste neautorizat.")

    expected_path = Path.home() / "Desktop" / "OpenCode_Test"
    _reject_links(expected_path)
    _reject_links(Path(workspace).absolute())
    expected_workspace = expected_path.resolve(strict=True)
    actual_workspace = Path(workspace).resolve(strict=True)
    if actual_workspace != expected_workspace:
        raise ValueError("Workspace neautorizat.")
    return actual_workspace


def _scan_workspace_files(actual_workspace: Path) -> set[str]:
    """Scanează recursiv workspace-ul fără a urma symlinkuri pentru refuzul implicit al fișierelor suplimentare."""
    discovered: set[str] = set()
    stack = [actual_workspace]
    while stack:
        current = stack.pop()
        _reject_links(current)
        with os.scandir(current) as entries:
            for entry in entries:
                child = Path(entry.path)
                if is_link_like(child) or entry.is_symlink():
                    raise ValueError(f"Link simbolic sau reparse point neautorizat: {child.name}")
                if entry.is_dir(follow_symlinks=False):
                    stack.append(child)
                else:
                    rel = child.relative_to(actual_workspace).as_posix()
                    discovered.add(rel)
    return discovered


def _fingerprint_one_file(actual_workspace: Path, rel_path: str, entry_test_file: str) -> ManifestFileEntry:
    target = actual_workspace / Path(rel_path)
    if not target.is_file():
        raise ValueError(f"Fișierul din allowlist nu există: {rel_path}")
    _reject_links(target)
    if target.is_symlink():
        raise ValueError(f"Link simbolic neautorizat: {rel_path}")
    resolved = target.resolve(strict=True)
    try:
        resolved.relative_to(actual_workspace)
    except ValueError as exc:
        raise ValueError(f"Fișierul este în afara workspace-ului: {rel_path}") from exc
    if target.stat().st_nlink != 1:
        raise ValueError(f"Fișierele cu hardlink nu sunt permise: {rel_path}")

    before = target.stat()
    with target.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError(f"Fișier înlocuit în timpul verificării: {rel_path}")
        data = stream.read(MAX_MANIFEST_FILE_BYTES + 1)
        after = os.fstat(stream.fileno())
    if len(data) > MAX_MANIFEST_FILE_BYTES:
        raise ValueError(f"Fișierul depășește 1 MiB: {rel_path}")
    _reject_links(target)
    current = target.stat()
    if not _identity_unchanged(before, opened, after, current):
        raise ValueError(f"Fișier modificat în timpul verificării: {rel_path}")

    digest = hashlib.sha256(data).hexdigest()
    role = "test" if rel_path == entry_test_file else "module"
    return ManifestFileEntry(
        relative_path=rel_path,
        sha256=digest,
        size_bytes=len(data),
        role=role,
    )


def _compute_manifest_sha256(
    workspace: str,
    entry_test_file: str,
    command: str,
    entries: tuple[ManifestFileEntry, ...],
) -> str:
    hasher = hashlib.sha256()
    hasher.update(f"workspace:{workspace}\0entry:{entry_test_file}\0cmd:{command}\0".encode("utf-8"))
    for item in entries:
        hasher.update(
            f"{item.relative_path}:{item.sha256}:{item.size_bytes}:{item.role}\0".encode("utf-8")
        )
    return hasher.hexdigest()


def create_project_manifest(
    workspace: Path | str,
    allowed_files: Iterable[str],
    *,
    entry_test_file: str = ALLOWED_TEST_FILE,
    command: str = ALLOWED_COMMAND,
) -> ProjectTestManifest:
    """Construiește și validează un manifest SHA-256 cu refuz implicit pentru fișiere suplimentare."""
    actual_workspace = _validate_command_and_workspace(workspace, command, entry_test_file)
    normalized_allowlist = _normalize_allowed_files(allowed_files)
    if entry_test_file not in normalized_allowlist:
        raise ValueError("Fișierul principal de test trebuie să fie inclus în allowlist.")

    present_files = _scan_workspace_files(actual_workspace)
    extra_files = sorted(present_files - normalized_allowlist)
    if extra_files:
        raise ValueError(
            f"Fișier suplimentar neautorizat în workspace (refuz implicit): {extra_files[0]}"
        )
    missing_files = sorted(normalized_allowlist - present_files)
    if missing_files:
        raise ValueError(f"Fișier din allowlist inexistent în workspace: {missing_files[0]}")

    entries = tuple(
        _fingerprint_one_file(actual_workspace, rel_path, entry_test_file)
        for rel_path in sorted(normalized_allowlist)
    )
    overall_sha256 = _compute_manifest_sha256(
        str(actual_workspace), entry_test_file, command, entries
    )
    return ProjectTestManifest(
        manifest_id=uuid4().hex,
        workspace=str(actual_workspace),
        entry_test_file=entry_test_file,
        command=command,
        files=entries,
        allowed_files=normalized_allowlist,
        manifest_sha256=overall_sha256,
        allow_original_dir_imports=False,
        allow_package_install=False,
        execution_performed=False,
    )


def verify_project_manifest(manifest: ProjectTestManifest) -> dict[str, object]:
    """Revalidează integral fiecare fișier și absența fișierelor suplimentare față de manifest."""
    if not isinstance(manifest, ProjectTestManifest):
        raise ValueError("Obiect manifest invalid.")
    if manifest.allow_original_dir_imports or manifest.allow_package_install or manifest.execution_performed:
        raise PermissionError("Flaguri de securitate invalide în manifest.")

    actual_workspace = _validate_command_and_workspace(
        manifest.workspace, manifest.command, manifest.entry_test_file
    )
    present_files = _scan_workspace_files(actual_workspace)
    extra_files = sorted(present_files - manifest.allowed_files)
    if extra_files:
        raise ValueError(
            f"Fișier suplimentar neautorizat în workspace (refuz implicit): {extra_files[0]}"
        )

    recorded_by_path = {entry.relative_path: entry for entry in manifest.files}
    if set(recorded_by_path.keys()) != set(manifest.allowed_files):
        raise ValueError("Intrările din manifest nu corespund cu allowlist-ul.")

    recomputed_entries: list[ManifestFileEntry] = []
    for rel_path in sorted(manifest.allowed_files):
        current_entry = _fingerprint_one_file(
            actual_workspace, rel_path, manifest.entry_test_file
        )
        expected_entry = recorded_by_path[rel_path]
        if (
            not hmac.compare_digest(current_entry.sha256, expected_entry.sha256)
            or current_entry.size_bytes != expected_entry.size_bytes
            or current_entry.role != expected_entry.role
        ):
            raise ValueError(f"Fișierul din manifest a fost modificat (SHA-256 diferit): {rel_path}")
        recomputed_entries.append(current_entry)

    recomputed_tuple = tuple(recomputed_entries)
    expected_overall = _compute_manifest_sha256(
        str(actual_workspace),
        manifest.entry_test_file,
        manifest.command,
        recomputed_tuple,
    )
    if not hmac.compare_digest(expected_overall, manifest.manifest_sha256):
        raise ValueError("Amprenta SHA-256 globală a manifestului nu corespunde.")

    return {
        "verified": True,
        "manifest_id": manifest.manifest_id,
        "manifest_sha256": manifest.manifest_sha256,
        "file_count": len(recomputed_tuple),
        "allow_original_dir_imports": False,
        "allow_package_install": False,
        "execution_performed": False,
    }

