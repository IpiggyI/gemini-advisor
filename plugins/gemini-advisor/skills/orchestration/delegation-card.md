# Delegation card

Show `Unit: fix who=self basis=copy` or `| Unit | Who | Reviewer | Basis |`, never a gate. Put table + dispatch/review calls in `exit_plan_mode`.

**Reminders.** Hooks remind once, refuse nothing (`who=self`/no-line write; pending specs). Re-route, handle, or explain; don't edit lines.

## Routing

- Explore: parallel `research` (`flash`, `Role`; `pro`/`inherit` deep; no `flash_lite`), or read-only `self` subagent for DB/net.
- Backend: disjoint async `scene=work` (`advisor_dispatch`/`scripts/dispatch.mjs`, `routing-profile.md`).
- Isolation: writable `worker` (`self` subagent, `pro`) for 2+ parallel non-Codex or noisy work; `self` for serial UI/small edits; `swarm`: `lanes-swarm.md`.

## Approval & review

Confirm `Who`+`Reviewer` via `ask_question`; default batch-end cross-vendor review (`plan-gate.md`).

## Decision gate

Trivial tweaks, copy, 1-line configs skip this.

1. Architecture, data migration, API shape, or refactor strategy: `codex` `scene=plan`, user approval.
2. Overturning an established plan: `codex` `scene=plan`, user approval.
3. Changing a public interface or cross-module dependency: `codex` `scene=plan`, user approval.
4. Relaxing acceptance criteria: direct user approval.
5. The same problem failing twice: read-only `plan` or readonly subagent before retrying.

Session/repo declarations (incl. waivers) override defaults. `orchestrate throughout` delegates deliverables; `do it yourself this time` edits inline; both keep gates. See `{plugin_root}/skills/orchestration/SKILL.md`.
