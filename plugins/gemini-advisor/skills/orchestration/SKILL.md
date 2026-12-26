---
name: orchestration
description: "Load only for parallel writers (swarm or Git worktrees), failed Codex dispatches, or twice-failed implementation/check issues."
---
# Orchestration

## Parallel writers and `swarm`

Isolate 2+ concurrent modules with disjoint files; never share paths across writers. Skip worktrees and `workspace: "share"` `swarm` workers for single-stream writes, review, research, batch checks, or quick fixes.

- Git repos: use `swarm` (`share`/`branch`) or worktree slots `wt-1`/`wt-2` (confirm idle clean slot; save receipts/logs outside; `git reset --hard <baseline>` and `git clean -fd` inside slot only; remove at end; merge and verify before `kill`).
- Non-Git dirs: disjoint writers without shared locks may use `inherit`; readers use `inherit`. Children lack MCP/hooks: call `scripts/dispatch.mjs`. `@verifier` is internal only.

## Failed dispatches and retries

- Run `await_command` (`WaitMsBeforeAsync: 500`) and stop; never poll or kill active runners. On Windows CLI, omit `--async` and run sync `dispatch.mjs` in background.
- Retry failed runs with `--force` (overrides 300s cooldown), escalate per `routing-profile.md`, or ask after 3 attempts.
- On twice-failed implementation or check failures, send a read-only `scene=plan` or `research` subagent with both failures.
- Typed replies: stop affected work on revocation; restate negations, conditions, or ambiguity.
