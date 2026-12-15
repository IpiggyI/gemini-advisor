# Gemini Advisor

**A four-stage swimlane workflow for Antigravity (`agy`), combining native AGY scheduling with the `codex` dual-mode MCP/CLI runner.**

`gemini-advisor` pairs Antigravity's native execution modes (direct sessions, `Orchestrator`, and conditional multi-module `swarm`) with the GPT family (`gpt-6.3-astra`) across four structured Codex scenes (`plan`, `check`, `work`, `review`). Forked originally from [`DannyMac180/fable-advisor`](https://github.com/DannyMac180/fable-advisor) / [`IpiggyI/fable-advisor`](https://github.com/IpiggyI/fable-advisor); see [ADR 0001](docs/adr/0001-agy-swarm-and-codex-dual-lane-fork.md) and [ADR 0004](docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md).

## Four-stage swimlane & native AGY modes

1. **Frame & decide**: Bounded lookups run directly; wide multi-file exploration delegates to native `invoke_subagent(TypeName="research")` with `Model="flash"` and a task-specific `Role`. Follow the [decision gate](plugins/gemini-advisor/skills/orchestration/delegation-card.md).
2. **Plan & approve**: Every deliverable change starts from a numbered table: a `Plan-ID: P<n>` line plus unit assignments (`Unit: <name> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] [files=<paths>] basis=<reason>`). Edits start after the user replies `批准 P<n>`; `撤销 P<n>` revokes it. High-risk changes use blind dual-track planning (`Plan: complex` + `codex` `scene=plan` receipt).
3. **Execute by unit**:
   - **Direct session**: The main agent edits under an approved `who=self` unit. Files listed by delegated units stay with their lane; after the lane returns and while the table is open, the main agent may patch the files it changed.
   - **`Orchestrator`**: `exit_plan_mode` does not approve. `plan-gate.py` checks the plan's `Unit:` lines and rejects plans that conflict with the approved table.
   - **`/swarm`**: Conditionally authorized for 2+ non-overlapping writable modules (`workspace: "share"`), using `gemini-4-hydrogen[high]` for lightweight shell bridge workers driving `scripts/dispatch.mjs`.
4. **Verify & close**: Tier 1 contract verification runs inside `run-codex.mjs`; Tier 2 inspects diffs; Tier 3 routes session changes through `advisor_review` (`scene=review`). Commits and turn ends require every change since the session baseline to be covered: an `ACCEPT` review of the current file versions, a matching receipt when the only coding unit is `scene=work`, or the user's `豁免验收`.

Use `wt-1` and `wt-2` for concurrent disjoint writes. Never create worktrees or shared swarm workers for single-stream writes, post-write reviews, batch checks, serial wrap-up or quick fixes. Even in a dirty tree, start new contracts with clean target files. Rework can retain prior edits. Verify the contract's `Files` against the starting state.

The main agent reclassifies [review findings](plugins/gemini-advisor/skills/orchestration/scenes/review.md) by user impact and frequency. Only blocking findings trigger rework. Suggestions are optional and rare items stay documented. Stop patching if the same mechanism blocks twice. Delivery allows three attempts per contract in a session. The main agent disputes a blocker by giving evidence in the round 2 objective. Review stops after two rounds with outstanding blockers referred to the user.

## Codex scenes & dual-mode runner

The bundled routing profile ([`routing-profile.md`](plugins/gemini-advisor/skills/orchestration/routing-profile.md)) configures four scenes anchored to `gpt-6.3-astra`:

| Scene | Mode | Default | Escalation (requires `escalate_reason`) |
|---|---|---|---|
| `plan` | `report` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |
| `check` | `report` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |
| `work` | `implement` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |
| `review` | `report` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |

Omitted model and effort independently use the scene defaults. Any deviation, including `low` or out-of-profile values, requires safe identifiers and a non-empty `escalate_reason`. Codex CLI determines availability. Omit `title` to derive a readable session name from the objective.

