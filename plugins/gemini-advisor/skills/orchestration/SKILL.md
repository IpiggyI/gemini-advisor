---
name: orchestration
description: "Four-stage swimlane workflow combining native Antigravity scheduling (research subagents, Orchestrator plan gate, conditional multi-module swarm) with the four Codex scenes (plan, check, work, review) via thin MCP tools or scripts/dispatch.mjs. Trigger before editing deliverables, launching multi-module swarm work, or crossing architecture, migration, interface, plan-reversal, acceptance, or twice-failed checkpoints."
---
# Orchestration

The main agent owns requirements, unit boundaries, approvals and acceptance.

## 1. Frame and decide

Read bounded targets directly. For routine broad reads and checks call `invoke_subagent(TypeName="research")` with explicit `Model="flash"` and a `Role` stating the specific task. Use `pro` or `inherit` only for deep cross-module analysis. Avoid `flash_lite`.

Apply the five decision gates and `Unit:` syntax in `delegation-card.md`. Follow `plan-gate.md` for phase boundaries and `Plan: complex`. The override `orchestrate throughout` delegates all deliverable edits. `do it yourself this time` keeps edits inline. Decision gates still apply.

## 2. Plan and approve

Get approval for a plan with unit assignments before new features, work across multiple modules or `scene=work`. During Orchestrator planning use only read-only `plan`, `check` or native research. Submit via `exit_plan_mode` and wait for approval before implementation.

## 3. Execute by unit

For bounded direct edits declare a visible coding `Unit:` with `who=self` unless covered by an approved plan. Read-only reasons authorize exploration only. Follow `lanes-swarm.md` before isolating parallel writes.

Send independent backend or fixed-contract multi-file work to `advisor_dispatch` (`scene=work`). See `runners.md` for CLI fallback, waiting and reuse, and `routing-profile.md` for dials. Give each Codex scene a contract:
- **Objective** names the change or decision.
- **Files** bounds writes for work and guides inspection for reports.
- **Interfaces** names contracts to preserve.
- **Constraints** sets invariants and environment limits.
- **Verification** lists exact commands, at least one for work.

Delivery allows 3 attempts per contract in one session (initial plus two reworks). At the limit or on capability failure, escalate to a fresh session or the user. Review allows at most 2 rounds per session.

## 4. Verify and close

1. **Tier 1.** Read the runner receipt and logs for contract checks. Reuse passes while relevant inputs remain unchanged.
2. **Tier 2.** Inspect changes, interface compatibility and test intent. In a dirty tree compare `git diff HEAD -- <Files>` and `git status --porcelain -- <Files>` with the starting state. Inspect new files directly. Workspace-wide `changed_files` and `no_diff` cannot establish ownership.
3. **Tier 3.** Run shared expensive checks once after integration. Use `advisor_review` for correctness-critical self-edits, integrated swarm changes and milestones. Report evidence and gaps.

### Main-agent review triage

Treat verdicts and labels as claims. Reclassify each finding as blocking, suggestion or rare using `scenes/review.md`. Before any fix or rework ticket write one sentence stating the real user consequence and frequency. Fix or explain suggestions at your discretion. Leave rare items alone. Only confirmed blockers trigger rework and another round. Accept and stop when no blockers remain.

If the same code or mechanism blocks in both rounds, stop patching. Remove or revert it, simplify once only if complexity falls, or ask the user. Always ask before changing approved behavior. After round 2 stop and give the user remaining blockers and three choices: accept known issues, authorize further rework or change the design.
