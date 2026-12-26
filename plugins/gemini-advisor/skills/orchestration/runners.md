# Codex runners

## MCP `codex`

- `advisor_dispatch`: `plan`/`work`/`review`.
- `advisor_review`: read-only; `files` diffs nearest `.git`, else `cwd` + untracked non-ignored.
- `advisor_status`: optional `spec_hash` (else pending, running, `recent_receipts`).
- `advisor_doctor`: binaries, `routing-profile.md`, scenes, auth, cooldown.

All except `advisor_doctor` require `cwd`. Default `async: true`; `async: false` returns `await_command` at 50s.

## CLI fallback

```bash
node "<plugin-root>/scripts/dispatch.mjs" --scene work --objective "Fix" --files a.py --verification "pytest" --async
```

`--cwd` defaults to cwd; `--files`/`--images`/`--verification` repeat (`--help`). Use 6-14 char Chinese `title`. Run `await_command` (`WaitMsBeforeAsync: 500`) and stop; never poll. On Windows, omit `--async` and run sync `dispatch.mjs` as a background task instead.

## Notes

`--force` overrides 300s cooldown. `work` without `verification` reports `none_unverified`. Report scenes put checks in `constraints`/`objective`, not `verification`.

## Acceptance

Read receipt JSON, logs, `run_status`/`verification_summary`/`verdict`. `work` hashes `spec.files` for `changed_files` (non-Git safe).
