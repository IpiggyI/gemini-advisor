# Codex runners

## MCP server `codex`

- `advisor_dispatch` takes a scene and objective. Include verification commands for `work`.
- `advisor_review` runs read-only review. It diffs each repository against its session baseline (else `HEAD`) plus untracked non-coordination files; `base_ref` diffs only the root repository. Set `no_diff: true` to supply your own evidence. An inline `diff --git` skips auto-diff unless a base is explicit.
- `advisor_status` shows running tasks, cooldown and receipts, optionally by `spec_hash`.
- `advisor_doctor` checks prerequisites, profile, templates and auth file presence without inference.

Both dispatch tools default to `async: true`. With `async: false`, after 50s the tool returns `running_in_background` and `await_command` while the worker continues.

## CLI fallback

```bash
node "<plugin-root>/scripts/dispatch.mjs" --scene work --cwd . --objective "Fix parser" --files parser.py --verification "python3 test_parser.py" --async
```

Omit `title` for a label from the first substantive objective line (up to 40 code points). Explicit titles take up to 80 on one line. Attach images via `images` or repeated `--images`.

Run the returned `await_command` (`scripts/wait-receipt.mjs`) via `run_command` with `WaitMsBeforeAsync: 500`. End the turn for reactive wakeup. Never wrap runners in polling loops.

## Acceptance and recovery

Read `.gemini-advisor/receipts/<spec_hash>.json`, verification logs and `next_action`. In dirty trees compare `git diff HEAD -- <Files>` and `git status --porcelain -- <Files>` against the contract baseline. Inspect new files. Neither `changed_files` nor `no_diff` identifies this delivery.

Pass `codex_session_id` as `resume_session_id` within 1 hour of `lane_finished_at`. Later, start fresh or give `allow_stale_reuse_reason`. On review resume, `dispatch.mjs` counts completed review receipts for the session in this workspace. After one it prefixes the objective with `=== Round 2 ===`. After two it refuses further review. Failures do not count.

Startup stalls or unavailable Codex trigger a 300s cooldown. Resolve the cause before overriding with `force: true` or `--force`.
