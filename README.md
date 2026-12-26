# Gemini Advisor

**A four-stage swimlane workflow for Antigravity (`agy`), combining native AGY scheduling, non-blocking one-time reminders, and the `codex` dual-mode MCP/CLI runner.**

`gemini-advisor` pairs Antigravity's native execution modes (direct sessions, `Orchestrator`, and conditional multi-module `swarm`) with the GPT family (`gpt-6.3-astra`) across three structured Codex scenes (`plan`, `work`, `review`). See [ADR 0009](docs/adr/0009-reminders-not-refusals-and-surface-alignment.md) for the current reminder-first design.

## Four-stage swimlane & native AGY modes

1. **Frame & decide**: Bounded lookups run directly; wide reads or unclear-root-cause troubleshooting delegate to parallel `research` (`Model="flash"`, task `Role`) or a read-only `self` subagent (DB/network/scripts). Follow the [delegation card](plugins/gemini-advisor/skills/orchestration/delegation-card.md).
2. **Plan & approve**: Show ownership and reviewers (`Unit:` lines or `| Unit | Who | Reviewer | Basis |` table) and put dispatch/review calls in `exit_plan_mode`. Features, cross-module changes, and `work` dispatches confirm the table once via `ask_question` (typed replies read by main agent). Blind dual-track `codex` `scene=plan` is default for decision gates 1–3 unless waived. User declarations (including waivers) override defaults.
3. **Execute by unit**:
   - **Inline `self`**: Serial clear-spec UI, small edits, and integration.
   - **Isolated `worker`**: Writable `self` subagent (`Model="pro"`) for 2+ parallel non-Codex or noisy work; summary includes all final report fields.
   - **Codex `work` / `Orchestrator` / `/swarm`**: Disjoint backend work via async `scene=work`; `exit_plan_mode` has zero format gate; `/swarm` isolates 2+ disjoint writable modules (`share`/`branch` in Git; `inherit` non-Git without shared locks) using `gemini-4-hydrogen[high]` shell bridges. `@verifier` is internal only.
4. **Verify & close**: Tier 1 runs contract verification inside `run-codex.mjs` in implement mode only; Tier 2 inspects scoped diffs and `changed_files`; Tier 3 self-reviews small edits and defaults features, cross-module, multi-file behavior edits, or costly-error risks to batch-end cross-vendor review unless waived (Gemini edits to `advisor_review`, Codex edits to readonly Gemini subagent `Model="pro"`, splitting `files` by author on mixed edits; stop if user-named reviewer is unavailable, log and proceed if default). Always report **run status**, **verification result**, and **verdict** separately.

Use `wt-1` and `wt-2` for Git worktree isolation of concurrent disjoint writes. Never create worktrees or shared swarm workers for single-stream writes, post-write reviews, batch checks, serial wrap-up or quick fixes.

The main agent reclassifies [review findings](plugins/gemini-advisor/skills/orchestration/scenes/review.md) by user impact and frequency. Only confirmed blockers trigger rework; allow up to 2 reworks per review cycle (initial + 2 re-reviews, escalating if blockers remain on round 3), and stop earlier if 2 fixes fail the same root cause.

## Codex scenes & dual-mode runner

The bundled routing profile ([`routing-profile.md`](plugins/gemini-advisor/skills/orchestration/routing-profile.md)) and scene template frontmatter configure three scenes anchored to `gpt-6.3-astra`:

| Scene | Mode | Default | Escalation (optional) |
|---|---|---|---|
| `plan` | `report` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |
| `work` | `implement` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |
| `review` | `report` | `gpt-6.3-astra[medium]` | `gpt-6.3-astra[high*, xhigh]` |

`tests/test_routing_defaults.py` verifies parity across `routing-profile.md`, scene template frontmatter, and `run-codex.mjs` known models. Twice-failed diagnosis uses a read-only `plan` contract or read-only subagent.

