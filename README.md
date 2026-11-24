# Gemini Advisor

**A dual-lane role pool for Antigravity (`agy`). Any model can run the main agent.**

`gemini-advisor` is a native Antigravity plugin implementing the three-role (`explorer` / `worker` / `advisor`), three-tier (`mainstay` / `crux` / `rescue`), dual-posture (`orchestrating` / `implementing`) delegation model over two lanes: the **agy lane** (Gemini family via Antigravity's native `swarm` tools) and the **codex lane** (GPT family via `scripts/run-codex.mjs`). Forked from [`DannyMac180/fable-advisor`](https://github.com/DannyMac180/fable-advisor) / [`IpiggyI/fable-advisor`](https://github.com/IpiggyI/fable-advisor); see [ADR 0001](docs/adr/0001-agy-swarm-and-codex-dual-lane-fork.md).

## Postures, roles, and tiers

- **Orchestrating posture**: deliverables change only through a `worker`; the main agent (architect) writes delivery contracts, routes dispatches, and verifies deliverables. Activated by user instruction or an existing upstream task artifact (except on `Orchestrator (Carbon)` / `Orchestrator (Argon)` / `Orchestrator (Neon)`, which handle single-stream Gemini planning and implementation in-session unless orchestrating posture is explicitly requested).
- **Implementing posture**: the main agent may edit deliverables directly while still dispatching `explorer`, `worker`, and `advisor` as needed.

| Role | Permissions | Returns |
|---|---|---|
| `explorer` | read-only | `file:line` evidence, symbols, verbatim quotes |
| `worker` | writes inside contract `Files` | diff plus scoped verification output (`WORKER REPORT`) |
| `advisor` | read-only | verdict under 300 words (`decision` or `acceptance` shape) |

Tiers `mainstay`, `crux`, and `rescue` are orthogonal to role. New work starts in `mainstay`, may enter `crux` first-round on identified key difficulties or interacting constraints, and reaches `rescue` only after a `crux` capability failure or explicit user declaration. Same-model dispatch (`tier=same-model`) runs on the `agy` lane for `worker` tasks whose artifact class designates same-model ownership.

## Lanes

| Lane | Family | Mechanism |
|---|---|---|
| `agy` lane | Gemini (`gemini-4-hydrogen`, `gemini-4-neon`, `gemini-4-carbon`) | In-process `swarm` (`swarm`, `post_message`, `read_board`, `swarm_wait`) with pinned `<model>-<effort>` and `workspace` isolation (`share`/`branch` for concurrent writers); sole lane for `explorer`, preferred for frontend `worker` |
| `codex` lane | GPT (`gpt-6.2-sol`, `gpt-6.2-astra`) | `scripts/run-codex.mjs` runner invoking `codex exec` / `codex exec resume`, storing specs and receipts under `.gemini-advisor/`; serves `worker` and `advisor`, preferred for backend and complex work |

`explorer` runs exclusively on the `agy` lane. Domain specialties route frontend `worker` work to the `agy` lane and backend work to the `codex` lane. For ties and replacements in multi-lane cells, the default order is `agy` lane › `codex` lane for `worker`, and `codex` lane › `agy` lane for `advisor` so reviews default to cross-vendor GPT judgment. When the host session runs on `Orchestrator (Carbon)` (`gemini-pro-orchestrator`), `Orchestrator (Argon)` (`gemini-pro-orchestrator-argon`), or `Orchestrator (Neon)` (`gemini-pro-orchestrator-neon`), single-stream Gemini work stays in-session and dispatches cover read-only `explorer`, concurrent `share`/`branch` isolated `worker`s, `agy` `advisor`, and the `codex` lane. The bundled fill table lives in [`routing-profile.md`](plugins/gemini-advisor/skills/orchestration/routing-profile.md).

## Mechanical gates

- **Route gate (`hooks/route-gate.py`, `PreToolUse`)**: validates every `swarm` and role-pool `post_message` call for role-prefixed member naming (`explorer-*`, `worker-*`, `advisor-*`), read-only workspace isolation (`inherit`), context-clean `advisor` (`fork` forbidden), `share`/`branch` isolation on `agy`-lane `worker`s in `Orchestrator (Carbon)` / `Orchestrator (Argon)` / `Orchestrator (Neon)` sessions, line-1 `Route:` declaration, model normalization against `Antigravity candidates`, `crux` / `rescue` basis syntax, `same-model` session alignment, and target dial matching on `post_message`.
- **Receipt gate (`hooks/receipt-gate.py`, `Stop`)**: blocks stopping with `decision: "continue"` while any queued `.gemini-advisor/pending/<slug>.json` spec lacks a `complete` receipt and has no fresh `.gemini-advisor/running/<sha256>.json` marker.

## Install

Install directly from GitHub (Linux, macOS, WSL, and Windows):

```bash
agy plugin install https://github.com/IpiggyI/gemini-advisor
```

Or validate and install from a local checkout during development:

```bash
agy plugin validate plugins/gemini-advisor --strict --json
agy plugin install ./plugins/gemini-advisor
```

## Requirements

- **Antigravity (`agy`)** with the built-in `swarm` plugin enabled for the `agy` lane.
- **Python 3** for `hooks/route-gate.py` and `hooks/receipt-gate.py` (both hooks fail open with an allow decision and a stderr notice if Python is missing).
- **Codex lane**: Node ≥ 18 and [OpenAI Codex CLI](https://github.com/openai/codex) authenticated (`codex login`) to run `scripts/run-codex.mjs` against `gpt-6.2-sol` and `gpt-6.2-astra` (with `model_reasoning_effort` `low | medium | high | xhigh | max`; runner omission defaults: `gpt-6.2-astra` → `medium`, `gpt-6.2-sol` → `high`; `run-codex.mjs` also accepts `gpt-6-astra` and `gpt-6.1-sol` in its static whitelist). Add `.gemini-advisor/` to your target repository's `.gitignore`.

## Decision-type gate and escalation

Consult `advisor` in **decision** shape before:
- committing to an architecture, data migration, API shape, or refactor strategy
- overturning an established plan
- changing a public interface or cross-module dependency
- relaxing acceptance criteria
- the same problem failing twice

**Escalation ladder.** R1: failed acceptance receives a same-dial rework ticket inside the lane's reuse window (`1 hour` on `agy`, `30 minutes` on `codex`, maximum two reworks per session). R2: a diagnosed capability failure after rework raises to the next tier (`mainstay` → `crux` → `rescue` → user) in a fresh session with a takeover contract, never dropping below the failed model's segment unless no other candidate exists. R3: each full model id is raised at most once. R4: severe execution breakdown skips rework and counts directly as a capability failure.

## Development & tests

```bash
agy plugin validate plugins/gemini-advisor --strict --json
python3 tests/test_zh_mirror.py
python3 tests/test_shipped_wording.py
python3 tests/test_routing_profile_parity.py
python3 tests/test_receipt_gate.py
python3 tests/test_route_gate.py
python3 tests/test_runner_contract.py
python3 tests/test_runner_lifecycle.py
node tests/test_runner_lifecycle_windows.cjs
node tests/test_hooks_windows.cjs
```
