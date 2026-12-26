# gemini-advisor

An Antigravity (`agy`) plugin combining native AGY execution (direct sessions, `Orchestrator`, conditional multi-module `swarm`) with a three-scene Codex workflow (`plan`, `work`, `review`) backed by a local zero-dependency stdio MCP server (`mcp_config.json`, server `codex`), shared CLI runners (`scripts/dispatch.mjs`, `scripts/wait-receipt.mjs`, `scripts/run-codex.mjs`), and non-blocking one-time reminder hooks (`session-start.py`, `judgment-reminder.py`, `receipt-reminder.py`). See [ADR 0009](docs/adr/0009-reminders-not-refusals-and-surface-alignment.md) for the reminder-first architecture and [ADR 0010](docs/adr/0010-code-over-prose-text-self-check-and-manual-tables.md) for code-over-prose text self-checks and manual baselines.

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

The profile ships inside the plugin: `plugins/gemini-advisor/skills/orchestration/routing-profile.md`, with its Chinese translation as the mirror twin `docs/zh/skills/orchestration/routing-profile.md`. Scene templates declare their default and escalation dials in YAML frontmatter, verified against the profile table and `run-codex.mjs` known models by `tests/test_routing_defaults.py`.

Edit that file (a deliverable under `plugins/gemini-advisor/**`), update the matching scene frontmatter and Chinese twin, validate and run budget/parity/routing/wording tests, then release and reinstall (see "Plugin release & local update"). A changed cell updates the declaration date in the profile's first paragraph.

### Delegation boundary by artifact class

- **Deliverables**: `plugins/gemini-advisor/**`, `tests/**`, `README.md`, `docs/zh/**`, `docs/manuals/**`.
- **Coordination artifacts**: `.scratch/**`, `docs/adr/**`, `CONTEXT.md`, `AGENTS.md`, `docs/agents/**`, `.agent-discuss/**`, `.gemini-advisor/**`, and the `version` field in `plugins/gemini-advisor/plugin.json`.

Per `SKILL.md`, hooks never refuse tool calls or permanently block finishing: `PostInvocation` (`judgment-reminder.py`) reminds once per `who=self` line (or once if missing) after a successful deliverable write, and `Stop` (`receipt-reminder.py`) reminds once per pending spec and state. Plan approval uses `ask_question` once over the `| Unit | Who | Reviewer | Basis |` table (typed replies read by the main agent). User declarations in session or repo instructions (including explicit review waivers) override conflicting defaults.

See [ADR 0011 (draft)](docs/adr/0011-four-swimlane-isolation-default-review-and-rework-cap.md) for the four-swimlane division under local validation: serial clear-spec UI/small edits and integration stay inline with `self`; unclear-root-cause troubleshooting uses parallel `research` (code) or read-only `self` subagent (DB/network/scripts); disjoint independent backend/fixed-contract work routes concurrently to async `codex` (`scene=work`); 2+ parallel non-Codex or noisy trial-and-error units isolate into writable `worker` (`invoke_subagent(TypeName="self", Model="pro", Workspace="inherit")`) whose summary carries all final report fields. Parallel disjoint modules may invoke native `swarm` (`share`/`branch` in Git repos; `inherit` allowed in non-Git directories without shared locks). Use `wt-1` and `wt-2` only for concurrent disjoint Git worktree writes. Do not create worktrees or shared swarm workers for a single writer, post-write review, batch checks, serial wrap-up or quick fixes.

Small edits get Tier 1-2 self-review. Features, cross-module, multi-file behavior edits, or costly-error risks (data loss, auth, billing, irreversible writes) default to batch-end cross-vendor review unless waived: Gemini edits go to `advisor_review`, Codex edits go to a read-only Gemini subagent (`Model="pro"`), and mixed edits split `files` by author (stop if user-named reviewer is unavailable; log and proceed if a default one is). Apply the [review rubric](plugins/gemini-advisor/skills/orchestration/scenes/review.md). Only confirmed blockers trigger rework; allow up to two reworks per review cycle (initial review + two re-reviews), escalate to the user if blockers remain on round 3, and stop earlier if two fixes fail the same root cause. Follow [periodic review](docs/agents/periodic-review.md) every one to two weeks.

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
- models as the full id in the routing profile's anchor list (`gpt-6.3-astra`, `gemini-4-hydrogen`);
- dials as `model[a*, b]` (`CONTEXT.md`, "拨盘"); a multi-effort dial without `*` gets it on the first listed effort, and a single-effort dial takes no `*`.

Verbatim quotes of the user in specs and discussion records stay as written.

`python3 tests/test_shipped_wording.py` checks shipped files and `README.md`: every dial uses an anchored id and canonical brackets, every routing-profile scene table cell is an anchored id, no known loose model name appears, and no legacy lane identifiers leak into `plugins/` or `docs/zh/`.

### Code over prose, budgets, and doc hygiene

Every shipped rule has one home (see [ADR 0010](docs/adr/0010-code-over-prose-text-self-check-and-manual-tables.md)); deterministic checks and diagnostics live in code, so Tier 3 prose review does not block on prose omitting code-enforced branches. Character caps in `tests/test_context_budget.py` (including `README.md` at 9,000 chars) are set before trimming and are never raised from measurements. Run `python3 tests/test_doc_hygiene.py` to check `.scratch/` layout, `Status:` lines, disallowed tracked attachments, and relative links in repo docs/manuals. Run [session residue audit](docs/agents/session-residue-audit.md) periodically to clear stale prose.
