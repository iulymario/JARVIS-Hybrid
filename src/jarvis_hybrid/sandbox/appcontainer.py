"""Per-run AppContainer profiles with zero capabilities.

* One unique profile per run (``JARVIS.TestSandbox.<32 hex>``); an existing
  profile with the same name is refused, never reused.
* A ledger file is written BEFORE the profile is created so that a crash
  between creation and deletion still leaves an identifiable record; stale
  cleanup only touches names that match the strict pattern AND have a ledger.
* No capability SIDs are ever granted (no internetClient, no
  privateNetworkClientServer, no loopback exemption, no library access).
"""
from __future__ import annotations

import ctypes
import re
from pathlib import Path
from uuid import uuid4

from jarvis_hybrid.sandbox import _winapi as w
from jarvis_hybrid.security.paths import reject_link_chain

PROFILE_PREFIX = "JARVIS.TestSandbox."
PROFILE_PATTERN = re.compile(r"JARVIS\.TestSandbox\.[0-9a-f]{32}")
LEDGER_SUFFIX = ".profile"


class AppContainerError(RuntimeError):
    """AppContainer profile could not be created, verified or deleted."""


class AppContainerProfile:
    """Owns one AppContainer profile and its SID until ``close()``."""

    def __init__(self, ledger_dir: Path):
        self.ledger_dir = Path(ledger_dir)
        self.name = PROFILE_PREFIX + uuid4().hex
        self.sid = w.PSID()
        self.sid_string: str | None = None
        self._ledger: Path | None = None
        self._created = False
        self._closed = False

    def create(self) -> "AppContainerProfile":
        if self._created or self._closed:
            raise AppContainerError("Profilul AppContainer nu poate fi reutilizat.")
        self.ledger_dir.mkdir(parents=True, exist_ok=True)
        reject_link_chain(self.ledger_dir, "Ledger AppContainer în reparse point.")
        self._ledger = self.ledger_dir / (self.name + LEDGER_SUFFIX)
        with self._ledger.open("x", encoding="utf-8") as handle:
            handle.write(self.name)
        hr = w.CreateAppContainerProfile(
            self.name, "JARVIS isolated test run", "JARVIS Faza 2.2B synthetic probes",
            None, 0, ctypes.byref(self.sid))
        if hr == w.HRESULT_ALREADY_EXISTS:
            # Never adopt a pre-existing profile: its ACL history is unknown.
            self._ledger.unlink(missing_ok=True)
            raise AppContainerError("Profil AppContainer existent refuzat (fără reutilizare).")
        try:
            w.check_hresult(hr, "CreateAppContainerProfile")
        except w.WinApiError as exc:
            self._ledger.unlink(missing_ok=True)
            raise AppContainerError(str(exc)) from exc
        self._created = True
        self.sid_string = w.sid_to_string(self.sid)
        return self

    def close(self) -> None:
        """Idempotent: free the SID, delete the profile, then drop the ledger."""
        if self._closed:
            return
        self._closed = True
        if self.sid:
            w.FreeSid(self.sid)
            self.sid = w.PSID()
        if self._created:
            hr = w.DeleteAppContainerProfile(self.name)
            if hr != 0:
                raise AppContainerError(
                    f"DeleteAppContainerProfile a eșuat (0x{hr & 0xFFFFFFFF:08X}); ledger păstrat.")
        if self._ledger is not None:
            self._ledger.unlink(missing_ok=True)

    def __enter__(self) -> "AppContainerProfile":
        return self.create()

    def __exit__(self, *exc_info) -> None:
        self.close()


def cleanup_stale_profiles(ledger_dir: Path) -> list[str]:
    """Delete profiles recorded in the ledger by a previous crashed run.

    Only strict ``JARVIS.TestSandbox.<hex>`` names with a ledger file are
    touched; nothing is enumerated from the registry or deleted by prefix.
    """
    ledger_dir = Path(ledger_dir)
    removed: list[str] = []
    if not ledger_dir.is_dir():
        return removed
    reject_link_chain(ledger_dir, "Ledger AppContainer în reparse point.")
    for entry in ledger_dir.iterdir():
        name = entry.name.removesuffix(LEDGER_SUFFIX)
        if not entry.name.endswith(LEDGER_SUFFIX) or not PROFILE_PATTERN.fullmatch(name):
            continue
        if entry.is_symlink() or not entry.is_file():
            continue
        hr = w.DeleteAppContainerProfile(name)
        # S_OK, or the profile is already gone (ERROR_FILE_NOT_FOUND / NOT_FOUND).
        if hr in (0, ctypes.c_long(0x80070002).value, ctypes.c_long(0x80070490).value):
            entry.unlink(missing_ok=True)
            removed.append(name)
    return removed

