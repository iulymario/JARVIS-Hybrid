"""Validated configuration; legacy data locations remain the default."""

import json
import os
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from jarvis_hybrid.core.engine import EngineConfig
from jarvis_hybrid.security.paths import is_link_like, reject_link_chain

CYAN = "#00D9FF"
GOLD = "#FFC83D"
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
SYSTEM = (
    "Ești JARVIS, un asistent AI local în Windows 11. Răspunzi concis în limba română. "
    "Nu pretinde că ai executat acțiuni pe calculator. Comenzile PC sunt executate "
    "numai de aplicație, separat de conversația AI. Nu ai acces autonom la terminal."
)


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    model: str = "qwen2.5:7b-instruct"
    engine: EngineConfig = field(default_factory=EngineConfig)

    def __post_init__(self):
        object.__setattr__(self, "data_dir", Path(self.data_dir).expanduser().resolve())
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("JARVIS_MODEL trebuie să fie un nume nevid.")
        if self.model != self.engine.fast_model:
            object.__setattr__(self, "engine", replace(self.engine, fast_model=self.model))

    @property
    def database(self):
        return self.data_dir / "jarvis_memory.sqlite3"

    @property
    def project_config(self):
        return self.data_dir / "jarvis_settings.json"

    @classmethod
    def from_env(cls, data_dir=None):
        root = Path(__file__).resolve().parents[2]
        directory = Path(data_dir or root)
        engine = EngineConfig.load(directory / "jarvis_ai.toml")
        model = os.environ.get("JARVIS_MODEL", engine.fast_model)
        return cls(directory, model, engine)


def load_project(config: Path):
    try:
        config = Path(config)
        if not config.exists() or is_link_like(config):
            return None
        data = json.loads(config.read_text(encoding="utf-8"))
        value = data.get("project") if isinstance(data, dict) else None
        if not isinstance(value, str) or not value.strip():
            return None
        path = Path(value).expanduser()
        if not path.is_absolute():
            return None
        reject_link_chain(path)
        path = path.resolve(strict=True)
        return path if path.is_dir() else None
    except (OSError, ValueError, TypeError, RuntimeError):
        return None


def save_project(config: Path, project: Path):
    config = Path(config)
    project = Path(project)
    reject_link_chain(project, "Proiectul nu poate conține linkuri simbolice sau reparse points.")
    project = project.resolve(strict=True)
    if not project.is_dir():
        raise ValueError("Proiectul trebuie să fie un director.")
    reject_link_chain(config.parent, "Directorul de configurare nu poate conține reparse points.")
    if config.exists() and is_link_like(config):
        raise PermissionError("Fișierul de configurare nu poate fi link sau reparse point.")
    # Preserve unknown configuration fields; never overwrite malformed existing data.
    data = json.loads(config.read_text(encoding="utf-8")) if config.exists() else {}
    if not isinstance(data, dict):
        raise ValueError("Configurația existentă nu este un obiect JSON.")
    data["project"] = str(project)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=config.parent,
            prefix=config.stem + ".",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary_path = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        temporary_path.replace(config)
    finally:
        if temporary_path is not None and temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError:
                pass
