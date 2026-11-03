---
trigger: always_on
---
# JARVIS Python 3.14, PySide6 & Testing Rules

> Adapted from ECC 2.2.3 (`rules/common/coding-style.md`, `rules/python/coding-style.md`, `rules/common/testing.md`, `rules/python/testing.md`).

## Coding Style & Immutability
- Target **Python 3.14** (`from __future__ import annotations`, built-in generic types `list[...]`, `dict[...]`, `X | None`).
- **Immutability first**: Prefer `@dataclass(frozen=True, slots=True)` or `NamedTuple` for state, configuration, and value objects; return new instances instead of mutating in place.
- Keep functions focused (<50 lines), files modular (<800 lines), and avoid deep nesting (>4 levels).
- **PySide6 UI Thread Safety**: Never run blocking network (Ollama/OpenCode HTTP) or subprocess I/O on the Qt main thread; dispatch work via background workers/signals.
- **Error Handling**: Catch specific exceptions, preserve tracebacks with `raise ... from exc`, and never swallow errors silently (`except: pass`).

## Validation & Testing (`pytest`)
- Syntax/bytecode check: `.venv\Scripts\python.exe -m compileall -q src tests tools jarvis.py`.
- Run tests **exclusively** via the isolated runner: `.venv\Scripts\python.exe tools\run_tests.py` (which enforces `--basetemp` inside `.test-runs/`). Do not assume `pytest-cov`, `black`, `ruff`, or `mypy` are installed.
- Follow **TDD** (RED → GREEN → REFACTOR) and Arrange-Act-Assert (`AAA`), isolating external services (`requests`, subprocesses, SQLite paths) with `monkeypatch` and `tmp_path`.
- **Git Safety**: Never create automatic Git commits, resets, or stashes during TDD or verification unless explicitly requested by the user.
