# gemini-advisor

An Antigravity (`agy`) plugin that ships a role pool (`explorer` / `worker` / `advisor` at `mainstay` / `crux` / `rescue` tiers) reached exclusively through two lanes: the native `agy` lane (Gemini family via `swarm`) and the `codex` lane (GPT family via `scripts/run-codex.mjs`). Any model can run the main agent, and a posture (orchestrating or implementing) decides whether it edits deliverables itself. Forked from [`DannyMac180/fable-advisor`](https://github.com/DannyMac180/fable-advisor) / [`IpiggyI/fable-advisor`](https://github.com/IpiggyI/fable-advisor) — see [ADR 0001](docs/adr/0001-agy-swarm-and-codex-dual-lane-fork.md).

## Agent skills

### Issue tracker

Issues and specs live as markdown under `.scratch/<feature-slug>/`, tracked in-repo. See `docs/agents/issue-tracker.md`.

### Triage labels

The five canonical roles (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`) plus the terminal state `resolved`, recorded as a `Status:` line in each issue file. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `CONTEXT.md` and `docs/adr/` at the repo root. `docs/adr/` is the only decision store. See `docs/agents/domain.md`.

### Plugin release & local update

Write the version manual (`docs/manuals/<version>.html`) → version bump (`plugins/gemini-advisor/plugin.json`) → validate with `agy plugin validate plugins/gemini-advisor --strict --json` → commit and push to `origin` → install/update via `agy plugin install` on WSL and Windows. See `docs/agents/plugin-release.md`.

### User routing profile

The profile ships inside the plugin: `plugins/gemini-advisor/skills/orchestration/routing-profile.md`, with its Chinese translation as the mirror twin `docs/zh/skills/orchestration/routing-profile.md`. The skill reads it directly; there is no separate user-level live copy.

Edit that file (a deliverable under `plugins/gemini-advisor/**`), sync its Chinese twin, validate and run parity/wording tests, then release and reinstall (see "Plugin release & local update"). A changed cell is a minor version, and the declaration date in the profile's first paragraph changes with it.

### Delegation boundary by artifact class

In the **orchestrating posture** the main agent never edits deliverables, whatever the size — they go through a `worker`; coordination artifacts it writes directly in either posture. In the implementing posture (no upstream task artifact, or the user said so) the main agent may edit deliverables itself. In this repo:

- Deliverables (worker only while orchestrating): `plugins/gemini-advisor/**`, `tests/**`, `README.md`, `docs/zh/**`, `docs/manuals/**`.
- Coordination artifacts (main agent may write): `.scratch/**`, `docs/adr/**`, `CONTEXT.md`, `AGENTS.md`, `docs/agents/**`, `.agent-discuss/**`, `.gemini-advisor/**`, and the `version` field in `plugins/gemini-advisor/plugin.json`.

In the orchestrating posture, the doctrine prose under `plugins/gemini-advisor/skills/**` (except `routing-profile.md`) goes through same-model dispatch (`agy` lane with `tier=same-model`). The routing profile records the user's declared values, so a profile edit goes through an ordinary `worker`.

### Chinese mirror of runtime docs

Every `plugins/gemini-advisor/**/*.md` has a Chinese twin at the same relative path under `docs/zh/` (`docs/zh/skills/orchestration/…`). A change to a runtime `.md` updates its twin in the same commit. `python3 tests/test_zh_mirror.py` checks the one-to-one existence (not content). The mirror is repo-only and does not ship.

### Wording of shipped text

Text that ships under `plugins/gemini-advisor/**`, together with its `docs/zh/**` twins, states settled results: the rules and facts its reader acts on. This covers prose, skill descriptions, manifest and hook descriptions, code comments and user-facing messages. How the text came to be goes to a coordination artifact:
- what the text lists or omits, why a file exists, and which rule replaced which → an ADR;
- retired names → `_Avoid_` in `CONTEXT.md`;
- dated observations and unverified status → the task file or ADR.

`python3 tests/test_shipped_wording.py` fails on known phrasings of this kind; a pass does not prove the rule as a whole.

### Canonical notation for the user's declarations

The user often declares models and dials in loose notation: `carbon`, `neon`, `hydrogen`, `6-sol`, `astra[low, medium]`. Every artifact writes them in canonical form, with no note on the original spelling:
- models as the full id in the routing profile's anchor list (`gemini-4-hydrogen`, `gemini-4-neon`, `gemini-4-carbon`, `gpt-6.2-sol`, `gpt-6.2-astra`);
- dials as `model[a*, b]` (`CONTEXT.md`, "拨盘"); a multi-effort dial without `*` gets it on the first listed effort, and a single-effort dial takes no `*`.

Verbatim quotes of the user in specs and discussion records stay as written. Ask only when a loose name fits more than one model.

`python3 tests/test_shipped_wording.py` checks shipped text and `README.md`: every dial uses an anchored id and canonical brackets, every routing-profile table cell is an anchored id, no known loose model name appears, and no legacy lane identifiers leak into `plugins/` or `docs/zh/`.
