---
name: context-budget
description: Audits Antigravity context window consumption across rules, skills, MCP servers, and tool outputs. Use when context usage grows or when optimizing token overhead.
metadata:
  origin: ECC-2.2.3
---

# Context Budget

Analyze token overhead across loaded customizations and session artifacts in Antigravity and surface actionable optimizations to reclaim context space.

## When to Use

- Session performance feels sluggish or context consumption is growing rapidly
- After adding or modifying workspace rules (`.agents/rules/`) or skills (`.agents/skills/`)
- Before starting a multi-file refactoring or benchmark analysis in `JARVIS_Faza1`
- Checking whether `always_on` rules stay within a lean budget (<1,000 tokens)

## How It Works

### Phase 1: Inventory

Scan workspace customization directories and estimate token consumption (`words * 1.3` for prose, `chars / 4` for code):

1. **Always-On Rules** (`.agents/rules/*.md`, `GEMINI.md`, `AGENTS.md`)
   - Count lines and estimated tokens per file.
   - Flag any `always_on` rule file exceeding 100 lines or 600 tokens.
   - Detect duplicated instructions across rule files.
2. **Skills** (`.agents/skills/*/SKILL.md`)
   - Separate **baseline overhead** (`name` + `description` frontmatter, loaded permanently) from **on-demand body size** (loaded only when activated).
   - Flag any skill `description` > 30 words or `SKILL.md` body > 400 lines.
3. **MCP Servers & Tools**
   - Estimate schema overhead for active MCP tools (~500 tokens per eager tool schema).
4. **File Reads & Tool Output Discipline**
   - Use line-bounded reads (`StartLine` / `EndLine`) when inspecting large files in `src/jarvis_hybrid/` or `artifacts/` rather than loading entire files or large JSONL logs into context.

### Phase 2: Classify

Sort every component into a bucket:

| Bucket | Criteria | Action |
|--------|----------|--------|
| **Always needed** | Core safety and test-runner constraints (`jarvis-python-testing.md`, `jarvis-security.md`) | Keep in `.agents/rules/` (`always_on`) |
| **Sometimes needed** | Workflow playbooks, review checklists, Python patterns/testing | Keep in `.agents/skills/` (progressive disclosure) |
| **Rarely needed / Unrelated** | Other languages, web frameworks, unused agents/commands | Remove from workspace |

### Phase 3: Report Format

```text
Context Budget Report
═══════════════════════════════════════
Permanent Rules (.agents/rules/): N files (~XXX tokens)
Skill Frontmatter (.agents/skills/): N skills (~XXX tokens baseline)
On-Demand Skill Bodies: N skills (~X,XXX tokens when all active, 0 when idle)

Issues Found:
- [file]: [reason and estimated token savings]
```

## Best Practices for JARVIS_Faza1

- Keep `.agents/rules/` strictly under 500–800 tokens combined.
- Put detailed examples, checklists, and templates inside `.agents/skills/*/SKILL.md` so they cost ~0 tokens until activated.
- Avoid reading entire benchmark JSONL files in `artifacts/` at once; inspect specific lines or summaries.
