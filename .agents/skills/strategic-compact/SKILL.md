---
name: strategic-compact
description: Guides manual context compaction at logical task boundaries to preserve reasoning quality. Use when transitioning between research, planning, implementation, and verification phases.
metadata:
  origin: ECC-2.2.3
---

# Strategic Compact Skill

Suggests manual context compaction (`/compact` in Antigravity) at logical workflow boundaries rather than waiting for context degradation mid-task.

## When to Activate

- Running long sessions with many file inspections or test outputs
- Transitioning between distinct task phases (`Research → Plan → Implement → Verify`)
- Switching between unrelated subsystems in `JARVIS_Faza1` (e.g., from `bridges/opencode.py` to `ui/command_center.py` or `security/gate.py`)
- After resolving a complex debugging investigation whose stack traces and logs are no longer needed

## Compaction Decision Guide

Use this table to decide when to recommend `/compact` to the user:

| Phase Transition | Compact? | Why |
|------------------|----------|-----|
| Research → Planning | **Yes** | Broad file exploration and grep outputs are bulky; the distilled plan replaces them |
| Planning → Implementation | **Yes** | Once the plan is agreed upon or saved to an artifact, free up context for writing code |
| Implementation → Testing | **Maybe** | Keep context if tests directly target the code just edited; compact if switching test suites |
| Debugging → Next Feature | **Yes** | Failed hypotheses and traceback outputs pollute context for subsequent work |
| Mid-implementation | **No** | Losing exact symbol names, line numbers, and uncommitted state mid-edit is costly |
| After a failed approach | **Yes** | Clear dead-end reasoning before starting a clean implementation path |

## What Survives Compaction

| Persists Across Compaction | Lost During Compaction |
|----------------------------|------------------------|
| Workspace rules (`.agents/rules/*.md`) | Full raw outputs of previous `read_file` / `run_command` calls |
| Files on disk and uncommitted Git diff | Verbose intermediate debugging traces |
| Artifacts written to the conversation artifact directory | Implicit assumptions not recorded in the summary |

## Best Practices (No Hooks Required)

1. **Never rely on background PreToolUse hooks** — In Antigravity, evaluate phase boundaries consciously without external Node.js hook scripts.
2. **Persist state before compacting** — Ensure any multi-step plan or verification summary is clearly stated in the response or saved to an artifact before suggesting `/compact`.
3. **Never compact mid-edit** — Complete and verify the current atomic code change (`compileall` + targeted test run) before recommending `/compact`.
