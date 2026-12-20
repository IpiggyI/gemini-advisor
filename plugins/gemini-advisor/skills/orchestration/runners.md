# Codex runners

## MCP server `codex`

Arguments are validated against `inputSchema.properties`; unknown keys fail (use `resume_session_id`, never `session_id`).
- `advisor_dispatch` runs `plan`, `check`, `work`, or `review`. Include verification commands for `work`, plus optional `plan_id` and `unit_names`.
- `advisor_review` runs read-only review on `files`. It finds the nearest `.git` upward per file for `git diff <base_ref|HEAD> -- <file>`; untracked, unborn, non-Git and outside files attach content. Invalid UTF-8 emits an encoding diagnostic; raw-byte `review_sha256` stays frozen. Deletions record `<deleted>` and block `no_diff: true`.
- `advisor_status` requires non-empty `cwd`; accepts full 64-hex or unique 8-12-hex `spec_hash` prefix.
- `advisor_doctor` checks prerequisites, profile, templates and auth file presence without inference.

Prefer the default `async: true`. With `async: false`, after 50s the tool returns `running_in_background` and `await_command`.

## CLI fallback

```bash
node "<plugin-root>/scripts/dispatch.mjs" --scene work --cwd . --objective "Fix parser" --files parser.py --verification "python3 test_parser.py" --async
```

Prefer a 6-14 char Chinese `title` (topic + action, no paths; hard limit: single line <=80 chars). Omitting derives <=24 chars from objective. Supports `--plan-id`, `--unit-names`, `--images`.

Run `await_command` (`wait-receipt.mjs`, 12-hex prefix) with `WaitMsBeforeAsync: 500`, then end the turn. Never poll.

## Acceptance and recovery

Read `.gemini-advisor/receipts/<spec_hash>.json`, verification logs and `next_action`. Each dispatch assigns a unique `dispatch_id` before hashing. `scene=work` computes `changed_files` from pre/post SHA-256 digests of `spec.files` (works in non-Git directories).

Reuse `codex_session_id` via `resume_session_id` within 1 hour of `lane_finished_at` (else start fresh or pass `allow_stale_reuse_reason`). Review resumes prefix `=== Round 2 ===` after one completed review; approval-cycle review caps are enforced by hooks.

Startup stalls or unavailable Codex trigger a 300s cooldown; pass `force: true` or `--force` only after fixing the cause.
