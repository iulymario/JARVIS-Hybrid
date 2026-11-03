---
trigger: always_on
---
# JARVIS Model Routing & Subagent Rules

## Tiered Routing Policy
- **Direct Execution (Main Model)**: Work directly on small tasks (1–3 known files, ~<300 lines), code implementation, complex debugging, architecture, and any `SecurityGate` changes.
- **Mechanical Search (`flash_lite`)**: Explicit authorization to call `invoke_subagent` with `TypeName: "research"` and `Model: "flash_lite"` for file inventories, mechanical searches, and symbol extraction when more efficient than direct reads.
- **Multi-Module Exploration (`flash`)**: Explicit authorization to prefer `invoke_subagent` with `TypeName: "research"` and `Model: "flash"` when exploring >3 files, analyzing multiple modules, or summarizing large logs.
- **Critical Audits (`pro` / Main)**: Use the main model or a read-only subagent with `Model: "pro"` for critical security/code audits when independent verification adds value.

## Discipline & Security Constraints
- **Break-Even Discipline**: Never delegate small tasks just to use a cheaper model; remember that `flash` does not automatically reduce total token consumption due to subagent initialization overhead.
- **Context Reuse & Concise Output**: Reuse existing subagents via `send_message` for follow-up questions on the same context. Require concise summaries citing exact files, line numbers, findings, and uncertainties.
- **Safety Boundaries**: Use only read-only, no-network subagents for exploration. Never delegate file writes or Windows command execution without explicit user authorization. Strictly uphold `jarvis-security.md` and `jarvis-python-testing.md`.
