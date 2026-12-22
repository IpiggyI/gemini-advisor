---
name: orchestration
description: "Swimlane workflow combining native Antigravity scheduling with Codex (plan, work, review) via MCP or scripts/dispatch.mjs. Load before deliverable edits, swarm writes, or decision gates."
---
# Orchestration

The main agent owns requirements, unit boundaries, approvals and acceptance.

## 1. Frame and decide

Read bounded targets directly; parallelize independent broad reads via `research` (`delegation-card.md`). Follow its gates, declarations, and overrides, plus `plan-gate.md`.

## 2. Plan and approve

Show unit ownership and take approval per `plan-gate.md`.

## 3. Execute by unit

Edit `self` units directly, or dispatch disjoint backend or fixed-contract work via `advisor_dispatch` (`scene=work`, `async=true`). See `lanes-swarm.md`, `runners.md`, and `routing-profile.md`.

Contract fields:
- **Objective**: change or decision.
- **Files**: `work` write scope or optional `review` diff scope.
- **Interfaces**: contracts to preserve.
- **Constraints**: invariants, limits, and existing check results for reports.
- **Verification**: optional `work` commands; report scenes skip running them.

Aim for 3 attempts per contract per session (initial + two reworks); at the limit or on capability failure, open a fresh session or ask.

## 4. Verify and close

1. **Tier 1.** Read receipt JSON and logs; reuse passes while inputs match.
2. **Tier 2.** Inspect scoped diffs, interfaces and test intent via `spec_files` and `changed_files` digests.
3. **Tier 3.** Run expensive checks once post-integration. Inspect diffs yourself routinely; follow `plan-gate.md` for clean-reader and cross-vendor triggers.

**Hand-back.** Report run status, verification result, and verdict separately.

### Main-agent review triage

Treat verdicts as claims. Reclassify findings using `scenes/review.md`. State user consequence and frequency in one sentence before rework. Only confirmed blockers trigger rework. Dispute blockers with evidence in round 2. Closure follows `plan-gate.md`.

Stop patching if one mechanism blocks twice: remove/revert, simplify once, or ask. After two blocking rounds, ask the user to accept, rework, or redesign.