- **Thin stdio MCP server (`codex`)**: Configured via [`mcp_config.json`](plugins/gemini-advisor/mcp_config.json) and [`mcp-server.mjs`](plugins/gemini-advisor/scripts/mcp-server.mjs), exposing `advisor_dispatch`, `advisor_review`, `advisor_status`, and `advisor_doctor`. Defaults to `async: true`, falling back cleanly on `async: false` timeout without terminating background work.
- **Zero-dep CLI (`dispatch.mjs` & `wait-receipt.mjs`)**: Supports `--async`, `--images`, automatic `review` git diff collection against the session baseline, compact truncated output, and non-polling wait semantics (`WaitMsBeforeAsync: 500`). Required for `swarm` child workers where MCP is unavailable.
- **Session reuse & cooldown**: Reuse prior Codex sessions within `1 hour` of `lane_finished_at` via `resume_session_id` (or pass `allow_stale_reuse_reason`). Startup stalls or unavailable CLI trigger a `300s` cooldown in `~/.gemini-advisor/cooldown.json` (override with `--force`).

## Lifecycle hooks and rules

- **`SessionStart` (`hooks/session-start.py`)**: Injects [`delegation-card.md`](plugins/gemini-advisor/skills/orchestration/delegation-card.md) on parent sessions (skips subagents via `conversationId != rootConversationId` and `GEMINI_ADVISOR_SKIP_CARD=1`) records each repository's session baseline (nested repositories included) in `.gemini-advisor/state/`, and prunes `.gemini-advisor/` files older than 7 days (preserving active pending specs and the current baseline, skipping symlinks, keeping read logs for 30 days).
- **`PreToolUse(exit_plan_mode)` (`hooks/plan-gate.py`)**: Enforces `Unit:` declarations, `scene=` on `who=codex`, 4 merge headings + `Codex: <spec_hash>` receipt on `Plan: complex`, and consistency with the approved table.
- **`PreToolUse(write_file|edit_file)` (`hooks/edit-gate.py`)**: Exempts subagents and coordination/temp/outside paths. Denies deliverable writes until the user approves the current `Plan-ID` table, then denies files delegated through `files=` and tables without a `who=self` coding unit. Retries stay denied.
- **`PreToolUse(run_command)` (`hooks/command-gate.py`)**: Blocks `sleep`/`while`/`until`/`pgrep` polling wrappers on runner scripts and denies `git commit` or `git push` while session changes lack coverage (with zero-fork shell fast-path).
- **`Stop` (`hooks/receipt-gate.py`)**: Continues the turn once when `.gemini-advisor/pending/` specs lack `complete` receipts and have no fresh `.gemini-advisor/running/` marker (`< 180s`), or when session changes lack coverage.
- **`PreToolUse(read_file|view_file)` (`hooks/read-gate.py`)**: Always allows. Records read sizes and two candidate large-read rules in `.gemini-advisor/state/read-budget/` for later calibration.
- **Fallback rules (`rules/AGENTS.md`)**: Minimal always-loaded reminders when cards slide out of context or hooks are unavailable.

## Install

Install directly from GitHub (Linux, macOS, WSL, and Windows):

```bash
agy plugin install https://github.com/IpiggyI/gemini-advisor
```

Or validate and install from a local checkout:

```bash
agy plugin validate plugins/gemini-advisor --strict --json
agy plugin install ./plugins/gemini-advisor
```

## Requirements

- **Antigravity (`agy`)** `1.5.30+` (with built-in `swarm` enabled for parallel module workflows).
- **Python 3** for lifecycle hooks (all hooks fail open if Python is missing).
- **Codex lane**: Node ≥ 20 and authenticated [OpenAI Codex CLI](https://github.com/openai/codex) (`codex login`) driving `gpt-6.3-astra`. Add `.gemini-advisor/` to target repositories' `.gitignore`.

## Development & tests

Run the [read-only periodic review](docs/agents/periodic-review.md) every one to two weeks.

```bash
agy plugin validate plugins/gemini-advisor --strict --json
python3 tests/test_zh_mirror.py
python3 tests/test_shipped_wording.py
python3 tests/test_context_budget.py
python3 tests/test_gate_list_parity.py
python3 tests/test_runner_contract.py
python3 tests/test_runner_lifecycle.py
python3 tests/test_dispatch.py
python3 tests/test_mcp_server.py
python3 tests/test_session_start.py
python3 tests/test_plan_gate.py
python3 tests/test_edit_gate.py
python3 tests/test_command_gate.py
python3 tests/test_receipt_gate.py
node tests/test_runner_lifecycle_windows.cjs
node tests/test_hooks_windows.cjs
```
