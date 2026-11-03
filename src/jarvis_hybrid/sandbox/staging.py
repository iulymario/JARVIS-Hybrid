"""Isolated staging directories for one sandbox run.

Layout (``<root>/<run-id>/``), every directory with a PROTECTED DACL so nothing
is inherited from the user's Desktop/profile:

* ``runtime/`` - private copy of the Python runtime; AppContainer: read+execute.
* ``code/``    - approved files, SHA-256 verified before and after copy;
                 AppContainer: read+execute only.
* ``tmp/``     - the ONLY location the AppContainer may write.
* ``out/``     - stdout/stderr files; no AppContainer ACE (handles only).

A temporary directory is NOT isolation by itself: confidentiality comes from
the AppContainer token + these DACLs, which the live probes must demonstrate.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import re
import shutil
import stat
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from jarvis_hybrid.sandbox import _winapi as w
from jarvis_hybrid.security.paths import is_link_like, reject_link_chain

SAFE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,80}\.py")
SHA256 = re.compile(r"[0-9a-f]{64}")
DEFAULT_MAX_TMP_BYTES = 32 * 1024 * 1024
MAX_TMP_BYTES_UPPER = 128 * 1024 * 1024
READ_EXEC = w.FILE_GENERIC_READ | w.FILE_GENERIC_EXECUTE
READ_WRITE = READ_EXEC | w.FILE_GENERIC_WRITE | w.DELETE | w.FILE_DELETE_CHILD
INHERIT_ALL = w.OBJECT_INHERIT_ACE | w.CONTAINER_INHERIT_ACE
RUNTIME_FILES = ("python.exe", "python3.dll", f"python{sys.version_info[0]}{sys.version_info[1]}.dll",
                 "vcruntime140.dll", "vcruntime140_1.dll")
RUNTIME_EXTENSIONS = ("_socket.pyd", "select.pyd", "unicodedata.pyd")
EXCLUDED_LIB_DIRS = frozenset({"site-packages", "test", "tests", "idlelib", "tkinter", "turtledemo",
                               "ensurepip", "__pycache__", "pydoc_data", "venv"})


class StagingError(RuntimeError):
    """Staging could not be prepared or verified; do not launch."""


# --------------------------------------------------------------------------- SIDs / ACLs
class _OwnedSid:
    """SID kept alive together with the buffer/allocation that backs it."""

    def __init__(self, pointer, keepalive=None, local_free=False):
        self.pointer, self._keepalive, self._local_free = pointer, keepalive, local_free

    def free(self):
        if self._local_free and self.pointer:
            w.LocalFree(self.pointer)
        self.pointer = None


def current_user_sid() -> _OwnedSid:
    token = w.HANDLE()
    w.check(w.OpenProcessToken(w.GetCurrentProcess(), w.TOKEN_QUERY, ctypes.byref(token)), "OpenProcessToken")
    try:
        buffer = w.token_information(token, w.TokenUser)
    finally:
        w.CloseHandle(token)
    user = w.SID_AND_ATTRIBUTES.from_buffer(buffer)
    return _OwnedSid(user.Sid, keepalive=buffer)


def well_known_sid(text: str) -> _OwnedSid:
    sid = w.PSID()
    w.check(w.ConvertStringSidToSidW(text, ctypes.byref(sid)), "ConvertStringSidToSidW")
    return _OwnedSid(sid, local_free=True)


def set_protected_dacl(path: Path, entries: list[tuple[object, int, int]]) -> None:
    """Replace the DACL of ``path`` with exactly ``entries`` (no inheritance from parents)."""
    array = (w.EXPLICIT_ACCESS_W * len(entries))()
    for slot, (sid, access, inheritance) in zip(array, entries):
        slot.grfAccessPermissions = access
        slot.grfAccessMode = w.SET_ACCESS
        slot.grfInheritance = inheritance
        slot.Trustee.TrusteeForm = w.TRUSTEE_IS_SID
        slot.Trustee.TrusteeType = w.TRUSTEE_IS_UNKNOWN
        slot.Trustee.ptstrName = sid
    acl = ctypes.c_void_p()
    w.check_status(w.SetEntriesInAclW(len(entries), array, None, ctypes.byref(acl)), "SetEntriesInAclW")
    try:
        status = w.SetNamedSecurityInfoW(
            str(path), w.SE_FILE_OBJECT,
            w.DACL_SECURITY_INFORMATION | w.PROTECTED_DACL_SECURITY_INFORMATION,
            None, None, acl, None)
        w.check_status(status, "SetNamedSecurityInfoW")
    finally:
        w.LocalFree(acl)


def verify_protected_dacl(path: Path) -> None:
    """Read back the security descriptor from Windows and require a protected DACL."""
    dacl = ctypes.c_void_p()
    sd = ctypes.c_void_p()
    status = w.GetNamedSecurityInfoW(
        str(path), w.SE_FILE_OBJECT, w.DACL_SECURITY_INFORMATION,
        None, None, ctypes.byref(dacl), None, ctypes.byref(sd))
    if status != 0 or not sd.value:
        raise StagingError(f"GetNamedSecurityInfoW a eșuat pentru {path.name} (Win32 {status}).")
    try:
        control = ctypes.wintypes.WORD(0)
        revision = w.DWORD(0)
        if not w.GetSecurityDescriptorControl(sd, ctypes.byref(control), ctypes.byref(revision)):
            raise StagingError(f"GetSecurityDescriptorControl a eșuat pentru {path.name}.")
        required = w.SE_DACL_PRESENT | w.SE_DACL_PROTECTED
        if (control.value & required) != required or not dacl.value:
            raise StagingError(f"DACL neprotejat sau invalid pe {path.name} (0x{control.value:04X}).")
    finally:
        w.LocalFree(sd)


# --------------------------------------------------------------------------- hashing / copy
def sha256_file(path: Path) -> str:
    path = Path(path)
    if is_link_like(path) or not stat.S_ISREG(path.lstat().st_mode):
        raise StagingError(f"Nu este fișier obișnuit: {path.name}")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verified_copy(source: Path, target: Path, expected: str | None = None) -> str:
    """Copy one regular file; SHA-256 must match before, after (source) and at the target."""
    reject_link_chain(source, "Sursa staging conține reparse points.")
    before = sha256_file(source)
    if expected is not None and before != expected:
        raise StagingError(f"SHA-256 diferit față de aprobare: {source.name}")
    with source.open("rb") as src, target.open("xb") as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
        dst.flush()
        os.fsync(dst.fileno())
    after_source, after_target = sha256_file(source), sha256_file(target)
    if not before == after_source == after_target:
        raise StagingError(f"Fișier modificat în timpul staging-ului: {source.name}")
    return before


# --------------------------------------------------------------------------- safe removal
def _on_rm_error(function, path, exc_info):
    os.chmod(path, stat.S_IWRITE)
    function(path)


def safe_remove_tree(path: Path) -> None:
    """Delete ``path`` without ever following symlinks/junctions/reparse points."""
    path = Path(path)
    if not os.path.lexists(path):
        return
    if is_link_like(path):
        os.rmdir(path) if path.is_dir() or path.is_junction() else os.unlink(path)
        return
    with os.scandir(path) as entries:
        children = list(entries)
    for entry in children:
        child = Path(entry.path)
        if is_link_like(child):
            # Remove the link object itself; never descend into its target.
            try:
                os.rmdir(child)
            except OSError:
                os.unlink(child)
        elif entry.is_dir(follow_symlinks=False):
            safe_remove_tree(child)
        else:
            try:
                os.unlink(child)
            except PermissionError:
                _on_rm_error(os.unlink, child, None)
    os.rmdir(path)


# --------------------------------------------------------------------------- runtime
def build_stdlib_zip(target: Path) -> None:
    """Zip the pure-Python stdlib (stored, no site-packages) for the private runtime."""
    lib = Path(sys.base_prefix) / "Lib"
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_STORED) as archive:
        for file in sorted(lib.rglob("*.py")):
            relative = file.relative_to(lib)
            if EXCLUDED_LIB_DIRS.intersection(relative.parts[:-1]):
                continue
            archive.write(file, relative.as_posix())


@dataclass(frozen=True, slots=True)
class RuntimeManifest:
    executable: Path
    hashes: dict


class StagingArea:
    """One run directory; ``close()`` removes it and is idempotent."""

    def __init__(self, root: Path, container_sid, *, max_tmp_bytes: int = DEFAULT_MAX_TMP_BYTES):
        if type(max_tmp_bytes) is not int or not (1 <= max_tmp_bytes <= MAX_TMP_BYTES_UPPER):
            raise ValueError("Limită de spațiu pe disc invalidă pentru tmp/.")
        self.root = Path(root)
        self.container_sid = container_sid
        self.max_tmp_bytes = max_tmp_bytes
        self.run_dir = self.root / uuid4().hex
        self.runtime = self.run_dir / "runtime"
        self.code = self.run_dir / "code"
        self.tmp = self.run_dir / "tmp"
        self.out = self.run_dir / "out"
        self.staged: dict[str, str] = {}
        self.runtime_hashes: dict[str, str] = {}
        self._sids: list[_OwnedSid] = []
        self._closed = False

    def create(self) -> "StagingArea":
        self.root.mkdir(parents=True, exist_ok=True)
        reject_link_chain(self.root, "Rădăcina staging conține reparse points.")
        self.run_dir.mkdir()
        try:
            for directory in (self.runtime, self.code, self.tmp, self.out):
                directory.mkdir()
            self._apply_acls()
        except Exception:
            self.close()
            raise
        return self

    def _apply_acls(self) -> None:
        user, system = current_user_sid(), well_known_sid("S-1-5-18")
        self._sids += [user, system]
        owner = [(user.pointer, w.GENERIC_ALL, INHERIT_ALL), (system.pointer, w.GENERIC_ALL, INHERIT_ALL)]
        set_protected_dacl(self.run_dir, owner)
        set_protected_dacl(self.out, owner)
        set_protected_dacl(self.runtime, owner + [(self.container_sid, READ_EXEC, INHERIT_ALL)])
        set_protected_dacl(self.code, owner + [(self.container_sid, READ_EXEC, INHERIT_ALL)])
        set_protected_dacl(self.tmp, owner + [(self.container_sid, READ_WRITE, INHERIT_ALL)])
        self.verify_acls()

    def verify_acls(self) -> None:
        """Verify that every staging directory still carries a protected DACL."""
        if not self.container_sid:
            raise StagingError("AppContainer SID lipsește pentru verificarea ACL.")
        for directory in (self.run_dir, self.runtime, self.code, self.tmp, self.out):
            reject_link_chain(directory, "Director staging în reparse point.")
            verify_protected_dacl(directory)

    def stage_files(self, files: dict[str, tuple[Path, str | None]]) -> dict[str, str]:
        """Copy approved files: ``{dest_name: (source, expected_sha256 | None)}``."""
        for name, (source, expected) in files.items():
            if not SAFE_NAME.fullmatch(name) or name in self.staged:
                raise StagingError(f"Nume staging invalid: {name!r}")
            if expected is not None and not SHA256.fullmatch(expected):
                raise StagingError("SHA-256 invalidă.")
            self.staged[name] = verified_copy(Path(source), self.code / name, expected)
        return dict(self.staged)

    def stage_approved_test(
        self,
        workspace: Path | str,
        test_file: str,
        command: str,
        expected_sha256: str,
    ) -> dict[str, str]:
        """Revalidează cererea și fișierul înainte de staging, apoi verifică SHA-256 după copiere."""
        from jarvis_hybrid.core.test_execution_policy import verify_test_file_fingerprint

        try:
            verified = verify_test_file_fingerprint(
                workspace, test_file, command, expected_sha256
            )
        except (ValueError, PermissionError) as exc:
            raise StagingError(f"Revalidarea înainte de staging a eșuat: {exc}") from exc

        source = Path(verified["workspace"]) / test_file
        staged = self.stage_files({test_file: (source, verified["sha256"])})
        self.verify_staged()
        return staged

    def verify_staged(self) -> None:
        """Re-hash staged files and runtime right before launch (detects post-staging tampering)."""
        reject_link_chain(self.code, "Directorul code/ conține reparse points.")
        present = {p.name for p in self.code.iterdir()}
        if present != set(self.staged):
            raise StagingError("Conținut neașteptat în code/.")
        for name, digest in self.staged.items():
            target = self.code / name
            if is_link_like(target) or target.lstat().st_nlink != 1:
                raise StagingError(f"Fișier staged invalid sau link neautorizat: {name}")
            if sha256_file(target) != digest:
                raise StagingError(f"Fișier staged modificat: {name}")
        if self.runtime_hashes:
            self.verify_runtime()

    def verify_runtime(self) -> None:
        """Verifică integritatea SHA-256 și absența fișierelor străine în runtime/."""
        if not self.runtime_hashes:
            return
        reject_link_chain(self.runtime, "Directorul runtime/ conține reparse points.")
        expected_top = {k for k in self.runtime_hashes if "/" not in k}
        expected_dlls = {k.split("/", 1)[1] for k in self.runtime_hashes if k.startswith("DLLs/")}
        present_top = set()
        for entry in self.runtime.iterdir():
            if is_link_like(entry):
                raise StagingError(f"Link neautorizat în runtime/: {entry.name}")
            if entry.is_dir():
                if entry.name != "DLLs":
                    raise StagingError(f"Director neașteptat în runtime/: {entry.name}")
            else:
                present_top.add(entry.name)
        if present_top != expected_top:
            raise StagingError("Conținut neașteptat în runtime/.")
        dll_dir = self.runtime / "DLLs"
        if expected_dlls:
            if not dll_dir.is_dir():
                raise StagingError("Directorul runtime/DLLs/ lipsește.")
            reject_link_chain(dll_dir, "Directorul runtime/DLLs/ conține reparse points.")
            present_dlls = {p.name for p in dll_dir.iterdir()}
            if present_dlls != expected_dlls:
                raise StagingError("Conținut neașteptat în runtime/DLLs/.")
        for rel_path, expected_digest in self.runtime_hashes.items():
            target = self.runtime / Path(rel_path)
            if is_link_like(target) or not target.is_file() or target.lstat().st_nlink != 1:
                raise StagingError(f"Fișier runtime invalid sau link neautorizat: {rel_path}")
            if sha256_file(target) != expected_digest:
                raise StagingError(f"Runtime modificat după instalare: {rel_path}")

    def measure_tmp_usage(self) -> int:
        """Calculează spațiul ocupat de tmp/ fără a urma symlinkuri sau reparse points."""
        reject_link_chain(self.tmp, "Directorul tmp/ conține reparse points.")
        total = 0
        stack = [self.tmp]
        while stack:
            current = stack.pop()
            with os.scandir(current) as entries:
                for entry in entries:
                    child = Path(entry.path)
                    if is_link_like(child) or entry.is_symlink():
                        raise StagingError(
                            f"Symlink sau reparse point neautorizat în tmp/: {child.name}"
                        )
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(child)
                    else:
                        info = entry.stat(follow_symlinks=False)
                        if not stat.S_ISREG(info.st_mode):
                            raise StagingError(f"Obiect neobișnuit în tmp/: {child.name}")
                        total += info.st_size
        return total

    def enforce_tmp_limit(self, max_bytes: int | None = None) -> int:
        """Verifică dacă tmp/ se încadrează în limita de spațiu pe disc."""
        limit = self.max_tmp_bytes if max_bytes is None else max_bytes
        used = self.measure_tmp_usage()
        if used > limit:
            raise StagingError(
                f"Limita de spațiu pe disc pentru tmp/ a fost depășită ({used} > {limit} bytes)."
            )
        return used

    def install_runtime(self, stdlib_zip: Path) -> Path:
        base = Path(sys.base_prefix)
        reject_link_chain(base, "Runtime Python în reparse point.")
        for name in RUNTIME_FILES:
            self.runtime_hashes[name] = verified_copy(base / name, self.runtime / name)
        (self.runtime / "DLLs").mkdir()
        for name in RUNTIME_EXTENSIONS:
            self.runtime_hashes[f"DLLs/{name}"] = verified_copy(
                base / "DLLs" / name, self.runtime / "DLLs" / name
            )
        zip_name = f"python{sys.version_info[0]}{sys.version_info[1]}.zip"
        self.runtime_hashes[zip_name] = verified_copy(Path(stdlib_zip), self.runtime / zip_name)
        # ._pth pins sys.path to stdlib zip, DLLs, and staged code only (no site, no user paths).
        pth_path = self.runtime / "python._pth"
        pth_path.write_text(
            f"{zip_name}\nDLLs\n..\\code\n",
            encoding="ascii",
        )
        self.runtime_hashes["python._pth"] = sha256_file(pth_path)
        self.verify_runtime()
        return self.runtime / "python.exe"

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            safe_remove_tree(self.run_dir)
            if os.path.lexists(self.run_dir):
                raise StagingError("Curățarea obligatorie a staging-ului a eșuat.")
        finally:
            for sid in self._sids:
                sid.free()
            self._sids.clear()

