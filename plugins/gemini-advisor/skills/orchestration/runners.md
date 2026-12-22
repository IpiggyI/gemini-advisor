# Codex runners

## MCP `codex`

- `advisor_dispatch`: `plan`, `work`, `review`.
- `advisor_review`: read-only. `files` diffs nearest `.git`; omitted diffs `cwd` tree + untracked non-ignored.
- `advisor_status`: needs `cwd`; optional `spec_hash` (omit for pending, running, `recent_receipts`).
- `advisor_doctor`: checks binaries, `routing-profile.md`, scenes, auth, cooldown.

Default `async: true`; `async: false` returns `await_command` at 50s.

## CLI fallback

```bash
node "<plugin-root>/scripts/dispatch.mjs" --scene work --objective "Fix parser" --files parser.py --verification "python3 test_parser.py" --async
```

`--cwd` defaults to cwd; `--files`/`--images`/`--verification` repeat (`--help`). Use 6-14 char Chinese `title`. Run `await_command` (`WaitMsBeforeAsync: 500`), then stop; never poll.

## Execution notes

`--force` overrides 300s cooldown. `work` omits `verification` silently and reports `none_unverified`. Pass existing check results in `constraints`/`objective` for report scenes, not `verification`.

## Acceptance

Read receipt JSON, logs, and `run_status`/`verification_summary`/`verdict`. `work` hashes `spec.files` for `changed_files` (non-Git safe).
