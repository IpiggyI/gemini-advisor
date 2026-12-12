# Codex Execution & Runners (`codex` MCP & CLI)

Reach GPT models (`gpt-6.3-astra`) via the local `codex` MCP server or the zero-dependency CLI scripts (`dispatch.mjs` + `wait-receipt.mjs`). Default dial is `gpt-6.3-astra[medium]`; raising to `gpt-6.3-astra[high]` or `gpt-6.3-astra[xhigh]` requires a non-empty `escalate_reason`.

## Thin MCP Tools (`codex` server)

All four tools accept optional `cwd`, `timeout_sec`, `idle_timeout_sec`, and session attribution (`_injected_conv_id` injected automatically by `command-gate.py`):

1. **`advisor_dispatch`** — Dispatch any scene (`plan`, `check`, `work`, `review`).
   - Required: `scene`, `objective` (`work` also requires non-empty `verification` commands).
   - Default `async: true`: returns `{ ok, mode: "async", status, spec_hash, pending_path, running_marker, receipt_path, await_command }` immediately.
   - Optional `async: false`: waits up to `50s`; if still running, returns `status: "running_in_background"` with `await_command` without terminating the worker.
2. **`advisor_review`** (read-only) — Shortcut for `scene: "review"`. Auto-collects `git diff <base_ref>` (default `HEAD`) plus untracked non-state files unless `no_diff: true` or `objective` already contains `diff --git`.
3. **`advisor_status`** (read-only) — Inspect `.gemini-advisor/` active markers, cooldown, and recent receipts, or query a single `spec_hash`.
4. **`advisor_doctor`** (read-only) — Verify `node`, `codex --version`, `git --version`, Python runtime, `routing-profile.md`, scene templates, auth file presence, and cooldown state. Read-only and never runs `codex exec` probes.

## CLI Fallback (`dispatch.mjs` & `wait-receipt.mjs`)

Subagents or `swarm` child workers without MCP access invoke the shared CLI entry:

```bash
node "<plugin-root>/scripts/dispatch.mjs" \
  --scene <plan|check|work|review> \
  --cwd <repo> \
  --objective "<task>" \
  [--objective-file <path>] \
  [--files a.py,b.py] \
  [--interfaces "..."] [--constraints "..."] \
  [--verification "cmd1"] \
  [--images screenshot.png] \
  [--diff HEAD] [--no-diff] \
  [--model gpt-6.3-astra --effort high --escalate-reason "..."] \
  [--resume <session_id> --allow-stale-reuse-reason "..."] \
  [--async] [--force]
```

Wait for an `--async` dispatch using the returned `await_command`:

```bash
node "<plugin-root>/scripts/wait-receipt.mjs" --spec-hash <hash> --cwd <repo>
```

Run `wait-receipt.mjs` with `WaitMsBeforeAsync: 500` in `run_command` and end the turn to wait for completion. Never wrap runner scripts in `sleep`/`while`/`until`/`pgrep` polling loops. `wait-receipt.mjs` exits `0` when the receipt lands (outputting truncated compact JSON), `1` on invalid args or missing task, `2` if the running marker exceeds `180s` stale threshold or vanishes without a receipt, and `124` on `--timeout-sec`.

## Receipts, Reuse Window & Diagnostics

Receipts live at `.gemini-advisor/receipts/<spec_hash>.json` (logs at `<spec_hash>.verification-<n>.log`). Key fields:
- `error_class`: `"complete"`, `"verification_failed"`, `"no_diff"`, `"unexpected_diff"`, `"empty_report"`, `"codex_failed"`, `"codex_unavailable"`, `"preparation_stalled"`, `"idle_timeout"`, `"timeout"`, `"interrupted"`, `"spec_invalid"`, `"git_status_failed"`.
- `reason` / `next_action`: actionable recovery instruction (`null` on `"complete"`), including observed `max_idle_ms` on `idle_timeout` or stray PID warning if child termination was unobserved.
- `verdict`, `blocking_count`, `suggestion_count`: structured findings parsed from `review` reports (supports English and Chinese section headings).
- `codex_session_id` & `lane_finished_at`: pass `resume_session_id` within `1 hour` of `lane_finished_at`; outside `1 hour`, start a fresh session or provide `allow_stale_reuse_reason`.

## Visual Evidence & Cooldown

- Pass screenshots or diagrams via `images` (`advisor_dispatch`/`advisor_review`) or repeatable/comma-separated `--images` in `dispatch.mjs`. Paths must refer to existing regular files and pass cleanly through `--image=<abs_path>`.
- Startup stalls or unavailable `codex` activate a `300s` cooldown in `~/.gemini-advisor/cooldown.json`. Pass `force: true` / `--force` to override after resolving the root blocker.
- Log live feedback or false-positive notes via: `python3 "<plugin-root>/scripts/flag.py" "<note>"`.
