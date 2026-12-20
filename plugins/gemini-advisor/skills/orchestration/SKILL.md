---
name: orchestration
description: "Four-stage swimlane workflow combining native Antigravity scheduling (research subagents, Orchestrator plan gate, conditional multi-module swarm) with the four Codex scenes (plan, check, work, review) via thin MCP tools or scripts/dispatch.mjs. Trigger before editing deliverables, launching multi-module swarm work, or crossing architecture, migration, interface, plan-reversal, acceptance, or twice-failed checkpoints."
---
# Orchestration

The main agent owns requirements, unit boundaries, approvals and acceptance.

## 1. Frame and decide

Read bounded targets directly. Run independent broad reads in parallel via `invoke_subagent(TypeName="research")` with `Model="flash"` and a task `Role`. Use `pro`/`inherit` only for deep cross-module analysis. Avoid `flash_lite`.

Apply the five decision gates and table format in `delegation-card.md`. Follow `plan-gate.md` for phase boundaries, cross-vendor closure and `Plan: complex`. The override `orchestrate throughout` delegates all deliverable edits. `do it yourself this time` keeps edits inline. Decision gates still apply.

## 2. Plan and approve

Except small edits (`delegation-card.md`), before deliverable edits show `Plan-ID: P<n>` with a 3-column table (`| 单元 | 执行方 | 依据 |` or `| Unit | Who | Basis |`) and wait for `批准 P<n>`, `批准 p<n>` or `批准`; `exit_plan_mode` does not approve. Keep declarations outside fences. Planning allows only `plan`, `check` or `research`. Closed tables allow commit-handoff plans only.

## 3. Execute by unit

Edit directly under an approved `self` coding unit or small-edit line. Keep off paths locked by active `work` contracts or delegated ranges; after a `work` receipt completes on an open table, patch its `spec_files` as needed. Read `lanes-swarm.md` before parallel writes.

When a lane pays off, dispatch independent backend or fixed-contract multi-file work concurrently with `advisor_dispatch` (`scene=work`, `async=true`). See `runners.md` for CLI fallback, 12-hex short-hash waiting and reuse, and `routing-profile.md` for dials. Give each Codex scene a contract:
- **Objective** names the change or decision.
- **Files** bounds writes for `work` and scoped diffs for `review`.
- **Interfaces** names contracts to preserve.
- **Constraints** sets invariants and environment limits.
- **Verification** lists exact commands, at least one for `work`.

Delivery allows 3 attempts per contract in one session (initial plus two reworks). At the limit or on capability failure, escalate to a fresh session or the user.

## 4. Verify and close

1. **Tier 1.** Read receipt JSON and verification logs; reuse passes while inputs stay unchanged.
2. **Tier 2.** Inspect changes, interface compatibility and test intent. Scope ownership to each contract's `spec_files` and `changed_files` digests.
3. **Tier 3.** Run expensive checks once after integration. Close every coding table via opposite-vendor review (`plan-gate.md`), scoped per carrier: `self`/`swarm` and R3 patches go to Codex `advisor_review` (non-empty `Files` for GBK/command edits); `work` units go to readonly Gemini `invoke_subagent`. Merge concurrent `work` reviews over their unit file union.

### Main-agent review triage

Treat verdicts as claims. Reclassify findings as blocking, suggestion or rare using `scenes/review.md`. Before any fix or rework write one sentence stating user consequence and frequency. Only confirmed blockers trigger rework. Dispute a blocker with evidence in round 2. Closure follows `plan-gate.md`.

Stop patching if the same mechanism blocks twice: remove/revert, simplify once, or ask the user. Two non-`ACCEPT` verdicts on either carrier in one approval cycle stop further edits and reviews; ask the user to accept (`豁免验收`/`豁免`), authorize rework, or change design.
