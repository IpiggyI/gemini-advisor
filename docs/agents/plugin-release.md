# Plugin release & local update

How a change in this repo reaches the installed Antigravity plugin on this machine (WSL + Windows).

## 0. Write the version manual

Write `docs/manuals/<version>.html` before bumping the version field. The version manual is a self-contained Chinese HTML with two parts: a full description of this version's behaviour, and every change since the previous version (or relative to upstream `fable-advisor 6.6.0` for `0.1.0`). A release does not proceed without it.

Follow the visible-tables baseline in `docs/manuals/1.5.0.html` (and `1.4.0.html`, [ADR 0010](../adr/0010-code-over-prose-text-self-check-and-manual-tables.md)):
- **Visual baseline**: offline single-file HTML with zero external asset URLs and an inline SVG favicon; warm neutral light/dark palettes via `prefers-color-scheme` paired with an explicit `auto`/`light`/`dark` switcher persisted in `localStorage`; consistent semantic role colors across badges, cards, and tables; sticky sidebar with active scroll-spy and responsive mobile header.
- **Visible tables first**: show commonly consulted facts (judgment-card summary, hooks & reminders, decision gates & review triggers, three scenes & dials, three refusals vs lenient execution, three-part outcomes, budget meters, and deletion/migration tables) directly without dropdown calculators. Use at most one `<details>` fold per section for rare boundary notes. Omit exhaustive key lists and source `:line` anchors (name the source file instead).
- **Fact fidelity & verification**: cover every behaviour affecting user decisions or actions. Before bumping the version, run Python `html.parser` (valid structure, zero external asset URLs, zero relative file `href`s, unique `id`s, nav/section anchor parity, zero `<select>`, at most one `<details>` per section), run `python3 tests/test_doc_hygiene.py`, and inspect real desktop (`1440×900`) light and dark renders served over local `127.0.0.1` HTTP (running any browser CLI inside a scratch directory outside the repo): confirm 0 console errors, 0 horizontal overflow, working interactive controls (scenario simulator, theme switcher, copy buttons), and clean visual inspection of top and mid-page table screenshots.

## 1. Bump the version

Update `version` in `plugins/gemini-advisor/plugin.json`:
- Major only for a disruptive change, and only after the user confirms it.
- Minor for incompatible runner/hook fields, profile cell changes, and doctrine changes.
- Patch for text-only fixes.

## 1b. Sync the Chinese mirror and run verification

Every `plugins/gemini-advisor/**/*.md` touched by the release has a twin at the same relative path under `docs/zh/` (see `AGENTS.md`, "Chinese mirror of runtime docs"). Update the twins in the same commit and run:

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

## 2. Commit and push

Stage the release files by name, review the staged diff, then commit and push:

```bash
git add plugins/gemini-advisor/ docs/zh/ docs/manuals/<version>.html <other files of this release>
git diff --cached --stat
git commit && git push origin main
```

Not `git add -A`: `.scratch/` is tracked and `outputs/` is not ignored by default, so `-A` can sweep in-flight files into a release commit.

## 3. Install or update (WSL & Windows)

After pushing to `origin main`, run the official GitHub install on both WSL and Windows (close any running Antigravity Desktop instance on Windows first so the plugin directory is not locked):

```bash
agy plugin install https://github.com/IpiggyI/gemini-advisor
```

For unreleased local testing before pushing, install from the local plugin directory (`agy plugin install ./plugins/gemini-advisor`).

Start a fresh Antigravity session or reload plugins so the new hooks, skills, and routing profile take effect.
