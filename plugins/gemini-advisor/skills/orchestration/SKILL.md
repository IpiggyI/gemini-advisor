---
name: orchestration
description: "Swimlane workflow combining native Antigravity scheduling with Codex (plan, work, review) via MCP or scripts/dispatch.mjs. Load before deliverable edits, swarm writes, or decision gates."
---
# Orchestration

The main agent owns requirements, unit boundaries, approvals and acceptance.

## 1. Frame and decide

Read bounded targets directly; offload unclear-root-cause troubleshooting to `research` (code) or read-only `self` subagent (DB/network/scripts) per `delegation-card.md` and `plan-gate.md`.

## 2. Plan and approve

Show unit ownership and reviewers; get approval per `plan-gate.md`.

## 3. Execute by unit

Edit serial clear-spec `self` units (UI/small/integration) inline; dispatch disjoint backend/fixed-contract work via `advisor_dispatch` (`scene=work`, `async=true`); isolate 2+ parallel non-Codex or noisy work in writable `worker` (`invoke_subagent(TypeName="self", Model="pro", Workspace="inherit")`) whose summary includes all final report fields. See `lanes-swarm.md`, `runners.md`, `routing-profile.md`.

Contract fields:
- **Objective**: change or decision.
- **Files**: `work` write scope or optional `review` diff scope.
- **Interfaces**: contracts to preserve.
- **Constraints**: invariants, limits, prior checks for reports.
- **Verification**: optional `work` commands; report scenes skip them.

Aim for 3 attempts per contract/session (initial + 2 reworks); else open a fresh session or ask.

## 4. Verify and close

1. **Tier 1.** Read receipts and logs; reuse passes while inputs match.
2. **Tier 2.** Inspect scoped diffs, interfaces and test intent via `spec_files` and `changed_files`.
3. **Tier 3.** Run expensive checks once post-integration; follow `plan-gate.md` for self vs cross-vendor review.

**Hand-back.** Report run status, verification result, and verdict separately.

### Main-agent review triage

Treat verdicts as claims; reclassify via `scenes/review.md`. State user consequence and frequency in one sentence before rework. Only confirmed blockers trigger rework; dispute blockers with evidence in round 2. Closure follows `plan-gate.md`.

Allow up to 2 reworks per review (initial + 2 re-reviews); if blockers remain on round 3, ask user to accept, rework, or redesign. Stop earlier if 2 fixes fail the same root cause: revert, simplify once, or ask.
