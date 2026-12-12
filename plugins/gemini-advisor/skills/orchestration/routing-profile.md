# Gemini Advisor routing profile

This user routing profile was declared on 2026-12-12, anchored to `gpt-6.3-astra` and `gemini-4-hydrogen`. Re-evaluate an entry when its model changes generation. `gemini-advisor:orchestration` and the codex lane tools read this profile directly. A running session keeps the previous profile until it restarts.

## Codex scenes

Reach GPT models on the codex lane through `scripts/run-codex.mjs` (or `scripts/dispatch.mjs` / the `codex` MCP server). Every scene starts at `Default` (`gpt-6.3-astra[medium]`) with no escalation reason required. Selecting `Escalation` (`gpt-6.3-astra[high]` or `gpt-6.3-astra[xhigh]`) requires a non-empty `escalate_reason` naming the prior failure receipt, high-risk surface, or user instruction. The `low` effort is never used on any scene.

| Scene | Mode | Default | Escalation |
|---|---|---|---|
| plan | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| check | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| work | implement | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| review | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |

- **Effort notation.** `model[a*, b]` lists the allowed efforts for that cell; `*` marks the default when multiple efforts are listed, and a single-effort dial carries no `*`.
- **Swarm shell dial.** When native `/swarm` adds a lightweight shell worker to drive `scripts/dispatch.mjs`, prefer `gemini-4-hydrogen[high]` (pin `gemini-4-hydrogen-high` in `swarm`).

## Declared assumptions

- Raising effort to `high` or `xhigh` on `gpt-6.3-astra` is reserved for key difficulties, high-risk reviews, or after a rework failure.
- Both `high` and `xhigh` deliver a clear step up over `medium`.

Re-evaluate these assumptions at the next model generation change.

## Session reuse windows

- codex lane (`resume_session_id` via `scripts/run-codex.mjs`): 1 hour

The window counts from `lane_finished_at` on the prior receipt. This window reflects user reuse policy rather than measured server cache lifetime.
