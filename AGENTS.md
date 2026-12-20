# gemini-advisor

An Antigravity (`agy`) plugin combining native AGY execution (direct sessions, `Orchestrator`, conditional multi-module `swarm`) with a four-scene Codex workflow (`plan`, `check`, `work`, `review`) backed by a local zero-dependency stdio MCP server (`mcp_config.json`, server `codex`) and shared CLI runners (`scripts/dispatch.mjs`, `scripts/wait-receipt.mjs`, `scripts/run-codex.mjs`). Evolved from the original dual-lane fork documented in [ADR 0001](docs/adr/0001-agy-swarm-and-codex-dual-lane-fork.md) to the architecture in [ADR 0004](docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md).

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

The profile ships inside the plugin: `plugins/gemini-advisor/skills/orchestration/routing-profile.md`, with its Chinese translation as the mirror twin `docs/zh/skills/orchestration/routing-profile.md`. Both runtime docs and `scripts/routing-profile.mjs` read it directly.

Edit that file (a deliverable under `plugins/gemini-advisor/**`), sync its Chinese twin, validate and run budget/parity/wording tests, then release and reinstall (see "Plugin release & local update"). A changed cell updates the declaration date in the profile's first paragraph.

### Delegation boundary by artifact class

- **Deliverables**: `plugins/gemini-advisor/**`, `tests/**`, `README.md`, `docs/zh/**`, `docs/manuals/**`.
- **Coordination artifacts**: `.scratch/**`, `docs/adr/**`, `CONTEXT.md`, `AGENTS.md`, `docs/agents/**`, `.agent-discuss/**`, `.gemini-advisor/**`, and the `version` field in `plugins/gemini-advisor/plugin.json`.

Per `SKILL.md`, small edits that need neither a lane dispatch nor cross-vendor review run inline after a single `Unit: ... who=self` line (via the host-layer channel in `gemini_adapter.py`/`edit-gate.py`/`plan-gate.py`, blocked on missing/unreadable transcripts, same-turn revokes, unapproved `Plan-ID:` tables, and active `work` locks). Otherwise or when unsure, use an approved `Plan-ID` 3-column Markdown table (`| 单元 | 执行方 | 依据 |`): bounded edits run inline when assigned to `self`, disjoint independent backend/multi-file work routes concurrently to async `codex` (`scene=work`) when a lane pays off, parallel disjoint modules may invoke native `swarm` (`share`/`branch` in Git repos; `inherit` allowed in non-Git directories without shared locks), and every coding table closes via opposite-vendor review (`self`/`swarm` → Codex `advisor_review`, `work` → readonly Gemini `invoke_subagent`).

Use `wt-1` and `wt-2` only for concurrent disjoint Git worktree writes. Do not create worktrees or shared swarm workers for a single writer, post-write review, batch checks, serial wrap-up or quick fixes. In dirty trees require clean new targets except for rework.

Apply the [review rubric](plugins/gemini-advisor/skills/orchestration/scenes/review.md). The main agent reclassifies blocking, suggestion and rare findings. Only blockers trigger rework. Stop patching the same mechanism after two blocking rounds and take remaining blockers to the user. Two non-`ACCEPT` verdicts on either review carrier in one approval cycle stop edits and reviews. Follow [periodic review](docs/agents/periodic-review.md) every one to two weeks.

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
