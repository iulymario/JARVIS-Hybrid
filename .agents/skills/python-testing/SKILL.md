---
name: python-testing
description: pytest testing strategies, fixtures, monkeypatch, tmp_path isolation, and parametrization for JARVIS_Faza1. Use when writing or debugging pytest tests via tools/run_tests.py.
metadata:
  origin: ECC-2.2.3
---

# Python Testing Patterns (`pytest` in JARVIS_Faza1)

Testing strategies using `pytest` adapted from ECC 2.2.3 for `JARVIS_Faza1`.

## When to Activate

- Writing new unit or integration tests in `tests/`
- Designing isolated fixtures for SQLite stores, `SecurityGate`, `OllamaEngine`, `OpenCodeBridge`, or PySide6 UI widgets
- Debugging test failures or temp-file permission issues on Windows 11

## Execution Rule (Mandatory)

Always run `pytest` via the project's wrapper script so temporary directories are isolated inside `.test-runs/`:

```powershell
# Run all tests
.venv\Scripts\python.exe tools\run_tests.py

# Run a single test file
.venv\Scripts\python.exe tools\run_tests.py tests\test_core.py

# Run a specific test by keyword
.venv\Scripts\python.exe tools\run_tests.py tests\test_core.py -k "test_name"
```

> Do **not** pass `--cov` (since `pytest-cov` is not installed in `.venv`) and do **not** bypass `SecurityGate`'s block on `tests.execute`.

## Core `pytest` Patterns

### 1. Isolated Filesystem & SQLite Testing (`tmp_path`)
Never touch the real user database or workspace files during tests. Always construct stores and project roots inside `tmp_path`:

```python
from pathlib import Path
from jarvis_hybrid.storage.agent_task_store import AgentTaskStore


def test_task_store_roundtrip(tmp_path: Path) -> None:
    db_path = tmp_path / "tasks.db"
    store = AgentTaskStore(db_path)
    ...
```

### 2. Isolating Network & Subprocesses with `monkeypatch`
Tests must be 100% deterministic and offline (never require a live Ollama or OpenCode server):

```python
import pytest


def test_engine_handles_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_post(*args, **kwargs):
        raise ConnectionError("Local server offline")

    monkeypatch.setattr("requests.Session.post", fake_post)
    ...
```

### 3. Parametrization for Boundary & Security Cases
Use `@pytest.mark.parametrize` with clear `ids` to test edge cases concisely:

```python
import pytest


@pytest.mark.parametrize(
    ("raw_input", "expected_valid"),
    [
        ("clean_file.py", True),
        ("../outside.py", False),
        ("nested/../../escape.txt", False),
    ],
    ids=["valid-relative", "parent-traversal", "nested-traversal"],
)
def test_path_validation(raw_input: str, expected_valid: bool) -> None:
    ...
```

### 4. Testing Expected Exceptions
Use `pytest.raises` with `match=` to verify both the exception type and message:

```python
import pytest


def test_security_gate_blocks_tests_execute(gate) -> None:
    with pytest.raises(PermissionError, match="WindowsTestSandbox"):
        gate.authorize("tests.execute", target="pytest")
```

### 5. PySide6 UI Testing in Offscreen Mode
When testing Qt widgets (`MainWindow`, `CommandCenter`, `OperationsWidget`):
- Ensure a single `QApplication.instance() or QApplication([])` exists (with `QT_QPA_PLATFORM=offscreen` when headless).
- Close and `deleteLater()` widgets after tests to prevent cross-test signal leaks.

## Best Practices Checklist

- [ ] Every test follows **Arrange – Act – Assert**
- [ ] Tests are completely independent and order-insensitive
- [ ] External I/O (HTTP, subprocesses, clock, filesystem) is isolated via `monkeypatch` / `tmp_path`
- [ ] Both happy paths and failure/rejection paths (`PermissionError`, `ValueError`, timeouts) are covered
