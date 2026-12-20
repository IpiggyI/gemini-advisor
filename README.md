# Gemini Advisor

**A four-stage swimlane workflow for Antigravity (`agy`), combining native AGY scheduling with the `codex` dual-mode MCP/CLI runner.**

`gemini-advisor` pairs Antigravity's native execution modes (direct sessions, `Orchestrator`, and conditional multi-module `swarm`) with the GPT family (`gpt-6.3-astra`) across four structured Codex scenes (`plan`, `check`, `work`, `review`). Forked originally from [`DannyMac180/fable-advisor`](https://github.com/DannyMac180/fable-advisor) / [`IpiggyI/fable-advisor`](https://github.com/IpiggyI/fable-advisor); see [ADR 0001](docs/adr/0001-agy-swarm-and-codex-dual-lane-fork.md) and [ADR 0004](docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md).

## Four-stage swimlane & native AGY modes

1. **Frame & decide**: Bounded lookups run directly; wide multi-file exploration delegates to native `invoke_subagent(TypeName="research")` with `Model="flash"` and a task-specific `Role`. Follow the [decision gate](plugins/gemini-advisor/skills/orchestration/delegation-card.md).
2. **Plan & approve**: For work worth a lane dispatch, risking behaviour if skipping cross-vendor review, or when unsure, start from a numbered table: a `Plan-ID: P<n>` line plus a 3-column Markdown table (`| 单元 | 执行方 | 依据 |` or `| Unit | Who | Basis |`, optional 4th column `范围`/`Files`). Edits start after the user replies `批准 P<n>` (case-insensitive `p`, or whole-message bare `批准` / `豁免，批准`); `撤销 P<n>` (or `撤销 p<n>`) revokes it. Small edits where neither question applies run after one `Unit: fix who=self basis=copy fix` line via the host-layer small-edit channel (blocked on missing/unreadable transcripts, same-turn revokes, unapproved `Plan-ID:` tables, and active `work` locks). High-risk changes use blind dual-track planning (`Plan: complex` + 12-hex `Codex: <12-hex>` referencing a complete `scene=plan` receipt).
3. **Execute by unit**:
   - **Direct session**: The main agent edits under an approved `self` coding unit. Active `work` contracts lock their `spec_files` (plus any explicit delegated ranges in the table); after a `work` receipt completes while the table is open, the main agent may patch its returned `spec_files`.
   - **`Orchestrator`**: `exit_plan_mode` does not approve. `plan-gate.py` validates table declarations outside code fences and allows commit-handoff plans once the table is closed.
   - **`/swarm`**: Conditionally authorized for 2+ non-overlapping writable modules (`share`/`branch` in Git repos; `inherit` allowed for disjoint non-Git writes without shared locks), using `gemini-4-hydrogen[high]` for lightweight shell bridge workers driving `scripts/dispatch.mjs`. `@verifier` runs internal swarm checks only and does not close the gate.
4. **Verify & close**: Tier 1 contract verification runs inside `run-codex.mjs`; Tier 2 inspects scoped `spec_files` and `changed_files` digests; Tier 3 enforces opposite-vendor review with non-empty file scope per carrier: `self`/`swarm` changes and R3 patches (including GBK/command edits) go to Codex `advisor_review` (freezing raw-byte `review_sha256`), and `work` units go to readonly Gemini `invoke_subagent` (reading `Verdict:`/`Blocking:` from the subagent log). Merge concurrent disjoint `work` units into one review covering their file union. Turn ends may suspend while an active review subagent or fresh runner marker is in flight; commits and final closure stay blocked until accepted or waived with `豁免验收`.

Use `wt-1` and `wt-2` for Git worktree isolation of concurrent disjoint writes. Never create worktrees or shared swarm workers for single-stream writes, post-write reviews, batch checks, serial wrap-up or quick fixes. Even in a dirty tree, start new contracts with clean target files. Rework can retain prior edits.

The main agent reclassifies [review findings](plugins/gemini-advisor/skills/orchestration/scenes/review.md) by user impact and frequency. Only blocking findings trigger rework. Suggestions are optional and rare items stay documented. Stop patching if the same mechanism blocks twice. Delivery allows three attempts per contract in a session. The main agent disputes a blocker by giving evidence in the round 2 objective. Two non-`ACCEPT` verdicts on either review carrier in one approval cycle stop edits and reviews, referring remaining blockers to the user.

## Codex scenes & dual-mode runner

The bundled routing profile ([`routing-profile.md`](plugins/gemini-advisor/skills/orchestration/routing-profile.md)) configures four scenes anchored to `gpt-6.3-astra`:

