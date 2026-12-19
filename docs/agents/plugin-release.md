# Plugin release & local update

How a change in this repo reaches the installed Antigravity plugin on this machine (WSL + Windows).

## 0. Write the version manual

Write `docs/manuals/<version>.html` before bumping the version field. The version manual is a self-contained Chinese HTML with two parts: a full description of this version's behaviour, and every change since the previous version (or relative to upstream `fable-advisor 6.6.0` for `0.1.0`). A release does not proceed without it.

Follow the visual, layout, and verification baseline in `docs/manuals/1.1.0.html`:
- **Visual baseline**: offline single-file HTML with zero external asset URLs and an inline SVG favicon; warm neutral light/dark palettes via `prefers-color-scheme` paired with an explicit `auto`/`light`/`dark` switcher; consistent semantic role colors across badges, cards, and diagrams.
- **Self-evident layout**: express workflows, decisions, and diffs through layout instead of stacked prose panels (swimlane/flow diagrams, syntax anatomy, grouped decision boards, before/after comparison rows, proportional budget meters, copyable code boxes, and lightweight desktop controls); keep containers single-layer, align figures and counts with `tabular-nums`, and scope inline SVG icon stroke rules strictly to the icon class so diagram SVGs render untouched.
- **Fact fidelity & verification**: anchor every claim to source files with zero fact loss relative to the release scope. Before bumping the version, verify with Python `html.parser` (valid structure, zero external assets, nav/section anchor parity) and inspect real desktop (`1440×900`) light and dark renders served over local `127.0.0.1` HTTP (running any browser CLI inside a scratch directory outside the repo): confirm 0 console errors, 0 horizontal overflow, 0 diagram label/node overlaps, working interactive controls, and clean visual inspection of screenshots.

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
python3 tests/test_runner_contract.py
python3 tests/test_runner_lifecycle.py
python3 tests/test_dispatch.py
python3 tests/test_mcp_server.py
python3 tests/test_session_start.py
python3 tests/test_plan_gate.py
python3 tests/test_edit_gate.py
python3 tests/test_command_gate.py
python3 tests/test_receipt_gate.py
python3 tests/test_gemini_adapter.py
python3 tests/test_gate_core_replay.py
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