- **Thin stdio MCP server (`codex`)**: Configured via [`mcp_config.json`](plugins/gemini-advisor/mcp_config.json) and [`mcp-server.mjs`](plugins/gemini-advisor/scripts/mcp-server.mjs), exposing `advisor_dispatch`, `advisor_review`, `advisor_status` (requires `cwd`; optional `spec_hash`), and `advisor_doctor`. Accepts string or `string[]` for `files`, `interfaces`, `constraints`, and `verification`; defaults to `async: true`, falling back cleanly on `async: false` timeout (50s).
- **Zero-dep CLI (`dispatch.mjs` & `wait-receipt.mjs`)**: `--cwd` defaults to the current directory; `--files`, `--images`, and `--verification` are repeatable (run `--help` for flags). `review` with `files` collects per-file diff (nearest `.git` upward per file); without `files`, collects whole-tree diff under `cwd` plus untracked non-ignored files (or notes outside Git to pass `files`). Returns separated `run_status`, `verification_summary`, and `verdict` (including `recent_receipts`).
- **Three refusal classes only**: Nested lane recursion (`GEMINI_ADVISOR_LANE_ACTIVE=1`, never bypassed by `--force`), 300s failure cooldown (`--force`/`force: true` overrides), and invalid or conflicting inputs (reported by the runner).
- **Lenient execution**: Type coercions, title normalization, off-list `model`/`effort`/`service_tier` passthrough (unknown `model` without `effort` omits `-c model_reasoning_effort`), no stale-reuse refusal, and no hard round cap (resumed reviews keep `=== Round <n> ===`). Warnings surface via CLI stderr and async JSON `warnings`; `work` omitting `verification` runs silently and reports `verification_summary.status = "none_unverified"` at completion. Report scenes never execute `verification` commands and explain how to pass existing results.
- **Gemini review dial**: `gemini-4-hydrogen[high]` (routine `Model="flash"`) and `gemini-helium[xhigh]` (deep `Model="pro"`), declared outside `## Codex scenes` in `routing-profile.md`.

## Lifecycle hooks and rules

Zero `PreToolUse` hooks exist; no hook refuses a tool call or permanently blocks finishing.

- **`SessionStart` (`hooks/session-start.py`)**: Injects [`delegation-card.md`](plugins/gemini-advisor/skills/orchestration/delegation-card.md) on parent sessions (skips subagents via `conversationId != rootConversationId` and `GEMINI_ADVISOR_SKIP_CARD=1`), prunes workspace `.gemini-advisor/{receipts,running}/` older than 30 days (protecting pending-referenced receipts/logs), and independently prunes `~/.gemini-advisor/reminded/` older than 30 days (skipping symlinks/reparse points).
- **`PostInvocation` (`hooks/judgment-reminder.py`)**: After a successful deliverable `write_file`/`edit_file` (correlated with `GENERIC` result, skipping failed/exempt/subagent writes), injects a one-time `gemini-advisor judgment reminder:` system message when the latest judgment is `who=self` (deduped per `(step_index, raw_line)`) or missing (once per session).
- **`Stop` (`hooks/receipt-reminder.py`)**: When a `.gemini-advisor/pending/*.json` spec lacks a `complete` receipt and fresh `<180s` running marker (ignoring approvals, reviews, `REJECT`, `continuationActive=true`, and non-`NO_TOOL_CALL` stops), emits one merged `continue` reminder (`gemini-advisor receipt reminder:`) per `(norm_root, spec_hash, state)` with runnable retry commands and a warning not to touch other sessions' specs.
- **Fallback rules (`rules/AGENTS.md`)**: Minimal always-loaded guidance when cards slide out of context or hooks are unavailable.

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

- **Antigravity (`agy`)** `1.6.1+` (supporting `SessionStart`, `PostInvocation`, and `Stop` hooks).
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
python3 tests/test_routing_defaults.py
python3 tests/test_doc_hygiene.py
python3 tests/test_hook_launcher.py
python3 tests/test_session_start.py
python3 tests/test_judgment_reminder.py
python3 tests/test_receipt_reminder.py
python3 tests/test_dispatch.py
python3 tests/test_runner_contract.py
python3 tests/test_runner_lifecycle.py
python3 tests/test_mcp_server.py
node tests/test_runner_lifecycle_windows.cjs
node tests/test_hooks_windows.cjs
```