| Scene | Mode | Default | Escalation (requires `escalate_reason`) |
|---|---|---|---|
| `plan` | `report` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |
| `check` | `report` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |
| `work` | `implement` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |
| `review` | `report` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |

Omitted model and effort independently use the scene defaults. Any deviation, including `low` or out-of-profile values, requires safe identifiers and a non-empty `escalate_reason`. Codex CLI determines availability. Pass a concise 6–14 char Chinese `title` (topic + action, no paths; omitting derives up to 24 chars from the objective after stripping common English boilerplate).

- **Thin stdio MCP server (`codex`)**: Configured via [`mcp_config.json`](plugins/gemini-advisor/mcp_config.json) and [`mcp-server.mjs`](plugins/gemini-advisor/scripts/mcp-server.mjs), exposing `advisor_dispatch`, `advisor_review`, `advisor_status` (requires non-empty `cwd`), and `advisor_doctor`. Validates arguments against `inputSchema.properties` (rejecting unknown keys), defaults to `async: true`, and falls back cleanly on `async: false` timeout without terminating background work.
- **Zero-dep CLI (`dispatch.mjs` & `wait-receipt.mjs`)**: Supports `--async`, `--plan-id`, `--unit-names`, `--images`, per-file review diff collection (nearest `.git` upward per file, content for untracked/non-Git/outside files, raw-byte `review_sha256` freeze for non-UTF-8 files, `<deleted>` marker blocking `no_diff: true`), `spec.files` SHA-256 digests for `scene=work`, unique `dispatch_id`, and 12-hex short-prefix non-polling waits (`WaitMsBeforeAsync: 500`). Required for `swarm` child workers where MCP is unavailable.
- **Gemini review dial**: `gemini-4-hydrogen[high*, xhigh]` (routine `Model="flash"`, deep `Model="pro"`), declared outside `## Codex scenes` in `routing-profile.md`.
- **Session reuse & cooldown**: Reuse prior Codex sessions within `1 hour` of `lane_finished_at` via `resume_session_id` (or pass `allow_stale_reuse_reason`). Startup stalls or unavailable CLI trigger a `300s` cooldown in `~/.gemini-advisor/cooldown.json` (override with `--force`).

## Lifecycle hooks and rules

- **`SessionStart` (`hooks/session-start.py`)**: Injects [`delegation-card.md`](plugins/gemini-advisor/skills/orchestration/delegation-card.md) on parent sessions (skips subagents via `conversationId != rootConversationId` and `GEMINI_ADVISOR_SKIP_CARD=1`) and prunes `.gemini-advisor/running/` and unreferenced `.gemini-advisor/receipts/` files older than 7 days (skipping symlinks).
- **`PreToolUse(exit_plan_mode)` (`hooks/plan-gate.py`)**: Validates 3/4-column Markdown assignment tables (and legacy single-line fallback) outside code fences, 4 merge headings + unique 12–64 hex `Codex:` receipt on `Plan: complex`, consistency with the approved table, commit-handoff allowance on closed tables, host-layer tableless single-line `who=self` small-edit allowance (only on `no_approved_plan` with clean turn state and no active `work` lock conflict), and hard stops after 2 non-`ACCEPT` verdicts.
- **`PreToolUse(write_file|edit_file)` (`hooks/edit-gate.py`)**: Exempts subagents and coordination/temp/outside/external-running-marker paths. On `no_approved_plan`, allows host-verified single-line `who=self` small-edit declarations (including succeeded `exit_plan_mode` handoffs) unless the transcript is missing/unreadable, the turn contains a revoke or unapproved `Plan-ID:` table, or the target hits an active `work` lock. Otherwise denies unapproved writes, active `work` locks, tables without a `self` coding unit, and hard-stops after 2 non-`ACCEPT` verdicts.
- **`PreToolUse(run_command|call_mcp_tool)` (`hooks/command-gate.py`)**: Blocks `sleep`/`while`/`until`/`pgrep` polling wrappers on runner scripts, denies `git commit` or `git push` while approval cycles remain open or hit review cap, and blocks further `advisor_review` MCP calls after two non-`ACCEPT` verdicts on either carrier (with shell/`findstr` fast-paths).
- **`Stop` (`hooks/receipt-gate.py`)**: Allows suspension while an active review subagent or fresh runner marker is in flight; otherwise continues the turn once for orphaned pending specs, unreadable review evidence, open approval cycles, or review cap reached.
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
python3 tests/test_gate_core_replay.py
python3 tests/test_gemini_adapter.py
python3 tests/test_session_start.py
python3 tests/test_plan_gate.py
python3 tests/test_edit_gate.py
python3 tests/test_command_gate.py
python3 tests/test_receipt_gate.py
node tests/test_runner_lifecycle_windows.cjs
node tests/test_hooks_windows.cjs
```
