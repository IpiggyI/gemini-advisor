# Gemini Advisor

**A four-stage swimlane workflow for Antigravity (`agy`), pairing a self-contained delegation card, non-blocking hooks, and the `codex` dual-mode MCP/CLI runner.**

`gemini-advisor` combines native AGY execution (direct sessions, `Orchestrator`, conditional multi-module `swarm`) with the newest `astra` model across three Codex scenes (`plan`, `work`, `review`). See [ADR 0009](docs/adr/0009-reminders-not-refusals-and-surface-alignment.md), [ADR 0010](docs/adr/0010-code-over-prose-text-self-check-and-manual-tables.md), and [ADR 0011](docs/adr/0011-four-swimlane-isolation-default-review-and-rework-cap.md).

## Four-stage swimlane & native AGY modes

Normal dispatch needs only the injected [delegation card](plugins/gemini-advisor/skills/orchestration/delegation-card.md) (9 shipped Markdown files, `7,500`-char cap). Load `SKILL.md` only for parallel writers, `swarm`, failed dispatches, or twice-failed implementation/checks.

1. **Delegate heavy work**: Name writable files or state none; mark guesses "to verify"; ask for `file:line` conclusions, every fact you will report, and long output in a file.
   - **`research` (`Model="flash"`)**: Wide reading, code you will not edit, or unknown causes in code (no network).
   - **`worker` (`self` subagent, `Model="pro"`, `Workspace="inherit"`)**: Network, DB, or script work; build-and-test loops.
   - **`advisor_dispatch` `scene=work`**: Fixed-interface backend, algorithm, or data modules (`verification` commands optional). Stops if work must overturn a stated fact not marked "to verify".
   - **Inline `self`**: Serial, clear edits, UI included.
2. **Plan & approve**: For new features or cross-module changes, include a `| Unit | Who | Reviewer | Basis |` table and exact dispatch/review calls in the plan and confirm once via `ask_question`. Typed replies: stop revoked work; restate negations, conditions, or ambiguity. Single-module `work` needs no extra prompt. Architecture, data migration, public interface, or overturning a settled plan starts `scene=plan` blind dual-track first (finish your draft before reading and comparing). Only the user relaxes acceptance criteria; user words and repo instructions override the card.
3. **Execute & isolate**: Use `swarm` (`share`/`branch` in Git; `inherit` non-Git without shared locks) or fixed worktree slots `wt-1`/`wt-2` outside the main tree only for 2+ concurrent disjoint writable modules. Never create worktrees or shared swarm workers for single-stream writes, reviews, research, batch checks, or quick fixes. Internal swarm checks (`@verifier`) do not replace cross-vendor review.
4. **Review & close**: After checks pass, batch-end review features, cross-module or multi-file behavior edits, or risks to data, access, billing, or irreversible writes unless waived: `advisor_review` reads Gemini's edits; a `research` subagent (`Model="Gemini Neon (XHigh)"`, fallback `Model="pro"`) following [`scenes/review.md`](plugins/gemini-advisor/skills/orchestration/scenes/review.md) reads Codex's; split `files` by author. Stop if a user-named reviewer is unavailable; else note and proceed. Fix only confirmed blockers and report other unfixed findings (five always-blocking harms stay `Blocking` even when rare). After two reworks, or two failed fixes for one cause, ask the user. Report **run status**, **verification result**, and **verdict** separately.

## Codex scenes & dual-mode runner

The routing profile ([`routing-profile.md`](plugins/gemini-advisor/skills/orchestration/routing-profile.md)) and scene frontmatter configure three scenes anchored to the GPT series `astra`; a dispatch takes the newest visible model in Codex's list, and a full `gpt-…` id is used as written:

| Scene | Mode | Default | Escalation (optional) |
|---|---|---|---|
| `plan` | `report` | `astra[medium]` | `astra[high*, xhigh]` |
| `work` | `implement` | `astra[medium]` | `astra[high*, xhigh]` |
| `review` | `report` | `astra[medium]` | `astra[high*, xhigh]` |

`tests/test_routing_defaults.py` checks parity across `routing-profile.md`, scene frontmatter, the GPT series in `codex-models.mjs`, and the explicit Gemini review model name in EN/ZH delegation cards. Twice-failed implementation or check failures run a read-only `scene=plan` or `research` subagent with both failures.

