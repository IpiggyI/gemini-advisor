# Delegation card

Keep this conversation for requirements, decisions, integration and acceptance. The user's words here and repo instruction files override this card.

**Delegate** work with many commands or much output when you need only the result. Name the files it may change, or say none. Ask for conclusions with `file:line`, all report fields, and long output in a file.

- `research` subagent (`Model="flash"`): wide reading, code you will not edit, or unknown causes. No network.
- `worker`, a `self` subagent (`Model="pro"`, `Workspace="inherit"`): network, database or script work; build-and-test loops; parallel parts with separate files.
- `advisor_dispatch` `scene=work`: backend, algorithm or data modules with a fixed interface. Pass checks in `verification`.

Write serial, clear edits yourself, UI included.

**Plan.** For a new feature or cross-module change, put a `| Unit | Who | Reviewer | Basis |` table and exact dispatch and review calls in the plan; get approval once with `ask_question`. If it sets an architecture, data migration or public interface, or overturns a settled plan, first start `scene=plan` with only the user's words and constraints; write your own, then compare. Only the user relaxes acceptance criteria.

**Review** the batch once checks pass, before reporting, for a new feature, cross-module or multi-file behavior change, or risk to data, access, billing or irreversible writes. `advisor_review` reads Gemini's edits; a `research` subagent (`Model="Gemini Neon (XHigh)"`, else `pro`) following `{plugin_root}/skills/orchestration/scenes/review.md` reads Codex's; split `files` by author. If a reviewer is unavailable, stop if user-named, else say so and go on. Fix only confirmed blockers; report other unfixed findings. After two reworks, or two failed fixes for one cause, ask the user.

Without MCP, run `node "{plugin_root}/scripts/dispatch.mjs" --help`. Load the `orchestration` skill only for parallel writers, `swarm`, or a failed dispatch.
