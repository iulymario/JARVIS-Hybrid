---
name: python-patterns
description: Python 3.14 idioms, PEP 8 standards, type hints, frozen dataclasses, protocols, and PySide6 concurrency patterns. Use when writing or refactoring Python code in JARVIS_Faza1.
metadata:
  origin: ECC-2.2.3
---

# Python 3.14 Development Patterns

Idiomatic Python 3.14 patterns and best practices adapted from ECC 2.2.3 for `JARVIS_Faza1`.

## When to Activate

- Writing new Python modules in `src/jarvis_hybrid/`
- Refactoring existing services, bridges, stores, or PySide6 UI components
- Designing clean type annotations, protocols, and immutable data models

## Core Principles

### 1. Modern Python 3.14 Type Annotations
Use built-in generic types (`list[str]`, `dict[str, Any]`, `tuple[int, ...]`) and union syntax (`X | None`):

```python
from __future__ import annotations
from collections.abc import Iterable, Sequence


def filter_allowed_commands(
    commands: Sequence[str],
    allowed: Iterable[str],
) -> list[str]:
    allowed_set = set(allowed)
    return [cmd for cmd in commands if cmd in allowed_set]
```

### 2. Immutability with Frozen Dataclasses
Prefer `@dataclass(frozen=True, slots=True)` for configuration, events, tasks, and security decisions. Use `dataclasses.replace()` to derive updated instances without in-place mutation:

```python
from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True)
class TaskRecord:
    task_id: str
    status: str
    retries: int = 0

    def with_status(self, new_status: str) -> TaskRecord:
        return replace(self, status=new_status)
```

### 3. Protocol-Based Decoupling
Use `typing.Protocol` to decouple core logic from concrete bridges (`OllamaEngine`, `OpenCodeBridge`) and facilitate lightweight test doubles without heavy mocking:

```python
from typing import Protocol


class TextGenerator(Protocol):
    def generate(self, prompt: str) -> str: ...
```

### 4. Context Managers & Resource Safety
- Always use `with` context managers for files, `sqlite3.connect(...)`, and `requests.Session()` streams.
- Use `pathlib.Path` for all filesystem operations and validate workspace paths through `src/jarvis_hybrid/security/paths.py`.

### 5. Generators for Streaming (Ollama NDJSON)
Yield chunks lazily when consuming streaming HTTP responses (`iter_lines()`) rather than buffering entire responses in memory.

### 6. PySide6 Concurrency & Signal Discipline
- Keep UI widgets (`MainWindow`, `CommandCenter`, `OperationsWidget`) strictly on the main Qt thread.
- Offload blocking HTTP calls (`requests`), file scanning, and `ProcessRunner` execution to worker threads (`QThread` / `QRunnable` or threaded workers) and communicate back via typed `Signal` emissions.

## Anti-Patterns to Avoid

- **Mutable default arguments**: Never write `def fn(items: list[str] = [])`; use `None` or `field(default_factory=list)`.
- **Bare `except:` or broad silent catches**: Catch specific exceptions (`OSError`, `ValueError`, `requests.RequestException`, `sqlite3.Error`).
- **String concatenation in loops**: Use `"".join(...)` or list accumulation.
- **Unvalidated tool commands**: Validate syntax using `.venv\Scripts\python.exe -m compileall -q src tests tools jarvis.py`.
