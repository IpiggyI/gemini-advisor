# Delegation card

Show ownership via `Unit: fix who=self basis=copy` or a table (`| Unit | Who | Basis |` / `| 单元 | 执行方 | 依据 |`), never a gate.

**Reminders.** Hooks remind once, refuse nothing: writes under `who=self` or no line, and stop with pending specs lacking complete receipts. Re-route, handle, or explain once; never edit lines to silence one.

## Routing

- Run independent `research` (`Model="flash"`, task `Role`; `pro`/`inherit` if deep; avoid `flash_lite`) in parallel.
- Run disjoint async `scene=work` via `advisor_dispatch` or `node "{plugin_root}/scripts/dispatch.mjs" --scene work ...` (`routing-profile.md`).
- `swarm`: `lanes-swarm.md`.

## Approval & review

Use `ask_question` for plan approval; default to self-diff (`plan-gate.md`).

## Decision gate

Trivial tweaks, copy edits, and single-line configs skip this.

1. Architecture, data migration, API shape, or refactor strategy: `codex` `scene=plan`, user approval.
2. Overturning an established plan: `codex` `scene=plan`, user approval.
3. Changing a public interface or cross-module dependency: `codex` `scene=plan`, user approval.
4. Relaxing acceptance criteria: direct user approval.
5. The same problem failing twice: read-only `plan` or readonly subagent before retrying.

Session/repo declarations (incl. review waivers) override defaults. `orchestrate throughout` delegates deliverables; `do it yourself this time` edits inline. Both keep gates. See `{plugin_root}/skills/orchestration/SKILL.md`.
