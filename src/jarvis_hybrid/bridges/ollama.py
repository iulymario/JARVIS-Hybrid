"""Local-only NDJSON transport. No response text is interpreted as a command."""
from dataclasses import dataclass
import json
import time

import requests

from jarvis_hybrid.core.cancellation import CancellationToken
from jarvis_hybrid.core.engine import EngineConfig, Mode


class ModelUnavailable(RuntimeError):
    pass


class IncompleteResponse(RuntimeError):
    pass


@dataclass(frozen=True)
class StreamResult:
    content: str
    thinking: str
    elapsed: float


class OllamaClient:
    def __init__(self, model=None, engine=None):
        self.engine = engine or EngineConfig()
        self.model = model or self.engine.fast_model

    def _session(self):
        session = requests.Session()
        session.trust_env = False
        return session

    def _request(self, session, method, route, **kwargs):
        response = session.request(
            method, self.engine.endpoint.rstrip("/") + route,
            timeout=(self.engine.connect_timeout, self.engine.read_timeout),
            allow_redirects=False, **kwargs,
        )
        try:
            if 300 <= response.status_code < 400:
                raise ValueError("Redirecționarea Ollama este refuzată.")
            response.raise_for_status()
        except Exception:
            response.close()
            raise
        return response

    def available(self, model, token=None):
        token = token or CancellationToken()
        token.check()
        with self._session() as session:
            with self._request(session, "GET", "/api/tags") as response:
                obj = response.json()
        token.check()
        if not isinstance(obj, dict) or not isinstance(obj.get("models"), list):
            raise ValueError("Lista de modele Ollama este invalidă.")
        names = {m.get("name") for m in obj["models"] if isinstance(m, dict)}
        if model not in names:
            raise ModelUnavailable(f"Model indisponibil: {model}. Instalează manual: ollama pull {model}")
        return True

    def _release_other_model(self, session, model, token):
        with self._request(session, "GET", "/api/ps") as response:
            obj = response.json()
        if not isinstance(obj, dict) or not isinstance(obj.get("models"), list):
            raise ValueError("Starea modelelor încărcate este invalidă.")
        managed = {self.engine.fast_model, self.engine.deep_model}
        for item in obj["models"]:
            token.check()
            name = item.get("name") if isinstance(item, dict) else None
            if not isinstance(name, str):
                raise ValueError("Model încărcat invalid.")
            if name == model:
                continue
            if name not in managed:
                raise RuntimeError(f"Alt model este încărcat: {name}. Eliberează-l manual înainte de a continua.")
            # Only the FAST/DEEP pair is managed here; never changes global settings.
            with self._request(session, "POST", "/api/generate",
                               json={"model": name, "keep_alive": 0, "stream": False}) as response:
                result = response.json()
                if not isinstance(result, dict) or result.get("done") is not True:
                    raise RuntimeError(f"Eliberarea modelului {name} nu a fost confirmată.")

    def stream(self, messages, model, mode, token, emit):
        started = time.monotonic()
        token.check()
        emit({"status": "Loading"})
        self.available(model, token)
        payload = {
            "model": model, "messages": messages, "stream": True,
            "keep_alive": self.engine.keep_alive,
            "options": {"num_ctx": self.engine.num_ctx,
                        "num_predict": (self.engine.deep_num_predict if Mode(mode) == Mode.DEEP
                                        else self.engine.num_predict),
                        "temperature": self.engine.temperature},
        }
        if Mode(mode) == Mode.DEEP:
            payload["think"] = True
        content, thinking = [], []
        done = False
        with self._session() as session:
            self._release_other_model(session, model, token)
            token.check()
            with self._request(session, "POST", "/api/chat", json=payload, stream=True) as response:
                # Decode each complete NDJSON record as UTF-8; never decode partial bytes.
                for line in response.iter_lines(chunk_size=1, decode_unicode=False):
                    token.check()
                    if time.monotonic() - started > self.engine.total_timeout:
                        raise TimeoutError("Durata maximă a generării a fost depășită.")
                    if not line:
                        continue
                    if len(line) > 1024 * 1024:
                        raise ValueError("Fragment Ollama prea mare.")
                    obj = json.loads(line)
                    if not isinstance(obj, dict):
                        raise ValueError("Fragment Ollama invalid.")
                    if obj.get("error"):
                        raise RuntimeError(f"Ollama: {obj['error']}")
                    returned_model = obj.get("model")
                    if returned_model is not None and returned_model != model:
                        raise ValueError("Ollama a returnat un model diferit de cel solicitat.")
                    message = obj.get("message", {})
                    if not isinstance(message, dict):
                        raise ValueError("Mesaj Ollama invalid.")
                    for key, buffer, status in (("thinking", thinking, "Thinking"),
                                                ("content", content, "Responding")):
                        fragment = message.get(key, "")
                        if not isinstance(fragment, str):
                            raise ValueError("Text Ollama invalid.")
                        if fragment:
                            buffer.append(fragment)
                            emit({"status": status, "channel": key, "text": fragment})
                    if obj.get("done") is True:
                        if obj.get("done_reason") == "length":
                            raise IncompleteResponse("Limita de generare a fost atinsă; răspunsul este incomplet.")
                        done = True
                        break
        token.check()
        if not done or not "".join(content).strip():
            raise IncompleteResponse("Fluxul s-a încheiat fără un răspuns complet.")
        return StreamResult("".join(content), "".join(thinking), time.monotonic() - started)

    def chat(self, messages):
        """Compatibility helper; production HUD uses stream with scoped events."""
        return self.stream(messages, self.model, Mode.FAST, CancellationToken(), lambda _: None).content
