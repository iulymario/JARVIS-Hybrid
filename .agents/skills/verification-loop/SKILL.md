---
name: verification-loop
description: Runs a multi-phase verification loop (bytecode compilation, dependency check, pytest suite, security scan, and git diff review). Use after completing code changes or before final sign-off.
metadata:
  origin: ECC-2.2.3
---

# Verification Loop Skill

A structured verification workflow tailored for `JARVIS_Faza1` (Python 3.14, PySide6, Ollama/OpenCode, SQLite, `SecurityGate`).

## When to Use

- After completing a feature, bug fix, or refactoring
- Before presenting final validation results to the user
- After modifying security-sensitive modules (`security/gate.py`, `security/paths.py`, `services/process_runner.py`, `bridges/`)

## Verification Phases

### Phase 1: Syntax & Bytecode Compilation
Verify that all Python modules compile cleanly under Python 3.14:

```powershell
.venv\Scripts\python.exe -m compileall -q src tests tools jarvis.py
```
If compilation fails, **STOP** and fix syntax errors before continuing.

### Phase 2: Environment & Dependency Sanity Check
Verify that installed packages in `.venv` have no broken dependencies:

```powershell
.venv\Scripts\python.exe -m pip check
```

### Phase 3: Isolated Test Suite Execution
Run the targeted test modules (or the full suite via `tools/run_tests.py`):

```powershell
# Targeted module verification
.venv\Scripts\python.exe tools\run_tests.py tests\test_<changed_module>.py

# Full regression suite (when appropriate)
.venv\Scripts\python.exe tools\run_tests.py
```

### Phase 4: Security & Boundary Scan
Inspect modified `.py` files for high-risk patterns:
- No hardcoded secrets, tokens, or credentials.
- No `shell=True` or unvalidated subprocess execution bypassing `ProcessRunner` / `SecurityGate`.
- `tests.execute` remains blocked (`PermissionError`) in `src/jarvis_hybrid/security/gate.py`.
- All SQLite queries use parameterized `?` placeholders.
- Local HTTP calls to Ollama/OpenCode enforce loopback (`127.0.0.1`), explicit timeouts, and `trust_env = False`.
- No blocking network/subprocess calls executed directly on the PySide6 UI thread.

### Phase 5: Git Diff & Working Tree Audit
Verify that only intended files were modified and preexisting uncommitted changes remain intact:

```powershell
git status -s
git diff --stat
```

## Output Format

Produce a concise verification summary:

```text
VERIFICATION REPORT
═══════════════════════════════════════
Compileall:   [PASS/FAIL]
Dependencies: [PASS/FAIL] (pip check)
Tests:        [PASS/FAIL] (X passed via tools/run_tests.py)
SecurityGate: [PASS/FAIL] (boundaries & invariants verified)
Git Diff:     [X files touched, preexisting changes intact]

Verdict:      [READY / NEEDS FIXES]
```
