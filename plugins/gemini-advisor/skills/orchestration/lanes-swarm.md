# Parallel workspaces

Create no worktree or new `swarm` worker with `workspace: "share"` for:
- Single-stream writes, even in a dirty main tree. Check that new contract `Files` have no uncommitted edits before starting. Rework may retain prior contract edits.
- Read-only review after writers exit or broad research.
- Batch checks. Run them once in the main tree after all covered units merge.
- Serial wrap-up after parallel work or quick fixes taking minutes.

## Concurrent writes

Isolate only 2+ parallel modules with disjoint files. Assign paths in each brief and track `plan.json` on the swarm board. Use `share` or `branch` for writers, `inherit` only for readers. Children lack MCP and plugin hooks. Use `run_command` with `scripts/dispatch.mjs` per `runners.md` and the shell dial in `routing-profile.md`.

Use fixed slots `wt-1` and `wt-2`. Before reuse within this task, verify integration and ensure the idle slot has no unrelated or unsaved work. Save receipts and logs outside it, remove stale pending specs, then run `git reset --hard <baseline>` and `git clean -fd` inside that slot only. Omit `-x` to keep ignored build caches. Remove slots at task end. Merge and verify before `kill`, which destroys the workspace.

## Tier 3

Run one combined `advisor_review` after integration. In dirty trees supply only the contracts' `Files` diff and new files with `no_diff: true`. Apply `SKILL.md` triage.
