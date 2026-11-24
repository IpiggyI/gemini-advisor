# Gemini Advisor routing profile

This user routing profile was declared on 2026-11-19. It is anchored to `gemini-4-hydrogen`, `gemini-4-neon`, `gemini-4-carbon`, `gpt-6.2-sol`, and `gpt-6.2-astra`. Re-evaluate an entry when any model it involves changes generation. `gemini-advisor:orchestration` consumes this profile and owns orchestration behaviour, including tier entry and the escalation ladder. A running session keeps the old profile until it restarts.

## Tiers and choosing inside a cell

- Three columns: `mainstay` carries most everyday work, `crux` takes the hard parts, `rescue` is the backup reached only after `crux` fails or on my declaration. A tier is a set of dials for each role; one model can sit in different tiers at different efforts.
- `›` separates candidates.
- Candidates are ordered by preference rather than raw capability or price. Different model families have different strengths, so candidates are picked by need.
- Take a later candidate when the task falls on its specialty. Specialties include: frontend work favouring the `agy` lane (Gemini candidates); backend and complex work favouring the `codex` lane (GPT candidates); lower price as its own specialty; cross-vendor review favouring a family different from the diff's author (`codex` for Gemini-authored diffs, `agy` for GPT-authored diffs).
- `explorer` runs exclusively on the `agy` lane (Gemini candidates). For multi-lane cells, the lane default order for ties and replacements is `agy` lane › `codex` lane for `worker`, and `codex` lane › `agy` lane for `advisor`. This default order applies only when several candidates fit equally well, and when a candidate must be replaced because a lane is unavailable, a candidate is unavailable, or the codex runner fails to start a model.
- Example raise paths (worker): frontend or general `gemini-4-hydrogen[high]` → `gemini-4-neon[xhigh]` → `gemini-4-carbon[high]` → me; backend `gpt-6.2-sol[medium]` → `gpt-6.2-astra[low]` → `gpt-6.2-astra[high]` → me.

## Model ranking

- Capability is ranked by segment, from low to high: `midrange`, `premium`, `flagship`. Each family places only its own models. A model is below another only when its segment is lower; models of different families in one segment are unranked relative to each other, so moving between them is not a downgrade. A dash means the family has no model in that segment.

| Family | `midrange` | `premium` | `flagship` | Specialty |
|---|---|---|---|---|
| Gemini | gemini-4-hydrogen | gemini-4-neon | gemini-4-carbon | frontend |
| GPT | — | gpt-6.2-sol | gpt-6.2-astra | backend, complex work |

- Cost rises with segment. `gemini-4-hydrogen` uses efforts `high` and `xhigh`; `gemini-4-neon` uses efforts `medium`, `high`, and `xhigh`; `gemini-4-carbon` uses efforts `medium` and `high`.
- The models show no clear difference in speed.

## Declared assumptions

- Changing model improves results more than raising effort.
- `xhigh` is a clear step up.

Both expire at the next model generation change; re-evaluate the table then.

## Advisor mapping

- Acceptance shape: `mainstay` at its default, `gpt-6.2-sol[medium]`.
- Decision shape: `mainstay` at the effort after its default, `gpt-6.2-sol[high]`.
- A verdict that reports low confidence: `crux`.
- `rescue`: only on my declaration.

## Session reuse windows

- agy lane (`post_message` to a `swarm` member): 1 hour
- codex lane (`resume_session_id` via `run-codex.mjs`): 30 minutes

Each window counts from the lane's last activity. The windows are my reuse policy rather than measured cache lifetimes.

## Antigravity candidates

Reach Gemini candidates through Antigravity's native `swarm` tool with `action: "add"` and `model` pinned to `<model>-<effort>` (for example `gemini-4-hydrogen-high`). Reach GPT candidates (`worker` and `advisor`) through `scripts/run-codex.mjs` with `model` and `effort` in the spec JSON.

| Role | `mainstay` | `crux` | `rescue` |
|---|---|---|---|
| explorer | gemini-4-hydrogen[high] | gemini-4-hydrogen[xhigh] › gemini-4-neon[high] | gemini-4-carbon[medium*, high] |
| worker | gemini-4-hydrogen[high*, xhigh] › gemini-4-neon[medium*, high] › gpt-6.2-sol[medium*, high] | gemini-4-neon[xhigh] › gemini-4-carbon[medium] › gpt-6.2-astra[low*, medium] › gpt-6.2-sol[xhigh*, max] | gemini-4-carbon[high] › gpt-6.2-astra[high*, xhigh] |
| advisor | gpt-6.2-sol[medium*, high] › gpt-6.2-astra[low*, medium] › gemini-4-neon[medium*, high] | gpt-6.2-sol[xhigh] › gemini-4-carbon[medium] › gpt-6.2-astra[high] | gpt-6.2-astra[xhigh] › gemini-4-carbon[high] |
