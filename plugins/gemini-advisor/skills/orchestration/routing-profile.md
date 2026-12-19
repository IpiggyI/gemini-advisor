# Gemini Advisor routing profile

This user routing profile was declared on 2026-12-19, anchored to `gpt-6.3-astra` and `gemini-4-hydrogen`.

## Codex scenes

Omitted `model` or `effort` uses the scene `Default`. `Escalation` recommends upgrades. Non-default values (including `low` or out-of-profile) need safe identifiers and non-empty `escalate_reason`. Codex CLI decides availability.

| Scene | Mode | Default | Escalation |
|---|---|---|---|
| plan | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| check | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| work | implement | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| review | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |

- **Effort notation.** `model[a*, b]` marks default with `*` for multiple efforts; omit `*` for one effort.

## Gemini review

- **Review dial.** `gemini-4-hydrogen[high*, xhigh]` (routine `Model="flash"`, deep `Model="pro"`).
- **Swarm shell dial.** Prefer `gemini-4-hydrogen[high]` for lightweight `/swarm` workers calling `scripts/dispatch.mjs`.

## Session reuse windows

- codex lane: 1 hour from `lane_finished_at`.
