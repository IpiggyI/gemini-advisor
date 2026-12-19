# Parallel workspaces

Create no worktree or `workspace: "share"` `swarm` worker for:
- Single-stream writes, even in a dirty main tree. Check new contract `Files` have no uncommitted edits before starting. Rework may keep prior edits.
- Read-only review after writers exit or broad research.
- Batch checks. Run them once in the main tree after covered units merge.
- Serial wrap-up or quick fixes taking minutes.

## Concurrent writes

Isolate 2+ parallel modules with disjoint files. Assign paths in each brief and track `plan.json` on the swarm board. Use `share` or `branch` for Git writers; in non-Git directories without shared locks, disjoint writers may use `inherit` and fold their paths into final review. Readers use `inherit`. Children lack MCP and hooks: call `scripts/dispatch.mjs` per `runners.md` and `routing-profile.md`. `@verifier` runs internal swarm quality checks only and does not close the gate.

Use fixed Git worktree slots `wt-1` and `wt-2`. Before reuse, confirm integration and an idle clean slot. Save receipts and logs outside it, drop stale pending specs, then run `git reset --hard <baseline>` and `git clean -fd` inside that slot only (keep caches without `-x`). Remove slots at task end. Merge and verify before `kill`.

## Tier 3

Run one combined cross-vendor review after integration over the union of changed unit files. Apply `SKILL.md` triage.
