"""Phase-one OpenCode integration: owned sessions, no agent filesystem tools.

Application policy is not OS isolation. Never enable edit/bash here without
implementing the isolation and exact-operation approvals in the roadmap.
"""
import hashlib
import json
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import requests

from jarvis_hybrid.core.cancellation import CancelledError
from jarvis_hybrid.security.gate import Action
from jarvis_hybrid.security.paths import reject_link_chain

DEMO_WORKSPACE = Path(r"C:\Users\Naum Roxana\Desktop\OpenCode_Test")
PERMISSIONS = {"read": "explicit-task-approval; tools disabled", "edit": "deny", "bash": "deny"}


class BridgeError(RuntimeError):
    pass


class SafeOpenCode:
    def __init__(self, password, gate, audit_path, workspace=DEMO_WORKSPACE,
                 timeout=5.0, task_timeout=120.0):
        if not password:
            raise ValueError("OPENCODE_TEST_PASSWORD lipsește.")
        if any(not math.isfinite(v) or not 0 < v <= 300 for v in (timeout, task_timeout)):
            raise ValueError("Timeout invalid.")
        self.workspace = Path(workspace)
        self._validate_workspace()
        self.gate, self.audit_path = gate, Path(audit_path)
        self.timeout, self.task_timeout = timeout, task_timeout
        self.http = requests.Session()
        self.http.trust_env = False
        self.http.auth = ("opencode", password)
        self.session_id = None
        self.run_id = None
        self.state = {"status": "NOT CHECKED", "session_id": None}

    def _validate_workspace(self):
        if self.workspace != DEMO_WORKSPACE or not self.workspace.is_dir():
            raise PermissionError("Workspace în afara allowlist OpenCode_Test.")
        # Symlinks, junctions and every other reparse point (mount points, cloud
        # placeholders) in the root chain are refused; lstat errors fail closed.
        reject_link_chain(self.workspace, "Reparse point refuzat.")
        if self.workspace.resolve(strict=True) != DEMO_WORKSPACE:
            raise PermissionError("Workspace redirecționat.")

    def _audit(self, event, **fields):
        # No prompts, model output, passwords, headers or server response bodies.
        record = {"time": datetime.now(timezone.utc).isoformat(), "event": event,
                  "run_id": self.run_id, "session_id": self.session_id, **fields}
        with self.audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()

    def _check(self, token):
        token.check()
        if self.gate.stopped.is_set():
            raise CancelledError("Emergency Stop activ.")
        self._validate_workspace()

    def _request(self, method, endpoint, payload=None):
        try:
            response = self.http.request(method, "http://127.0.0.1:4101" + endpoint,
                params={"directory": str(self.workspace)}, json=payload,
                timeout=self.timeout, allow_redirects=False)
            if not 200 <= response.status_code < 300:
                raise BridgeError(f"OpenCode HTTP {response.status_code}")
            return None if response.status_code == 204 else response.json()
        except (requests.RequestException, ValueError) as exc:
            raise BridgeError(f"OpenCode: {type(exc).__name__}") from None

    def connect(self, token):
        self._check(token)
        try:
            health = self._request("GET", "/global/health")
            if not isinstance(health, dict) or health.get("healthy") is not True or health.get("version") != "1.19.4":
                raise BridgeError("Serverul trebuie să fie OpenCode 1.19.4 healthy.")
            self._check(token)
            location = self._request("GET", "/path")
            if not isinstance(location, dict) or location.get("directory") != str(self.workspace):
                raise BridgeError("Directorul serverului nu corespunde allowlist.")
            self._check(token)
            self.state = {"status": "CONNECTED", "version": health["version"], "session_id": self.session_id}
            self._audit("connected")
            return dict(self.state)
        except Exception:
            self.state = {"status": "CONNECTION ERROR", "session_id": self.session_id}
            raise

    @staticmethod
    def _id(value):
        if not isinstance(value, str) or not re.fullmatch(r"ses_[A-Za-z0-9]+", value):
            raise BridgeError("ID sesiune invalid.")
        return value

    def _owned(self):
        sid = self._id(self.session_id)
        session = self._request("GET", f"/session/{sid}")
        if not isinstance(session, dict) or session.get("id") != sid or session.get("directory") != str(self.workspace):
            raise BridgeError("Sesiunea nu aparține workspace-ului autorizat.")
        return sid

    def status(self, token):
        try:
            self.connect(token)
            if self.session_id:
                sid = self._owned()
                statuses = self._request("GET", "/session/status")
                if not isinstance(statuses, dict):
                    raise BridgeError("Stare sesiune invalidă.")
                self.state.update(status="SESSION", server_status=statuses.get(sid, {"type": "idle"}))
            return dict(self.state)
        except Exception:
            self.state = {"status": "STATUS ERROR", "session_id": self.session_id}
            raise

    def cancel(self):
        """Only abort this bridge's session; allowed while Security Gate is stopped."""
        if self.session_id:
            sid = self._owned()
            result = self._request("POST", f"/session/{sid}/abort")
            if result is not True:
                raise BridgeError("Anularea nu a fost confirmată de server.")
            self.state["status"] = "CANCELLED"
            self._audit("abort_confirmed")

    def probe(self, token, confirm=None, capability="read"):
        self._check(token)
        self.run_id = uuid4().hex
        self._audit("requested", capability=capability)
        if capability != "read":
            self._audit("denied", capability=capability)
            raise PermissionError("Edit și bash sunt indisponibile în faza 1.")
        prompt = "Răspunde cu JARVIS_OPEN_CODE_OK. Nu folosi instrumente."
        action = Action("opencode.read", f"{self.workspace}\nModel: ollama/jarvis-coder-test\nTask fix: {prompt}\nInstrumente: toate blocate\nRun: {self.run_id}")
        try:
            self.gate.authorize(action, confirm)
            self._check(token)
        except Exception:
            self._audit("approval_denied")
            raise
        self._audit("approved", prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest())
        self.session_id = None
        try:
            self.connect(token)
            self._check(token)
            session = self._request("POST", "/session", {"title": "JARVIS probe " + self.run_id,
                "permission": [{"permission": "*", "pattern": "*", "action": "deny"}]})
            if not isinstance(session, dict):
                raise BridgeError("Răspuns sesiune invalid.")
            self.session_id = self._id(session.get("id"))
            self._owned()
            self._audit("session_created")
            self._check(token)
            tools = self._request("GET", "/experimental/tool/ids")
            if not isinstance(tools, list) or not tools or not all(isinstance(t, str) for t in tools):
                raise BridgeError("Lista instrumentelor este invalidă.")
            self._check(token)
            self._audit("dispatch")
            message_id = "msg_" + uuid4().hex
            self._request("POST", f"/session/{self.session_id}/prompt_async", {
                "messageID": message_id, "agent": "build",
                "model": {"providerID": "ollama", "modelID": "jarvis-coder-test"},
                "tools": {t: False for t in tools},
                "parts": [{"type": "text", "text": prompt}]})
            deadline = time.monotonic() + self.task_timeout
            self.state = {"status": "RUNNING", "session_id": self.session_id, "run_id": self.run_id}
            token.publish({"opencode": dict(self.state)})
            while True:
                self._check(token)
                if time.monotonic() >= deadline:
                    raise TimeoutError("Task OpenCode: deadline depășit.")
                messages = self._request("GET", f"/session/{self.session_id}/message")
                if not isinstance(messages, list):
                    raise BridgeError("Mesaje invalide.")
                for message in messages:
                    info = message.get("info", {})
                    if info.get("role") != "assistant" or info.get("parentID") != message_id:
                        continue
                    if info.get("sessionID") is not None and info.get("sessionID") != self.session_id:
                        raise BridgeError("Session ID nu corespunde.")
                    if info.get("error"):
                        raise BridgeError("Modelul OpenCode a raportat o eroare.")
                    if info.get("time", {}).get("completed"):
                        parts = message.get("parts", [])
                        if any(p.get("type") == "tool" for p in parts):
                            raise BridgeError("Răspunsul conține un instrument neașteptat.")
                        text = "\n".join(p.get("text", "") for p in parts if p.get("type") == "text")
                        if "JARVIS_OPEN_CODE_OK" not in text:
                            raise BridgeError("Răspunsul nu validează taskul de probă.")
                        self._check(token)
                        self.state["status"] = "COMPLETED"
                        self._audit("completed")
                        return dict(self.state)
                token.event.wait(.25)
        except Exception as exc:
            self.state = {"status": "CANCELLED" if isinstance(exc, CancelledError) else "TIMED OUT" if isinstance(exc, TimeoutError) else "ERROR", "session_id": self.session_id}
            try:
                self.cancel()
            except Exception:
                self.state["abort"] = "UNCONFIRMED"
            self.state["status"] = "CANCELLED" if isinstance(exc, CancelledError) else "TIMED OUT" if isinstance(exc, TimeoutError) else "ERROR"
            self._audit("failed", error_type=type(exc).__name__, abort=self.state.get("abort", "confirmed" if self.session_id else "no session ID"))
            raise
