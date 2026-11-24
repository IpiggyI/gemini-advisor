# The agy lane — Gemini via Antigravity swarm

Read this before the first `agy`-lane `swarm` dispatch. The `agy` lane reaches the Gemini family in-process through Antigravity's native `swarm` tools (`swarm`, `post_message`, `read_board`, `swarm_wait`) while bypassing the generic `swarm` skill's "always inherit your own model" rule: in this lane, every `swarm` dispatch selects its concrete `<model>-<effort>` dial from [routing-profile.md](routing-profile.md) (except `tier=same-model`, which uses the session model).

When the `swarm` tool is unavailable in the current session (for instance when the built-in `swarm` plugin is disabled), treat the `agy` lane as unavailable: re-route to a `codex` candidate in the same cell per [SKILL.md](SKILL.md) "Re-routing" with disclosure when one exists, or stop and ask the user to enable `swarm` when none does (such as every `explorer` cell).

## 1. Swarm lifecycle and housekeeping

- **Title once.** Name the swarm with `swarm{action:"title", title:"<short task goal>"}` before adding role-pool members.
- **Keep the swarm lean.** Omit `narrator` and `monitor` unless the user asks for them or four or more workers run concurrently. When added, `narrator` and `monitor` carry no `model` parameter.
- **Name members by role and slug.** Role-pool member names MUST start with `explorer-`, `worker-`, or `advisor-` in lowercase kebab-case (for example `explorer-auth`, `worker-api`, `advisor-arch`, or bare `explorer` / `worker` / `advisor`). The route gate rejects any non-housekeeping member name outside these prefixes.
- **Board tools arrive one turn late.** `post_message`, `read_board`, and `swarm_wait` appear on your turn *after* the first `swarm{action:"add"}`. On the turn that creates the swarm, add the initial members and end the turn. Never poll `read_board` in a loop; call `swarm_wait{since: <last_seq>}` (or end the turn when waiting for user input) and then read new posts with `read_board{since: <last_seq>}`.

## 2. Model pinning and workspace rules

- **Concrete model slug.** For `mainstay`, `crux`, and `rescue`, always set `swarm{action:"add"}`'s `model` parameter to the exact `<model>-<effort>` slug from `routing-profile.md` (for example `gemini-4-hydrogen-high`, `gemini-4-neon-high`, `gemini-4-neon-xhigh`, `gemini-4-carbon-medium`, `gemini-4-carbon-high`). Never pass `gemini-pro-orchestrator`, `gemini-pro-orchestrator-argon`, or `gemini-pro-orchestrator-neon` at `mainstay`, `crux`, or `rescue`. Run `swarm{action:"models"}` if you need to check remaining quota.
- **Same-model dispatch.** For `tier=same-model` (only `worker` members, `basis=same-model`), omit `model` on `swarm{action:"add"}` or set it to the session model.
- **Built-in Orchestrator sessions.** When the main session runs on `Orchestrator (Carbon)` (`gemini-pro-orchestrator`), `Orchestrator (Argon)` (`gemini-pro-orchestrator-argon`), or `Orchestrator (Neon)` (`gemini-pro-orchestrator-neon`), Antigravity handles single-stream Gemini planning and implementation in-session: on the `agy` lane, dispatch only read-only `explorer` (`workspace: "inherit"`), read-only `advisor` (`workspace: "inherit"`), and concurrent `worker` members isolated with `workspace: "share"` or `"branch"` (including `tier=same-model` when isolated).
- **Workspace isolation.**
  - `explorer` and `advisor` always use `workspace: "inherit"` (the default).
  - A single active `worker` with no concurrent writers may use `workspace: "inherit"`.
  - Concurrent `worker` dispatches (or a multi-fill race) MUST give each author `workspace: "share"` or `"branch"` so working trees stay isolated.
  - Have each isolated `worker` commit its changes in its share/branch workspace before posting `[done]`. **Land (merge or cherry-pick) a share/branch workspace's commits into your working copy before calling `swarm{action:"kill"}`**, because `kill` deletes that worker's workspace permanently.
- **Context cleanliness and `fork`.** An `advisor` MUST start context-clean without `fork` so its second reading stays independent. An `explorer` or `worker` may pass `fork` when reusing warm investigation context from another member or `"coordinator"`, except that `fork` never replaces a fresh session after exceeding the rework limit.
- **Never switch member models in place.** When a member runs out of quota or needs an escalation raise (`R2`), do not call `swarm{action:"model"}` on a role-pool member; kill or retire it after landing any partial state and `swarm{action:"add"}` a replacement member carrying the updated `Route:` line and takeover contract.

