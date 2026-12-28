# Gemini Advisor routing profile

Declared on 2026-12-28; anchored to `astra`, `gemini-4-hydrogen`, `gemini-helium`, and `gemini-4-neon`.

## Codex scenes

Use scene defaults unless specified; escalation is optional.

| Scene | Mode | Default | Escalation |
|---|---|---|---|
| plan | report | astra[medium] | astra[high*, xhigh] |
| work | implement | astra[medium] | astra[high*, xhigh] |
| review | report | astra[medium] | astra[high*, xhigh] |

- `luna`, `sol`, `astra`: GPT series; dispatch picks the newest model.
- `model[a*, b]` marks default with `*`; omit `*` for one effort.

## Gemini subagents

- **Review (Codex edits):** `gemini-4-neon[xhigh]` (`Model="Gemini Neon (XHigh)"`, fallback `Model="pro"`).
- **Research & swarm shell:** `gemini-4-hydrogen[high]` (`Model="flash"`).
- **Worker:** `gemini-helium[xhigh]` (`Model="pro"`).

## Session reuse

- Reuse Codex sessions within 1 hour of `lane_finished_at`.
