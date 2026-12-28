---
name: orchestration
description: "Load only for parallel writers (swarm or Git worktrees), failed Codex dispatches, or twice-failed implementation/check issues."
---
# Orchestration

## Parallel writers and `swarm`

Isolate 2+ concurrent writers with disjoint files; never share paths. Skip worktrees and `share` `swarm` workers for single-stream writes, review, research, batch checks or quick fixes.

- Git repos: use `swarm` (`share`/`branch`; merge and verify before `kill`) or worktree slots `wt-1`/`wt-2` outside the main tree (confirm idle, clean, and prior commits merged; move needed `.gemini-advisor/` files out before `git reset --hard <baseline>` or `git clean -fd` inside the slot; remove slots created for this task after merge).
- Non-Git dirs: disjoint writers without shared locks, and readers, may use `inherit`.
- Subagents and `swarm` children lack MCP/hooks: run `scripts/dispatch.mjs` in this plugin dir. Internal swarm checks (`@verifier`) do not replace cross-vendor review.

## Failed dispatches and retries

- Read `next_action` in the receipt first; pass `force: true` (`--force`) only to override the 300s cooldown when retrying, escalate per `routing-profile.md`, or ask after 3 attempts. On Windows CLI, omit `--async` and background sync `dispatch.mjs`.
- For twice-failed implementation or check runs (outside review rework), send read-only `scene=plan` or `research` with both failures.
