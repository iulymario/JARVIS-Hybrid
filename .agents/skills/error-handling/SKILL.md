---
name: error-handling
description: Patterns for robust Python 3.14 error handling across PySide6 UI, Ollama/OpenCode bridges, SQLite stores, and subprocess execution. Use when designing exceptions, retries, or failure recovery.
metadata:
  origin: ECC-2.2.3
---

# Error Handling Patterns (Python 3.14 / JARVIS_Faza1)

Consistent, fail-safe error handling patterns adapted from ECC 2.2.3 for `JARVIS_Faza1`.

## When to Activate

- Designing exception hierarchies or result objects for a module in `src/jarvis_hybrid/`
- Handling transient network or streaming errors in `OllamaEngine` or `OpenCodeBridge`
- Preventing unhandled exceptions in PySide6 worker threads or Qt slots
- Auditing `try/except` blocks for silent exception swallowing

## Core Principles

1. **Fail fast and explicitly at boundaries** — Validate inputs and paths before performing I/O or state transitions.
2. **Typed domain exceptions or structured Result objects** — Prefer explicit error types or frozen dataclasses with `ok: bool` and `error: str | None`.
3. **User messages != internal tracebacks** — Surface clear, actionable status messages in the PySide6 UI (`MainWindow` / `CommandCenter`) while preserving detailed error context in logs/operation stores.
4. **Never swallow exceptions silently** — Every `except` block must catch specific exception types and either handle, log, or re-raise with `raise ... from exc`.
5. **Fail closed on security checks** — Any ambiguity in `SecurityGate` or path resolution (`reject_link_chain`) must raise `PermissionError` or `ValueError`.

## Python 3.14 Patterns

### 1. Custom Exception Hierarchy & Chaining

```python
class JarvisError(Exception):
    """Base exception for JARVIS domain errors."""


class BridgeConnectionError(JarvisError):
    """Raised when local Ollama or OpenCode bridge communication fails."""


def parse_bridge_payload(raw: str) -> dict[str, object]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise BridgeConnectionError("Invalid JSON payload from local bridge") from exc
    if not isinstance(data, dict):
        raise BridgeConnectionError("Expected JSON object payload")
    return data
```

### 2. Frozen Result Pattern (No-Throw Boundary)

For service boundaries where failures are expected operational outcomes (e.g., process runner, health checks):

```python
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class OperationResult:
    ok: bool
    output: str = ""
    error: str | None = None
```

### 3. Bounded Retry for Transient Local Bridge Calls

Only retry transient network/timeout errors (`requests.Timeout`, `requests.ConnectionError`), never validation or `PermissionError` failures:

```python
import time
from collections.abc import Callable
from typing import TypeVar
import requests

T = TypeVar("T")


def call_with_retry(
    fn: Callable[[], T],
    *,
    max_attempts: int = 3,
    base_delay_s: float = 0.25,
) -> T:
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except (requests.Timeout, requests.ConnectionError):
            if attempt == max_attempts:
                raise
            time.sleep(base_delay_s * (2 ** (attempt - 1)))
    raise RuntimeError("Unreachable")
```

### 4. PySide6 Worker & UI Error Boundary

Never allow an unhandled exception in a background thread to crash or hang the UI state:
- Always wrap worker `run()` bodies in `try ... except Exception as exc:` that emits a dedicated `error` / `failed` Signal and restores UI controls in a `finally:` block.

## Checklist Before Completing Changes

- [ ] No bare `except:` or silent `except Exception: pass`
- [ ] Exceptions re-raised across module boundaries use `raise NewError(...) from exc`
- [ ] HTTP requests to Ollama/OpenCode specify explicit `timeout=(connect, read)`
- [ ] SQLite connections and file handles use `with` context managers
- [ ] PySide6 background workers always emit completion/error signals so the UI never hangs
