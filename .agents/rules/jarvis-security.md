---
trigger: always_on
---
# JARVIS Security & Boundary Rules

> Adapted from ECC 2.2.3 (`rules/common/security.md`, `rules/python/security.md`) for `JARVIS_Faza1`.

## SecurityGate & Execution Policy (CRITICAL)
- **Deny-by-default**: Route all file, process, and tool operations through `SecurityGate` (`src/jarvis_hybrid/security/gate.py`). Never bypass or weaken `SecurityGate` checks.
- **Test Execution Gate**: Keep `tests.execute` unconditionally blocked (`PermissionError`) inside `SecurityGate` until `WindowsTestSandbox` (AppContainer + Job Object) is implemented (`docs/windows-test-isolation.md`).
- **Subprocess Safety**: Never invoke `shell=True` with untrusted input; pass argument lists (`Sequence[str]`) through `ProcessRunner` and enforce explicit allowlists.

## Path, Storage & Network Boundaries
- **Path Traversal & Reparse Protection**: Resolve and validate all workspace/project paths within `allowed_roots` and reject symlinks/junctions via `reject_link_chain` (`src/jarvis_hybrid/security/paths.py`).
- **Local AI Endpoints (Ollama / OpenCode)**: Restrict connections to loopback (`127.0.0.1` / `localhost`), disable environment proxy inheritance (`session.trust_env = False`) for local bridges, and always set explicit `timeout=(connect, read)` values.
- **SQLite Safety**: Always use parameterized queries (`?` placeholders) in storage stores (`MemoryStore`, `AgentTaskStore`, `AgentOperationStore`, `TestApprovalStore`); never interpolate SQL with f-strings.
- **Secrets & Logs**: Never hardcode API keys, tokens, or credentials in code, tests, or logs.
