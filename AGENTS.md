# gemini-advisor

An Antigravity (`agy`) plugin combining native AGY execution (direct sessions, `Orchestrator`, conditional multi-module `swarm`) with a three-scene Codex workflow (`plan`, `work`, `review`) backed by a local zero-dependency stdio MCP server (`mcp_config.json`, server `codex`), shared CLI runners (`scripts/dispatch.mjs`, `scripts/wait-receipt.mjs`, `scripts/run-codex.mjs`), and non-blocking hooks (`session-start.py`, `compaction-card.py`, `receipt-reminder.py`). See [ADR 0009](docs/adr/0009-reminders-not-refusals-and-surface-alignment.md), [ADR 0010](docs/adr/0010-code-over-prose-text-self-check-and-manual-tables.md), and [ADR 0011](docs/adr/0011-four-swimlane-isolation-default-review-and-rework-cap.md).

## Agent skills

### Issue tracker

Issues and specs live as markdown under `.scratch/<feature-slug>/`, tracked in-repo. See `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`) plus terminal state `resolved`, recorded as a `Status:` line in each issue file. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `CONTEXT.md` and `docs/adr/` at the repo root. `docs/adr/` is the only decision store. See `docs/agents/domain.md`.

### Plugin release & local update

Write the version manual (`docs/manuals/<version>.html`) → version bump (`plugins/gemini-advisor/plugin.json`) → validate with `agy plugin validate plugins/gemini-advisor --strict --json` → commit and push to `origin` → install/update via `agy plugin install` on WSL and Windows. See `docs/agents/plugin-release.md`.

### User routing profile

The profile ships inside the plugin: `plugins/gemini-advisor/skills/orchestration/routing-profile.md`, with its Chinese translation as the mirror twin `docs/zh/skills/orchestration/routing-profile.md`. Scene templates declare their default and escalation dials in YAML frontmatter, verified against the profile table and the GPT series in `codex-models.mjs` by `tests/test_routing_defaults.py`.

Edit that file (a deliverable under `plugins/gemini-advisor/**`), update the matching scene frontmatter and Chinese twin, validate and run budget/parity/routing/wording tests, then release and reinstall (see "Plugin release & local update"). A changed cell updates the declaration date in the profile's first paragraph.

### Delegation boundary by artifact class

- **Deliverables**: `plugins/gemini-advisor/**`, `tests/**`, `README.md`, `docs/zh/**`, `docs/manuals/**`.
- **Coordination artifacts**: `.scratch/**`, `docs/adr/**`, `CONTEXT.md`, `AGENTS.md`, `docs/agents/**`, `.agent-discuss/**`, `.gemini-advisor/**`, and the `version` field in `plugins/gemini-advisor/plugin.json`.

Per `delegation-card.md`, hooks never refuse tool calls or permanently block finishing: `SessionStart` (`session-start.py`) injects the self-contained card, `PreInvocation` (`compaction-card.py`) re-injects it once after each `CHECKPOINT` compaction when missing, and `Stop` (`receipt-reminder.py`) reminds once per pending spec and state. Plan approval uses `ask_question` once over the `| Unit | Who | Reviewer | Basis |` table for new features and cross-module changes (typed replies read by the main agent). User declarations in session or repo instructions (including explicit review waivers) override conflicting defaults.

See [ADR 0011](docs/adr/0011-four-swimlane-isolation-default-review-and-rework-cap.md) for the slimmed 9-file layout and four-swimlane division: serial clear-spec edits (UI included) stay inline; wide reading, code you will not edit, or unknown causes in code go to `research` (`Model="flash"`); multi-command or high-output work (network, database, scripts, build-test loops, parallel disjoint parts) goes to `worker` (`invoke_subagent(TypeName="self", Model="pro", Workspace="inherit")`) returning conclusions, `file:line`, all report fields, and long output in a file; fixed-interface backend, algorithm, or data modules go to async `codex` (`scene=work`). Parallel disjoint modules may invoke native `swarm` (`share`/`branch` in Git repos; `inherit` allowed in non-Git directories without shared locks). Use `wt-1` and `wt-2` only for concurrent disjoint Git worktree writes. Do not create worktrees or shared swarm workers for a single writer, post-write review, batch checks, serial wrap-up or quick fixes.

Small edits get self-review. Features, cross-module, multi-file behavior edits, or costly-error risks (data loss, auth, billing, irreversible writes) default to batch-end cross-vendor review unless waived: Gemini edits go to `advisor_review`, Codex edits go to a read-only Gemini `research` subagent (`Model="Gemini Neon (XHigh)"`, fallback `Model="pro"`), and mixed edits split `files` by author (stop if user-named reviewer is unavailable; log and proceed if a default one is). Apply the [review rubric](plugins/gemini-advisor/skills/orchestration/scenes/review.md). Fix only confirmed blockers and report other unfixed findings; allow up to two reworks per review cycle (or stop earlier after two failed fixes for one cause), escalating to the user after that. Follow [periodic review](docs/agents/periodic-review.md) every one to two weeks.

### Chinese mirror of runtime docs

Every `plugins/gemini-advisor/**/*.md` (including `rules/`, `skills/orchestration/`, and `scenes/`) has a Chinese twin at the same relative path under `docs/zh/`. A change to a runtime `.md` updates its twin in the same commit. `python3 tests/test_zh_mirror.py` checks one-to-one existence (not content). The mirror is repo-only and does not ship.

### Wording of shipped text

Text that ships under `plugins/gemini-advisor/**`, together with its `docs/zh/**` twins, states settled results: the rules and facts its reader acts on. This covers prose, rule files, skill descriptions, scene templates, manifest and hook descriptions, code comments, and user-facing messages. Rationale and history belong in coordination artifacts:
- what the text lists or omits, why a file exists, and which rule replaced which → an ADR;
- retired names → `_Avoid_` in `CONTEXT.md`;
- dated observations and unverified status → the task file or ADR.

`python3 tests/test_shipped_wording.py` fails on known phrasings of this kind; a pass does not prove the rule as a whole.

### Canonical notation for model declarations

Every artifact writes models and dials in canonical form with no note on loose original spelling:
- a GPT model as its series `luna`, `sol` or `astra`, with no version ([ADR 0012](docs/adr/0012-codex-series-session-reuse-and-report-summary.md)); a Gemini model as its full id in the routing profile's anchor list (`gemini-4-hydrogen`). A full `gpt-…` id is written only where the version itself matters: code, tests, receipts and records of what ran;
- dials as `model[a*, b]` (`CONTEXT.md`, "拨盘"); a multi-effort dial without `*` gets it on the first listed effort, and a single-effort dial takes no `*`.

Verbatim quotes of the user in specs and discussion records stay as written.

`python3 tests/test_shipped_wording.py` checks shipped files and `README.md`: every dial uses an anchored name and canonical brackets, every routing-profile scene table cell is an anchored name, no known loose model name appears, and no legacy lane identifiers leak into `plugins/` or `docs/zh/`.

### Code over prose, budgets, and doc hygiene

Every shipped rule has one home (see [ADR 0010](docs/adr/0010-code-over-prose-text-self-check-and-manual-tables.md)); deterministic checks and diagnostics live in code, so Tier 3 prose review does not block on prose omitting code-enforced branches. Character caps in `tests/test_context_budget.py` (including `README.md` at 9,000 chars) are set before trimming and are never raised from measurements. Run `python3 tests/test_doc_hygiene.py` to check `.scratch/` layout, `Status:` lines, disallowed tracked attachments, and relative links in repo docs/manuals. Run [session residue audit](docs/agents/session-residue-audit.md) periodically to clear stale prose.
