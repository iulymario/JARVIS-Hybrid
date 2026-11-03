---
name: code-reviewer
description: Reviews Python 3.14 and PySide6 code changes for correctness, immutability, concurrency safety, and maintainability using a >80% confidence Pre-Report Gate. Use after writing or modifying code.
metadata:
  origin: ECC-2.2.3
---

# Code Reviewer Skill (Python 3.14 & PySide6)

Combined from ECC 2.2.3 `agents/code-reviewer.md` and `agents/python-reviewer.md`, adapted for `JARVIS_Faza1`.

## When to Activate

- After implementing or modifying code in `src/jarvis_hybrid/`, `tests/`, or `tools/`
- When requested to perform a code review or quality audit of uncommitted changes

## Review Process

1. **Inspect changes**: Check `git status -s` and `git diff` on modified `.py` files.
2. **Read surrounding context**: Read callers, imports, and related tests before flagging an issue.
3. **Apply the Pre-Report Gate**: Filter out noise and report only high-confidence (>80%) findings.

## Confidence-Based Filtering & Pre-Report Gate

Before reporting any finding, answer all four questions. If any answer is **no**, downgrade or drop the finding:

1. **Can I cite the exact file and line number?**
2. **Can I describe the concrete failure mode (input, state, and bad outcome)?**
3. **Have I verified callers and surrounding guards?**
4. **Is the severity defensible?**

> **Zero findings is a valid outcome**: If the diff is clean, well-typed, tested, and respects project boundaries, return zero findings and verdict `APPROVE`. Never manufacture filler nits.

## Review Checklist for JARVIS_Faza1

### CRITICAL — Security & Boundaries
- Bypassing `SecurityGate` (`src/jarvis_hybrid/security/gate.py`) or enabling `tests.execute` before `WindowsTestSandbox` exists.
- Unvalidated file paths or missing `reject_link_chain` checks (`src/jarvis_hybrid/security/paths.py`).
- Subprocess execution with `shell=True` or unvalidated arguments.
- String-formatted SQL queries in SQLite stores instead of parameterized `?` placeholders.
- Hardcoded secrets or leaked credentials in logs.

### HIGH — Correctness, Concurrency & Python 3.14 Quality
- **PySide6 UI Thread Blocking**: Running synchronous HTTP (`requests`) or `subprocess` calls on the Qt main thread.
- **Swallowed Exceptions**: Bare `except:` or silent `except Exception: pass` that hides failures.
- **Resource Leaks**: Unclosed `sqlite3.Connection`, file handles, or streaming `requests.Response` objects outside `with` blocks.
- **State Mutation**: Mutating shared state or mutable default arguments (`def f(x=[])`) instead of frozen dataclasses.
- **Missing Timeouts**: Local Ollama/OpenCode HTTP calls without explicit `timeout` or without `session.trust_env = False`.
- **Missing Test Coverage**: New behavior or bug fixes lacking `pytest` tests in `tests/`.

### MEDIUM — Maintainability & Idioms
- Missing Python 3.14 type annotations on public functions/methods.
- Functions > 50 lines or deep nesting (> 4 levels) where early returns are clearer.
- Using `type(x) == ...` instead of `isinstance(x, ...)` or `== None` instead of `is None`.

## Output Format

For each verified issue:

```text
[SEVERITY] Short title
File: src/jarvis_hybrid/path/to/file.py:42
Issue: Concrete trigger, state, and failure outcome.
Fix: Specific minimal remediation.
```

End with a summary table:

```markdown
| Severity | Count | Status |
|----------|-------|--------|
| CRITICAL | 0     | pass   |
| HIGH     | 0     | pass   |
| MEDIUM   | 0     | pass   |

Verdict: APPROVE / WARNING / BLOCK
```
