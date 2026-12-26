# Gemini Advisor routing profile

This user routing profile was declared on 2026-12-26, anchored to `gpt-6.3-astra`, `gemini-4-hydrogen`, and `gemini-helium`.

## Codex scenes

Use the scene default unless specified. For an unknown model, Codex CLI selects omitted effort. Escalation is optional. Codex CLI decides availability.

| Scene | Mode | Default | Escalation |
|---|---|---|---|
| plan | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| work | implement | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| review | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |

- **Effort notation.** `model[a*, b]` marks default with `*` for multiple efforts; omit `*` for one effort.

## Gemini review

- **Review dial.** `gemini-4-hydrogen[high]` (routine `Model="flash"`); `gemini-helium[xhigh]` (deep `Model="pro"`).
- **Swarm shell dial.** Prefer `gemini-4-hydrogen[high]` for lightweight `/swarm` workers calling `scripts/dispatch.mjs`.

## Session reuse windows

- The main agent enforces 1 hour from `lane_finished_at` for Codex session reuse.
