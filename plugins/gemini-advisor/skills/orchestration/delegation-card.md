# Delegation card

Before editing deliverables show a `Plan-ID: P<n>` line, one line per unit, and end the turn:

`Unit: <name> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] [files=<paths>] basis=<reason>`

Include `scene=` if and only if `who=codex`. `scene=work` and `swarm` units list workspace-relative `files=` (`dir/` for a folder). Read-only reasons (`investigate`) authorize no edits. Edit after the user replies `批准 P<n>`. Renumber changed tables.
- `Unit: typo who=self basis=fix label`
- `Unit: api who=codex scene=work files=src/api/,api.md basis=backend`

## Routing

- Send isolated backend or fixed-contract multi-file work to `advisor_dispatch` (`scene=work`) or `node "{plugin_root}/scripts/dispatch.mjs" --scene work ...`. See `routing-profile.md`. Non-default dials need an `escalate_reason`.
- For broad reads and checks use `invoke_subagent(TypeName="research")` with explicit `Model="flash"`. Reserve `pro` or `inherit` for deep cross-module analysis. Avoid `flash_lite`. Name the specific task in `Role`.
- Allow worktrees or `swarm` (`workspace: "share"`) only for parallel disjoint writes. See `lanes-swarm.md`.

## Decision gate

Trivial constant tweaks, copy edits and single-line config values skip the decision gate but still need an approved table.

1. Committing to an architecture, data migration, API shape, or refactor strategy requires `codex` `scene=plan` and user approval.
2. Overturning an established plan requires `codex` `scene=plan` and user approval.
3. Changing a public interface or cross-module dependency requires `codex` `scene=plan` and user approval.
4. Relaxing acceptance criteria requires direct user approval.
5. The same problem failing twice requires `codex` `scene=check` before retrying.

`orchestrate throughout` delegates all deliverable edits. `do it yourself this time` keeps edits inline. Both preserve gates. See `{plugin_root}/skills/orchestration/SKILL.md`.
