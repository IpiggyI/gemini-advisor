# The runner — the codex lane

Read this before the first runner run. The main agent drives the GPT family (`gpt-6.2-sol`, `gpt-6.2-astra`) directly through the deterministic runner `scripts/run-codex.mjs`, which requires the [OpenAI Codex CLI](https://github.com/openai/codex) and Node. The runner serves the `worker` role in `implement` mode and the read-only `advisor` role in `report` mode (`explorer` runs on the `agy` lane; see "Report mode" below).

## 0. The route and the preamble reach the lane

The runner reads the preamble its `mode` names — `lane-preamble.md` for `implement`, `lane-preamble-report.md` for `report` (resolved relative to its own directory, `<plugin-root>/scripts/`) — and prepends it verbatim to the lane prompt, ahead of the five parts. A missing preamble for the current mode makes the runner exit non-zero before spawning anything — the executor-side contract is never silently dropped. A runner's route is its spec: the keys `role`, `tier` and `basis`, with the dial from `model` and `effort` (section 1).

## 1. Write the spec

In `implement` mode, start from a clean working tree — `git status --porcelain` empty. The runner detects the lane's changes with `git status`, so pre-existing dirt makes an empty run look like work (see `no_diff` below).

Write the five-part spec as JSON to `.gemini-advisor/pending/<slug>.json` in the target repo:

```json
{
  "objective": "…", "files": ["…"], "interfaces": "…", "constraints": "…",
  "verification": ["…shell command…"],
  "role": "worker", "tier": "crux", "basis": {"kind": "key-difficulty", "ref": "…"},
  "model": "gpt-6.2-astra", "effort": "medium", "service_tier": "fast", "idle_timeout_sec": 600
}
```

The route keys are required:

- `role` — `implement` mode takes `worker`; `report` mode takes `advisor`.
- `tier` — `mainstay`, `crux` or `rescue`. The runner rejects `same-model`: same-model dispatch is an `agy`-lane dial.
- `basis` — `{"kind": …, "ref": …}`, required above `mainstay` and optional at it: a kind SKILL.md accepts for the role and tier, and a non-empty `ref`.
- The dial, `model` with `effort`, sits in the profile's `Antigravity candidates` cell for that role and tier. The codex runner checks the effective dial: an omitted `model` or `effort` counts as its omission default below.

A spec whose route fails these checks is rejected as `spec_invalid` before the CLI starts. The checks verify that a basis is present and well formed, while its truth stays the main agent's judgment.

The tuning fields are optional and fail-loud — an out-of-range value or unknown top-level key is rejected as `spec_invalid`, never silently coerced. The receipt records the values the runner submitted to the CLI.

- `model` — `gpt-6.2-astra` (default), `gpt-6.2-sol`, `gpt-6-astra`, or `gpt-6.1-sol`; the codex catalog is a static whitelist, so any other name is `spec_invalid`.
- `effort` — `model_reasoning_effort`: `low | medium | high | xhigh | max`. When omitted, the runner submits a per-model default: `gpt-6.2-astra` / `gpt-6-astra` → `medium`, `gpt-6.2-sol` / `gpt-6.1-sol` → `high`; these are the runner's omission defaults rather than the profile's defaults. Which dial a task gets is the fill table's call.
- `title` — optional; verbatim plain text. The runner writes the first prompt line as `[车道] ` followed by the title; when the title is absent, the slug (the spec file's basename without `.json`) takes its place. The CLI's session list shows this line as the session name, and the marker tells a lane session apart from an ordinary one. The user is its reader: the title is a noun phrase in the user's language, made only of words that describe the session goal, with no numbers or punctuation, at most 12 Chinese characters or 6 English words excluding the marker, for example "Token renewal API". Every other detail goes in the five parts.
- `service_tier` — omit for Codex's own default; `"fast"` is Codex's speed mode: about 1.5× faster at about 2.5× the ChatGPT credit consumption, with no loss of intelligence. It does not apply on API-key billing.
- `profile` — omit by default; set it only when the user explicitly asks for a Codex profile. The runner passes `--profile <name>` right after `exec`, so Codex layers `$CODEX_HOME/<name>.config.toml` (for example, the provider that profile names) on top of the base config, on fresh and resumed runs alike.
- `idle_timeout_sec` — the silence deadline (default 600 s): how long after the *last* event a stalled CLI child is killed. A lane that keeps emitting events runs as long as it takes; only silence is cut, and that path skips verification, so a lane cut here loses its verification evidence entirely.
- `timeout_sec` — an optional absolute cap on the whole run; no default, so omitting it leaves the run uncapped. Set it only when the current request sets a time limit; a value from a project memory or note does not count.
- `resume_session_id` — a prior codex session id; see "Rework tickets" below.
- `mode` — `implement` (default) or `report`; see "Report mode" below.

**No model switch.** The runner never switches models. A failure before a session exists (`preparation_stalled`, or `codex_failed` with no session id yet) is tried once and reported: the receipt carries that error class, with `model_requested` and `model_used` both the requested model. The main agent re-routes it per the re-routing rule in [SKILL.md](SKILL.md).

## 2. Run the runner

This skill's base directory is `<plugin-root>/skills/orchestration`, so the runner lives two levels up:

```bash
node "<plugin-root>/scripts/run-codex.mjs" --spec .gemini-advisor/pending/<slug>.json --cwd "$(pwd)"
```

## 3. Wait for the runner in Antigravity

The lane is done when the **runner process exits** — never when the event stream merely pauses, and never when a sleep timer expires.

Completion evidence is the pending file disappearing or the receipt appearing under `.gemini-advisor/receipts/`.

Two ways to run via `run_command`:

- **Foreground short run.** Set `WaitMsBeforeAsync: 10000` (the tool ceiling is 10,000 ms) for specs expected to finish within a few seconds; if it still runs past 10 seconds, the harness backgrounds it automatically and wakes the session when it exits.
- **Background run (recommended for most `worker` and `advisor` specs).** Set `WaitMsBeforeAsync: 500` and `IsDaemon: false`, then go on with independent work or end the turn. Antigravity's reactive wakeup resumes the session as soon as the task exits; judge the receipt then. The receipt gate lets the turn end while the runner's marker is fresh.

Write no wait loop of your own: no `sleep`, `while`, `until`, `pgrep`, or polling `manage_task{Action:"status"}` in a loop. Re-reading the log file does not replace waiting for task completion. For parallel codex contracts, start each runner in its own `run_command` call in one turn (with separate `--cwd` directories for concurrent writers).

While it works, the runner keeps a running marker at `.gemini-advisor/running/<spec_hash>.json` (runner, pid, spec path, start time, phase `preparing | cli | verifying`, event count, `session_id`) and refreshes it every 60 seconds. Each refresh also writes one progress line to stderr, such as `[run-codex] running 4m00s; phase cli; 132 events; last event 0m12s ago`. The runner deletes the marker on every exit it observes; a marker not refreshed for 180 seconds belongs to a dead runner. A runner started on a spec whose marker is fresh exits with status 1, without a receipt and without starting the CLI: a spec has at most one runner at a time.

After the CLI process exits, the runner stops its execution timers and allows up to two seconds for inherited output pipes to drain. It then releases any remaining pipes, records a diagnostic, and continues to verification and the receipt using the observed exit status. Preflight, Git checks, and verification commands use the same drain bound; this does not impose a runtime limit on a verification command that is still running.

Timeouts and interrupts stop the CLI's process tree in two steps on POSIX: the runner sends SIGINT to the CLI's process group, so the CLI can end its turn and close its session record, and sends SIGKILL only if the group is still alive after a five-second grace period. An independent cleanup deadline starts before the first signal: seven seconds on POSIX, the grace period plus two seconds, and two seconds on Windows; once the CLI exits, its pipes get at most two more seconds. Windows `taskkill` has its own two-second runtime limit and two-second cleanup bound. A failed kill cannot leave either wait pending forever. If the diagnostic says exit was not observed, confirm and stop the surviving process before resuming or dispatching another writer; the failure receipt does not prove tree cleanup.

Letting the runner finish is always cheaper than killing it. The CLI child is spawned detached, in its own process group, so it survives a signal aimed at the runner's process group. The runner traps SIGTERM and SIGINT, stops the child tree as described above and writes an `interrupted` receipt — whereas `manage_task{Action:"kill"}` or `SIGKILL` can leave the CLI child running and editing the repo with no receipt written.

The codex lane has no channel for a message while it runs: the runner hands the prompt over once. To correct one mid-run, stop its runner with `kill <pid>` using the `pid` in its running marker: that sends SIGTERM and lets the interrupt path finish, which takes up to seven seconds when the CLI does not exit on SIGINT. Then delete the old pending spec and queue the corrected contract with `resume_session_id` set to the `interrupted` receipt's `codex_session_id`; the lane resumes with its context.

The idle deadline detects only silence: a lane that keeps emitting events without making progress is not cut by it, and without `timeout_sec` no other clock caps it. While a long lane runs in the background, the main agent checks it between other work by reading its latest progress line and the working tree's changes; such a check does not replace waiting for the runner's exit. A lane can search, analyse or run tests for a long stretch without changing a file, so a stretch with no change is not by itself a runaway; it prompts the main agent to read the lane's latest output in `$CODEX_HOME/sessions/<YYYY>/<MM>/<DD>/rollout-<timestamp>-<session id>.jsonl` (`$CODEX_HOME` defaults to `~/.codex`). The record to read is the one whose session id equals the marker's `session_id`. A fresh codex marker carries `null` until the first refresh after the runner reads the id from the CLI's event stream, and a resumed codex lane carries its `resume_session_id` from the start. While `session_id` is `null`, the main agent does not stop the lane based on a guessed record. Only when that output shows the lane repeating itself without progress does the main agent stop its runner with `kill <pid>`, as described above.

## 4. Judge the receipt

The runner prints the receipt to stdout and writes it to `.gemini-advisor/receipts/<spec_hash>.json`:

- `error_class` — `complete | spec_invalid | codex_unavailable | preparation_stalled | idle_timeout | timeout | interrupted | codex_failed | verification_failed | no_diff | unexpected_diff | empty_report | git_status_failed`.
- `codex_session_id` — bound to the spawned process's event stream, immune to concurrent-session mix-ups; on a resumed run it equals the resumed id.
- `model_requested`, `model_used`, `fallback_reason` (always null), `resumed_from` (null when none), `end_to_close_ms` (terminal event to natural process close; null when the terminal event was not seen or pipes were forcibly released — a diagnostic rather than a gate), `max_idle_ms` (the longest gap between consecutive events on the CLI's stream, measured from child spawn to the last event; null when no event was observed — a diagnostic rather than a gate: after an `idle_timeout` it says whether the idle deadline was too tight, on a clean run how much headroom was left), `idle_timeout_sec` and `timeout_sec` (the values actually in force; `timeout_sec` null when the run was uncapped). Three layers: `model_requested` is the value the spec asked for; `model_used` and `effort` are the values the runner submitted to the CLI; the runner does not read the CLI's run events for the configuration it actually executed, so that stays unknown — when you cite a receipt's model or effort, write "submitted, not observed".
- `dirty_baseline` — `true` when the pre-run `git status --porcelain` was non-empty, `false` when it was empty, `null` when that pre-run `git status` itself failed (the run continues). Recorded in both modes.
- `role`, `tier` and `basis` — the route as the spec submitted it. `lane_finished_at` — the time the CLI process exited, recorded before the runner's verification; it is the time source for the reuse window (see "Rework tickets").
- `changed_files`, plus each verification command's actual `exit_code`, its `output_tail` (the last 2,000 characters of its combined output), and its `output_log`: the path, relative to `--cwd`, of `.gemini-advisor/receipts/<spec_hash>.verification-<n>.log`, which holds that command's complete output; `null` when the runner could not write the file.

On `complete` the runner deletes the pending spec itself.

`no_diff` means `files` was non-empty and nothing changed in `implement` mode; the pending file stays. On an ordinary spec that is a silent no-op — investigate. On a rework ticket it is the expected answer when the lane finds the defect does not reproduce: read the report, delete the pending file, and say so. `git_status_failed` means the runner could not determine what changed in `implement` mode; it is not `complete`. Report mode does not raise it: a failed post-run `git status` leaves `changed_files` empty and keeps the recorded `dirty_baseline`, then `empty_report` and `complete` are decided as usual.

`idle_timeout` and `timeout` mean a clock cut the lane rather than indicating that its work is wrong — and because both paths skip verification, the receipt carries no verification evidence to judge. The cut session's data is intact on disk, so the clean recovery within the reuse window (see "Rework tickets") is a rework ticket carrying that receipt's session id in `resume_session_id`: the lane resumes and finishes its own verification. Hand-verifying a cut lane's working tree yourself is not the recovery path.

The runner runs the contract's check list, `verification`, itself after the CLI exits, and the receipt's output from that run is the contract's evidence. The lane is told to run, before it exits, each listed command it has not seen pass since its last relevant edit, because a failure the lane fixes in its own session costs less than a rework round; a cheap check therefore runs twice. Read a failed check's cases from its `output_log` and re-run only those; re-running the list to see what failed repeats the most expensive step. A `complete` receipt is evidence for its own contract — never acceptance of it, and never of the task.

Codex-lane acceptance = `error_class: complete`, a non-null `codex_session_id`, verification output you can spot-check against the working tree, **and** the diff passes the tiered acceptance in [SKILL.md](SKILL.md). A missing or non-complete receipt is not done. Tier 3 is the advisor's acceptance shape; which fill answers it is the fill table's row for the advisor.

Add `.gemini-advisor/` to the target repo's `.gitignore` — receipts embed command output. Receipts are keyed by spec hash, so parallel runner invocations with distinct spec files don't collide on the receipt — while two executors in one working tree overwrite each other's edits, and distinct pending file names are not isolation. A pick-the-stronger-diff race needs one isolated working directory per contestant (`git worktree add` for `codex`, or `workspace: "share"` / `"branch"` for an `agy` contestant), each holding its own pending spec and receiving its own receipt when running `codex`, with the runner's `--cwd` pointing at that worktree. Contracts that run at the same time get the same isolation: each `codex` contract runs in its own working directory (`git worktree add`), with the runner's `--cwd` pointing into it. A worktree's `.gemini-advisor/receipts/` holds its receipts and verification logs, so save them elsewhere before removing the worktree.

### The receipt gate (`hooks/receipt-gate.py`)

The receipt is mechanically enforced: a plugin `Stop` hook (the **receipt gate**) blocks stopping with `decision: "continue"` while any spec under `.gemini-advisor/pending/` lacks a `complete` receipt and has no fresh running marker. A fresh marker lets the turn end, because the harness wakes the session when the backgrounded runner exits. If you abandon or re-route a pending task, delete its pending file and say so explicitly — never leave the gate as the only record. The gate enforces the receipt's existence; you still judge its content.

## Rework tickets

A rework ticket is a new five-part pending file that carries `resume_session_id` — the `codex_session_id` from the run being reworked. The runner invokes `codex exec resume <id>`, so the lane keeps the context it already paid for; the receipt records `resumed_from` and its session id equals the resumed one. Objective = the defect, Files = the original scope, Verification = the smallest runnable check covering the failing cases and the fix's reach — omit any fix prescription inside (shape in [SKILL.md](SKILL.md)). When the rework ticket also fails, attribution decides (SKILL.md "Escalation"): a contract gap keeps `resume_session_id` under a corrected contract, within the rework limit (SKILL.md "Session reuse"); a capability failure is a raise to the next tier per the SKILL.md ladder, in a fresh session — omit `resume_session_id`, and give the takeover contract the original contract, the prior lane's report, and its receipt.

Every reuse of a lane session happens only within the lane's reuse window (SKILL.md "Session reuse"; the values are in the routing profile's "Session reuse windows"). For the `codex` lane, that time source is the receipt's `lane_finished_at`. Never use a receipt's `finished_at`: it is recorded after verification. Past the window or the rework limit, omit `resume_session_id` and dispatch a fresh session at the same tier and dial, carrying the defect, the original contract, the prior report and the receipt.

## Report mode

`mode` is an optional key on the codex runner: `implement` (the default, the semantics described above) or `report`. Report mode dispatches the read-only `advisor` role to the GPT family without expecting a diff:

- The CLI runs with a read-only tool set (`--sandbox read-only`); `files` is the read scope and may be empty; `verification` may be empty.
- The CLI is briefed by `lane-preamble-report.md` rather than `lane-preamble.md`.
- An unchanged working tree is the normal outcome and is `complete`; the receipt additionally carries `mode` and `report` (the CLI's final message, which is the lane's answer).
- A working tree that was clean at start and dirty after the run is the error class `unexpected_diff`, never `complete`: a read-only role that wrote is a failure. When `dirty_baseline` is `true`, `unexpected_diff` is skipped; `empty_report` and `complete` are decided as usual, and `changed_files` still records the post-run observation. The read-only tool set is then the only guard.
- A post-run `git status` failure is not `git_status_failed` in report mode. `dirty_baseline` stays whatever the pre-run check recorded (`null` when that check also failed, as on a tree with no git repo). `empty_report` and `complete` are decided as usual. The read-only tool set is the write guard.
- A collected report text that is empty or whitespace-only is the error class `empty_report`, never `complete`: a read-only role that said nothing has not answered. The pending spec is kept. This still applies when git is unavailable.
- Precedence in report mode: `unexpected_diff` (a tree the lane dirtied) first, then `empty_report`, then `complete`. `git_status_failed` is absent from this sequence.
- The receipt gate applies as usual: a report-mode pending spec without a `complete` receipt blocks stopping like any other.

An unknown `mode` value is `spec_invalid`. The pending/receipt flow, the wait protocol, and `resume_session_id` are unchanged.

## Dispatch, not probes

Never pre-probe Codex auth state or run speculative `codex exec` pings before routing: route the spec and let the runner's receipt decide — `codex_unavailable` triggers the re-routing rule in [SKILL.md](SKILL.md). The most a pre-flight may check is binary presence (`which codex`).
