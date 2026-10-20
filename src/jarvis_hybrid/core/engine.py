"""Immutable engine configuration and request identity."""
from dataclasses import dataclass
from enum import Enum
import math
from pathlib import Path
import tomllib
from urllib.parse import urlparse


class Mode(str, Enum):
    FAST = "FAST"
    DEEP = "DEEP"


@dataclass(frozen=True)
class EngineConfig:
    fast_model: str = "qwen2.5:7b-instruct"
    deep_model: str = "qwen3:4b"
    endpoint: str = "http://127.0.0.1:11434"
    keep_alive: str = "2m"
    num_ctx: int = 2048
    num_predict: int = 384
    deep_num_predict: int = 2048
    temperature: float = 0.4
    connect_timeout: float = 5
    read_timeout: float = 60
    total_timeout: float = 180
    history_messages: int = 12
    history_chars: int = 4000
    max_prompt_chars: int = 3000

    def __post_init__(self):
        url = urlparse(self.endpoint)
        if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1"}
                or url.username or url.password or url.path not in {"", "/"}
                or url.query or url.fragment):
            raise ValueError("Endpointul Ollama trebuie să fie HTTP pe IP loopback.")
        try:
            if not url.port or not 1 <= url.port <= 65535:
                raise ValueError("Port Ollama invalid.")
        except ValueError:
            raise ValueError("Port Ollama invalid.") from None
        for value in (self.fast_model, self.deep_model):
            if not isinstance(value, str) or not value.strip() or len(value) > 200 or any(c.isspace() for c in value):
                raise ValueError("Nume model invalid.")
        for name, lo, hi in (("num_ctx", 512, 8192), ("num_predict", 1, 4096),
                             ("deep_num_predict", 1, 4096),
                             ("history_messages", 1, 100), ("history_chars", 100, 24000),
                             ("max_prompt_chars", 1, 12000)):
            value = getattr(self, name)
            if type(value) is not int or not lo <= value <= hi:
                raise ValueError(f"Configurație invalidă: {name}")
        for name, hi in (("temperature", 2), ("connect_timeout", 60),
                         ("read_timeout", 300), ("total_timeout", 600)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"Configurație invalidă: {name}")
            if not (0 <= value <= hi if name == "temperature" else 0 < value <= hi):
                raise ValueError(f"Configurație invalidă: {name}")
        if self.max_prompt_chars > self.history_chars:
            raise ValueError("max_prompt_chars depășește history_chars.")
        if self.keep_alive not in {"0", "30s", "1m", "2m", "5m"}:
            raise ValueError("keep_alive permis: 0, 30s, 1m, 2m, 5m.")

    def model_for(self, mode):
        return self.fast_model if Mode(mode) == Mode.FAST else self.deep_model

    @classmethod
    def load(cls, path: Path):
        if not path.exists():
            return cls()
        obj = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        unknown = set(obj) - {"ai"}
        if unknown or not isinstance(obj.get("ai"), dict):
            raise ValueError("Configurația trebuie să conțină numai secțiunea [ai].")
        return cls(**obj["ai"])


@dataclass(frozen=True)
class ChatRequest:
    request_id: str
    revision: int
    account: str
    conversation: str
    mode: Mode
    model: str
    prompt: str
