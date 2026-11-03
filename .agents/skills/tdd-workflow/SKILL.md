---
name: tdd-workflow
description: Enforces Test-Driven Development (RED, GREEN, REFACTOR) using pytest and tools/run_tests.py. Use when implementing features, fixing bugs, or refactoring in JARVIS_Faza1.
metadata:
  origin: ECC-2.2.3
---

# Test-Driven Development (TDD) Workflow

Ensures all code changes in `JARVIS_Faza1` follow a disciplined RED → GREEN → REFACTOR cycle using the project's isolated `pytest` runner.

## When to Activate

- Implementing a new feature or service in `src/jarvis_hybrid/`
- Fixing a bug or regression
- Refactoring existing core, security, storage, UI, or bridge modules
- Executing an approved implementation plan

## Core Principles

1. **Tests BEFORE Production Code**: Write or update the failing `pytest` test first to prove the test exercises the target behavior.
2. **Isolated Test Execution**: Always run tests via `.venv\Scripts\python.exe tools\run_tests.py` (which isolates temporary directories under `.test-runs/`).
3. **Respect SecurityGate**: Never enable `tests.execute` inside `SecurityGate` (`src/jarvis_hybrid/security/gate.py`) until `WindowsTestSandbox` is implemented.
4. **No Automatic Git Commits**: Do **not** run automatic `git commit` checkpoints after RED/GREEN/REFACTOR steps unless the user explicitly asks for commits. Preserve existing uncommitted changes in the working tree.

## TDD Workflow Steps

### Step 1: Define Testable Guarantees
Translate each requirement or bug report into concrete assertions covering:
- Normal execution path (happy path)
- Boundary and empty/None inputs
- Error and security rejection paths (e.g., `PermissionError` from `SecurityGate`, timeout/connection errors in Ollama/OpenCode bridges, symlink rejection in `paths.py`)

### Step 2: Write the Failing Test (RED Gate)
Add or update a focused test in `tests/test_<module>.py`:

```python
from pathlib import Path
import pytest


def test_feature_rejects_invalid_input(tmp_path: Path) -> None:
    # Arrange
    ...
    # Act & Assert
    with pytest.raises(ValueError, match="expected message"):
        ...
```

### Step 3: Run the Targeted Test and Confirm RED
Run only the relevant test file or test case first to save time and context:

```powershell
.venv\Scripts\python.exe tools\run_tests.py tests\test_<module>.py -k "test_name"
```

Confirm that:
- The test is executed and fails for the expected business-logic or missing-implementation reason (not an unrelated import typo).
- Do not modify production code in `src/` until RED is observed.

### Step 4: Implement the Minimal Fix (GREEN Gate)
Write the smallest, cleanest change in `src/jarvis_hybrid/` that satisfies the test while following Python 3.14 typing and immutability rules.

### Step 5: Re-run Tests to Confirm GREEN
1. Re-run the targeted test:
   ```powershell
   .venv\Scripts\python.exe tools\run_tests.py tests\test_<module>.py
   ```
2. Verify bytecode compilation across the project:
   ```powershell
   .venv\Scripts\python.exe -m compileall -q src tests tools jarvis.py
   ```

### Step 6: Refactor Safely
Clean up duplication, naming, or type annotations while keeping the test suite GREEN.

### Step 7: Evidence Summary
Report the TDD evidence concisely to the user:

| Guarantee | Test Location | Command Run | Result |
|-----------|---------------|-------------|--------|
| Brief description of behavior verified | `tests/test_xyz.py::test_name` | `.venv\Scripts\python.exe tools\run_tests.py tests\test_xyz.py` | RED → GREEN |
