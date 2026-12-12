# Gemini Advisor routing profile

This user routing profile was declared on 2026-12-12, anchored to `gpt-6.3-astra` and `gemini-4-hydrogen`.

## Codex scenes

Each omitted `model` or `effort` takes its scene's `Default` value independently. `Escalation` gives recommendations. Any non-default combination, including `low` or out-of-profile models or efforts, requires safe identifiers and a non-empty `escalate_reason`. Codex CLI decides availability without runner fallback.

| Scene | Mode | Default | Escalation |
|---|---|---|---|
| plan | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| check | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| work | implement | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| review | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |

- **Effort notation.** `model[a*, b]` marks the default with `*` for multiple efforts. Omit `*` for one effort.
- **Swarm shell dial.** Prefer `gemini-4-hydrogen[high]` (`gemini-4-hydrogen-high`) for lightweight `/swarm` workers calling `scripts/dispatch.mjs`.

## Session reuse windows

- codex lane: 1 hour from the prior receipt's `lane_finished_at`.
