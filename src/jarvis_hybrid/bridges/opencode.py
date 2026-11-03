"""Conexiune read-only intre JARVIS si serverul local OpenCode."""

from pathlib import Path

import requests
from requests.auth import HTTPBasicAuth

from jarvis_hybrid.security.paths import reject_link_chain


class OpenCodeBridgeError(RuntimeError):
    """Eroare de conectare sau de validare OpenCode."""


class OpenCodeBridge:
    def __init__(
        self,
        password: str,
        workspace: str | Path,
        base_url: str = "http://127.0.0.1:4101",
        timeout: float = 10.0,
    ):
        if not password:
            raise ValueError("Parola OpenCode este obligatorie.")

        if base_url.rstrip("/") != "http://127.0.0.1:4101":
            raise ValueError("Este permis doar serverul local OpenCode.")

        if timeout <= 0:
            raise ValueError("Timeout-ul trebuie sa fie pozitiv.")

        reject_link_chain(workspace, "Reparse point refuzat pentru workspace-ul OpenCode.")
        self.workspace = Path(workspace).resolve(strict=True)

        if not self.workspace.is_dir():
            raise ValueError("Workspace-ul trebuie sa fie un director.")

        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.auth = HTTPBasicAuth("opencode", password)
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.auth = self.auth

    def _http_get(self, url: str, **kwargs):
        if requests.get is not requests.api.get:
            return requests.get(url, **kwargs)
        return self.session.get(url, **kwargs)

    def _http_post(self, url: str, **kwargs):
        if requests.post is not requests.api.post:
            return requests.post(url, **kwargs)
        return self.session.post(url, **kwargs)

    def _get(self, endpoint: str, params: dict | None = None):
        try:
            response = self._http_get(
                f"{self.base_url}{endpoint}",
                params=params,
                auth=self.auth,
                timeout=self.timeout,
                allow_redirects=False,
            )

            response.raise_for_status()
            return response.json()

        except (requests.RequestException, ValueError) as exc:
            raise OpenCodeBridgeError(
                f"Eroare API OpenCode: {type(exc).__name__}"
            ) from exc

    def health(self) -> dict:
        result = self._get("/global/health")

        if not isinstance(result, dict):
            raise OpenCodeBridgeError("Raspuns health invalid.")

        return result

    def verify_workspace(self) -> bool:
        result = self._get("/path")

        if not isinstance(result, dict):
            raise OpenCodeBridgeError("Raspuns path invalid.")

        server_directory = result.get("directory")

        if not isinstance(server_directory, str) or not server_directory.strip():
            raise OpenCodeBridgeError("Lipseste directorul serverului.")

        try:
            reject_link_chain(self.workspace)
            reject_link_chain(server_directory)
            actual = Path(server_directory).resolve(strict=True)
        except (OSError, PermissionError, RuntimeError) as exc:
            raise OpenCodeBridgeError(
                "Workspace-ul OpenCode este inaccesibil sau contine reparse points."
            ) from exc

        if actual != self.workspace:
            raise OpenCodeBridgeError(
                "Workspace-ul OpenCode nu corespunde celui autorizat."
            )

        return True

    def agents(self) -> list:
        self.verify_workspace()
        result = self._get("/agent")

        if not isinstance(result, list):
            raise OpenCodeBridgeError("Lista de agenti este invalida.")

        return result

    def sessions(self) -> list:
        self.verify_workspace()

        result = self._get(
            "/session",
            params={"directory": str(self.workspace)},
        )

        if not isinstance(result, list):
            raise OpenCodeBridgeError("Lista de sesiuni este invalida.")

        return result

    def pending_permissions(self) -> list:
        """Citeste cererile de aprobare, fara a raspunde la ele."""
        self.verify_workspace()

        result = self._get("/permission")

        if not isinstance(result, list):
            raise OpenCodeBridgeError(
                "Lista cererilor de aprobare este invalida."
            )

        return result

    def create_session(self, title: str) -> dict:
        """Creeaza o sesiune, fara sa trimita instructiuni agentului."""
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Titlul sesiunii este obligatoriu.")

        self.verify_workspace()

        try:
            response = self._http_post(
                f"{self.base_url}/session",
                params={"directory": str(self.workspace)},
                json={"title": title.strip()},
                auth=self.auth,
                timeout=self.timeout,
                allow_redirects=False,
            )
            response.raise_for_status()
            result = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise OpenCodeBridgeError(
                f"Crearea sesiunii a esuat: {type(exc).__name__}"
            ) from exc

        if not isinstance(result, dict) or not isinstance(
            result.get("id"), str
        ):
            raise OpenCodeBridgeError("Raspunsul sesiunii este invalid.")

        return result

    def send_readonly_message(
        self,
        session_id: str,
        message: str,
    ) -> dict:
        """Trimite un mesaj agentului build, fara instrumente."""
        import re

        if not isinstance(session_id, str) or not re.fullmatch(
            r"ses_[A-Za-z0-9]+", session_id
        ):
            raise ValueError("ID-ul sesiunii este invalid.")

        if not isinstance(message, str) or not message.strip():
            raise ValueError("Mesajul nu poate fi gol.")

        self.verify_workspace()

        payload = {
            "agent": "build",
            "tools": {"*": False},
            "parts": [
                {
                    "type": "text",
                    "text": message.strip(),
                }
            ],
        }

        try:
            response = self._http_post(
                f"{self.base_url}/session/{session_id}/message",
                params={"directory": str(self.workspace)},
                json=payload,
                auth=self.auth,
                timeout=120,
                allow_redirects=False,
            )
            response.raise_for_status()
            result = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise OpenCodeBridgeError(
                f"Mesajul OpenCode a esuat: {type(exc).__name__}"
            ) from exc

        if not isinstance(result, dict) or not isinstance(
            result.get("parts"), list
        ):
            raise OpenCodeBridgeError("Raspunsul agentului este invalid.")

        return result

    def get_session_messages(self, session_id: str) -> list:
        """Citeste istoricul unei sesiuni OpenCode, fara executie."""
        import re

        if not isinstance(session_id, str) or not re.fullmatch(
            r"ses_[A-Za-z0-9]+", session_id
        ):
            raise ValueError("ID-ul sesiunii este invalid.")

        self.verify_workspace()

        result = self._get(
            f"/session/{session_id}/message",
            params={"directory": str(self.workspace)},
        )

        if not isinstance(result, list):
            raise OpenCodeBridgeError(
                "Istoricul sesiunii este invalid."
            )

        return result