- **Thin stdio MCP server (`codex`)**: Configured via [`mcp_config.json`](plugins/gemini-advisor/mcp_config.json) and [`mcp-server.mjs`](plugins/gemini-advisor/scripts/mcp-server.mjs), exposing `advisor_dispatch`, `advisor_review`, `advisor_status` (requires `cwd`; optional `spec_hash`), and `advisor_doctor`. Accepts string or `string[]` for `files`, `interfaces`, `constraints`, and `verification`; defaults to `async: true` with 50s fallback on `async: false`.
- **Zero-dep CLI (`dispatch.mjs` & `wait-receipt.mjs`)**: Run `--help` for flags (covers `--force` cooldown override and Windows sync background usage). `review` with `files` diffs nearest `.git` per file; without `files`, diffs whole tree under `cwd` plus untracked non-ignored files.
- **Three refusal classes only**: Nested lane recursion (`GEMINI_ADVISOR_LANE_ACTIVE=1`), 300s failure cooldown (`--force`/`force: true` overrides), and invalid or conflicting inputs.
- **Lenient execution**: Type coercions, title normalization, off-list model/effort passthrough, no stale-reuse refusal, and no hard round cap. After a review, `next_action` names the session to continue for another round; from the third round on it says to stop and ask you. A continued session keeps its model and effort. A series that cannot be resolved stops the run with `model_unresolved`. A `work` summary carries the worker's report with its gaps whole. `work` without `verification` reports `verification_summary.status = "none_unverified"`. Report scenes never run `verification` commands.
- **Gemini subagents** (outside `## Codex scenes`): cross-vendor review `gemini-4-neon[xhigh]` (`Model="Gemini Neon (XHigh)"`, fallback `Model="pro"`); research `gemini-4-hydrogen[high]` (`Model="flash"`); writable `worker` `gemini-helium[xhigh]` (`Model="pro"`).

## Lifecycle hooks and rules

No `PreToolUse` hook exists; no hook refuses a tool call or permanently blocks finishing.

- **`SessionStart` (`hooks/session-start.py`)**: Injects [`delegation-card.md`](plugins/gemini-advisor/skills/orchestration/delegation-card.md) on parent sessions (skips subagents and `GEMINI_ADVISOR_SKIP_CARD=1`), prunes workspace `.gemini-advisor/{receipts,running}/` older than 30 days (protecting pending-referenced files), and independently prunes `~/.gemini-advisor/reminded/` older than 30 days (skipping symlinks/reparse points).
- **`PreInvocation` (`hooks/compaction-card.py`)**: Re-injects the delegation card once after each `CHECKPOINT` compaction when missing (same exemptions and exclusive marker store).
- **`Stop` (`hooks/receipt-reminder.py`)**: Emits one merged `continue` reminder (`gemini-advisor receipt reminder:`) per `(norm_root, spec_hash, state)` for `.gemini-advisor/pending/*.json` lacking a `complete` receipt and fresh `<180s` running marker.
- **Fallback rules (`rules/AGENTS.md`)**: Minimal pointer to `delegation-card.md`.

## Install

```bash
agy plugin install https://github.com/IpiggyI/gemini-advisor
```

Or validate and install from a local checkout:

```bash
agy plugin validate plugins/gemini-advisor --strict --json
agy plugin install ./plugins/gemini-advisor
```

## Requirements

- **Antigravity (`agy`)** `1.6.1+` (`SessionStart`, `PreInvocation`, and `Stop` hooks).
- **Python 3** for lifecycle hooks (fail open if missing).
- **Codex lane**: Node ≥ 20 and authenticated [OpenAI Codex CLI](https://github.com/openai/codex) (`codex login`) driving GPT models. Add `.gemini-advisor/` to target repositories' `.gitignore`.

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
python3 tests/test_compaction_card.py
python3 tests/test_receipt_reminder.py
python3 tests/test_dispatch.py
python3 tests/test_runner_contract.py
python3 tests/test_runner_lifecycle.py
python3 tests/test_mcp_server.py
node tests/test_runner_lifecycle_windows.cjs
node tests/test_hooks_windows.cjs
```
