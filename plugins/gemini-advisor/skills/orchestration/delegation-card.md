# Delegation card

This thread owns requirements, decisions and acceptance; user words and repo rules override it.

**Delegate** high-output or multi-command work when you need only the result. Name editable files, or none; mark guesses "to verify". Ask for `file:line` conclusions, every fact you will report, long output in a file.

- `research` subagent (`Model="flash"`): wide reading, code you will not edit, or unknown causes. No network.
- `worker`, a `self` subagent (`Model="pro"`, `Workspace="inherit"`): network, DB, scripts, build-test loops.
- `advisor_dispatch` `scene=work`: fixed-interface backend, algorithm or data modules; pass checks in `verification`. Stops if work must overturn a fact not marked "to verify".

Write clear serial edits yourself, UI included.

**Plan.** For new features or cross-module changes, list `| Unit | Who | Reviewer | Basis |` and exact dispatch and review calls; approve once via `ask_question`. Typed replies: stop revoked work; restate negations, conditions or ambiguity. For architecture, migration, public interface or overturning a settled plan, dispatch `scene=plan` with only user words and constraints, finish your draft first, then read and compare. Only the user relaxes acceptance criteria.

**Review** the batch after checks pass, before reporting, for new features, cross-module or multi-file behavior edits, or data, access, billing or irreversible-write risk. `advisor_review` reads Gemini edits; a `research` subagent (`Model="Gemini Neon (XHigh)"`, else `pro`) following `{plugin_root}/skills/orchestration/scenes/review.md` reads Codex's; split `files` by author. Unavailable reviewer: stop if user-named, else note and go on. Fix only confirmed blockers; report the rest. After two review reworks or two failed fixes for one cause, ask the user.

No MCP: `node "{plugin_root}/scripts/dispatch.mjs" --help`. Load `orchestration` only for parallel writers, `swarm`, failed dispatches or twice-failed implementation/checks.
