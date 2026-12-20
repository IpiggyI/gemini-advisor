# Delegation card

Small edit: worth a lane dispatch, or could skipping cross-vendor review break behaviour? If neither, edit after one `Unit: fix who=self basis=copy fix` line. Otherwise or if unsure, show `Plan-ID: P<n>` and a table, then end the turn:

Plan-ID: P1
| Unit | Who | Basis |
| --- | --- | --- |
| fix | self | label fix |
| api | work | backend |

Add optional `Files` (`dir/`). Chinese headers (`单元 | 执行方 | 依据`) and roles (`主会话`, `Codex 执行`, `蜂群`, `调研`, `交叉审查`) match. Edit after `批准 P<n>` (`p`, `批准`, `豁免，批准`). Renumber changes. Close coding tables cross-vendor: `self`/`swarm` via Codex `advisor_review`, `work` via readonly Gemini `invoke_subagent`.

## Routing

- Run independent `research` (`Model="flash"`, specific `Role`; `pro`/`inherit` for deep analysis; avoid `flash_lite`) in parallel.
- When a lane pays off, run disjoint async `scene=work` in parallel via `advisor_dispatch` or `node "{plugin_root}/scripts/dispatch.mjs" --scene work ...`. See `routing-profile.md`. Non-default dials need `escalate_reason`.
- `swarm` allows `share`/`branch` in Git repos, and `inherit` for disjoint non-Git writes without shared locks (`lanes-swarm.md`).

## Decision gate

Trivial constant tweaks, copy edits and single-line config values skip the decision gate.

1. Committing to an architecture, data migration, API shape, or refactor strategy requires `codex` `scene=plan` and user approval.
2. Overturning an established plan requires `codex` `scene=plan` and user approval.
3. Changing a public interface or cross-module dependency requires `codex` `scene=plan` and user approval.
4. Relaxing acceptance criteria requires direct user approval.
5. The same problem failing twice requires `codex` `scene=check` before retrying.

`orchestrate throughout` delegates all deliverable edits. `do it yourself this time` keeps edits inline. Both preserve gates. See `{plugin_root}/skills/orchestration/SKILL.md`.
