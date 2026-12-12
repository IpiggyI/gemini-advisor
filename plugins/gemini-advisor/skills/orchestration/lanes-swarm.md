# Native `/swarm` Coordination (`lanes-swarm`)

Invoke native `swarm` conditionally when work decomposes cleanly into two or more non-overlapping writable modules that benefit from parallel isolated workspaces.

## Boundary vs Orchestrator & Subagents

- Single-stream tasks or sequential edits: stay inline (`who=self`) or in `Orchestrator` turn flow — do not spawn a `swarm`.
- Read-only broad search across multiple files: use `invoke_subagent(TypeName="research")` — do not use `swarm` for pure reading.
- Parallel independent writable modules (`2+` disjoint file sets): launch `swarm` workers with isolated workspaces.

## Setup, Workspaces & Overview Board

1. Initialize the Swarm Overview (`swarm{action: "title"}` and `plan.json` task board layout when using `/swarm` coordinator pane conventions) with concrete disjoint file ownership in each brief.
2. Always set `workspace: "share"` (or `"branch"`) for writable workers so concurrent edits never contend in the main tree; keep `workspace: "inherit"` only for read-only verifiers.
3. Prefer `gemini-4-hydrogen[high]` (`model: "gemini-4-hydrogen-high"`) for lightweight shell bridge workers that coordinate builds or invoke `scripts/dispatch.mjs`.

## Calling Codex from Swarm Child Workers

`swarm` child workers have MCP tools blocked (`call_mcp_tool` unavailable) and do not trigger workspace plugin hooks. When a `swarm` worker needs GPT analysis or Codex work, it invokes `scripts/dispatch.mjs` via `run_command`:

```bash
node "<plugin-root>/scripts/dispatch.mjs" \
  --scene work \
  --cwd . \
  --objective "Implement module B per interface spec" \
  --files "src/mod_b.py" \
  --verification "python3 -m pytest tests/test_mod_b.py" \
  --async
```

Then run `wait-receipt.mjs` from the returned `await_command` with `WaitMsBeforeAsync: 500` and end the turn for reactive wakeup.

## Integration & Tier 3 Closure

1. Never call `swarm{action: "kill"}` until every worker's `share`/`branch` edits are cleanly merged or integrated into the coordinator workspace and verified (`kill` destroys the isolated workspace permanently).
2. After integrating all parallel modules, `@coordinator` runs one unified `advisor_review` (`scene=review`) on the combined repository diff and closes any blocking findings before reporting completion.
