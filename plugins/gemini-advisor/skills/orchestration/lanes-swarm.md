# Parallel workspaces

Create no worktree or `workspace: "share"` `swarm` worker for:
- Single-stream writes, even in a dirty tree. Confirm new contract `Files` have no uncommitted edits; rework may keep prior edits.
- Post-write read-only review or broad research.
- Batch checks (run once in main tree after merge).
- Serial wrap-up or quick fixes.

## Concurrent writes

Isolate 2+ parallel modules with disjoint files. Assign paths in each brief and track `plan.json` on the swarm board. Use `share` or `branch` for Git writers; non-Git disjoint writers without shared locks may use `inherit` and fold paths into review. Readers use `inherit`. Children lack MCP and hooks: call `scripts/dispatch.mjs` per `runners.md` and `routing-profile.md`. `@verifier` runs internal swarm checks only.

Reuse fixed Git worktree slots `wt-1` and `wt-2`. Confirm integration and an idle clean slot; save receipts and logs outside, drop stale pending specs, then run `git reset --hard <baseline>` and `git clean -fd` inside that slot only (no `-x`). Remove slots at task end. Merge and verify before `kill`.

## Tier 3

When review triggers under `SKILL.md`, run one combined review over the union of changed unit files. Apply `SKILL.md` triage.