## 3. Briefs, preambles, and `Route:` lines

The `agy` lane has no runner script to prepend contracts, so every `swarm{action:"add"}` brief MUST follow this exact layout:

1. **Line 1 — literally the `Route:` line** (per [SKILL.md](SKILL.md) "The route"):
   ```text
   Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]
   ```
2. **Line 2 — explicit preamble read instruction** pointing by absolute path to the role's contract under `<plugin-root>/skills/orchestration/`:
   - For `worker-*`: `Before doing anything else, read <plugin-root>/skills/orchestration/lane-preamble.md and follow it.`
   - For `explorer-*` or `advisor-*`: `Before doing anything else, read <plugin-root>/skills/orchestration/lane-preamble-report.md and follow it.`
3. **The five-part delivery contract**: `# Objective`, `# Files`, `# Interfaces`, `# Constraints`, `# Verification` (omitting steps by default, matching `SKILL.md`).
4. **Board reporting instruction**: tell the member that it starts fresh with no conversation history, that it should run its scoped verification commands after its final edit (`worker` only), and that it must post its final answer on the board addressing `@coordinator [done] ...` (or `@coordinator [gap] ...` on a contract gap), ending a `worker` report with `WORKER REPORT` under 30 lines.

## 4. Follow-up posts, session reuse, and the rework limit

- **Routed `post_message`.** Every `post_message` mentioning a role-pool member (`@worker-api`, `@explorer-auth`, `@advisor-arch`), `@all`, or a channel (`@#area`) MUST open on line 1 with the target member's exact `Route:` line (`role`, `tier`, `dial`, and `basis`/`ref` when applicable). Posts addressed only to `@coordinator`, `@narrator`, `@monitor`, or status updates without `@member` mentions carry no route requirement.
- **Session reuse window (1 hour).** Check the member's `last_post_time` in `read_board{status: true}` before reusing an active member for a rework ticket, a corrected contract, or a follow-up ticket in the same area. If `last_post_time` is absent or older than 1 hour, or if a contract has already reached two reworks in that member's session (three attempts total), `swarm{action:"kill"}` that member (after landing any work) and `swarm{action:"add"}` a fresh member at the appropriate tier and dial.
- **Verification ownership.** Unlike the `codex` runner, `swarm` executes no post-exit verification wrapper automatically: the `worker` runs each listed command in `# Verification` after its final edit and includes the exact commands, exit codes, and output tails in its `[done]` post; the coordinator spot-checks those results against the working tree during Tier 1 acceptance.

## 5. The route gate (`hooks/route-gate.py`)

A plugin `PreToolUse` hook (`hooks/route-gate.py`) inspects every `swarm` and `post_message` call and returns `{"decision": "deny", "reason": "gemini-advisor route gate: ..."}` when a rule fails:

1. **Member naming and isolation.** `add` names outside `narrator`/`monitor` (`-N`) must begin with `explorer`, `worker`, or `advisor` (lowercase kebab-case); `explorer` and `advisor` must use `workspace: "inherit"`; `advisor` must omit `fork`; in `Orchestrator (Carbon)`, `Orchestrator (Argon)`, and `Orchestrator (Neon)` sessions, any `worker` `add` or single-member `post_message` requires `workspace: "share"` or `"branch"`.
2. **Route line and dial.** `add` briefs and routed `post_message` texts must open on line 1 with a valid `Route:` line whose `role` matches the member prefix and whose `dial` matches the normalized `model` parameter (or session model for `tier=same-model`) and sits in the matching cell of [routing-profile.md](routing-profile.md) (`Antigravity candidates`).
3. **Basis and same-model.** Tiers `crux` and `rescue` require an allowed `basis` and non-empty `ref`; `tier=same-model` requires `worker`, `basis=same-model`, and a resolvable session model matching the route dial on both `add` and `post_message`.
4. **Target consistency on `post_message` and `model` switches.** A `post_message` targeting a single role-pool member must match that member's dial from its `swarm` `add` call in the transcript; `swarm{action:"model"}` on a role-pool member is denied so model changes always go through a newly routed `add`.
5. **Fail-open without Python.** If no Python runtime is found by `hooks.json`, the gate logs one line to stderr and allows the call through.
