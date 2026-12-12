# Delegation card

Before editing deliverables declare each assignment visibly:

`Unit: <name> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] basis=<reason>`

Include `scene=` if and only if `who=codex`. Read-only reasons like `investigate` cannot authorize edits.
- `Unit: typo who=self basis=fix label`
- `Unit: api who=codex scene=work basis=isolated backend`

## Routing

- Send isolated backend or fixed-contract multi-file work to `advisor_dispatch` (`scene=work`) or `node "{plugin_root}/scripts/dispatch.mjs" --scene work ...`. See `routing-profile.md`. Escalation and any non-default choice require a concrete `escalate_reason`.
- For broad reads and checks use `invoke_subagent(TypeName="research")` with explicit `Model="flash"`. Reserve `pro` or `inherit` for deep cross-module analysis. Avoid `flash_lite`. Name the specific task in `Role`.
- Allow worktrees or `swarm` (`workspace: "share"`) only for parallel disjoint writes. Check exclusions in `lanes-swarm.md`.
- Use `advisor_review` for correctness-critical self-edits.

## Decision gate

Get user approval for a `Unit:` plan before new features, changes across 2+ modules or `scene=work`. Trivial constant tweaks, copy edits and single-line config values skip the decision gate.

1. Committing to an architecture, data migration, API shape, or refactor strategy requires `codex` `scene=plan` and user approval.
2. Overturning an established plan requires `codex` `scene=plan` and user approval.
3. Changing a public interface or cross-module dependency requires `codex` `scene=plan` and user approval.
4. Relaxing acceptance criteria requires direct user approval.
5. The same problem failing twice in implementation or checks requires `codex` `scene=check` before retrying.

`orchestrate throughout` delegates all deliverable edits. `do it yourself this time` keeps edits inline. Both preserve gates. See `{plugin_root}/skills/orchestration/SKILL.md`.
