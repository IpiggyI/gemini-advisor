---
name: orchestration
description: "Roles (explorer / worker / advisor), tiers, lanes and posture for delegated work in Antigravity. Use when orchestration or delegation is requested; before editing a deliverable governed by an issue, spec, or task file without a posture instruction; before wide reading, independently parallelizable reading, or reading whose conclusion alone belongs in the main thread; before dispatching or accepting any swarm member or codex lane; or at any of these decision points: architecture, migration, API or refactor strategy, plan reversal, public-interface or cross-module dependency change, relaxed acceptance, a problem failing twice."
---

# Orchestration — roles, tiers, lanes, posture

The main agent, whatever model runs it, owns requirements, decomposition, delivery contracts, routing, and acceptance. A dispatch is a role at a tier through a lane; posture decides whether the main agent also edits deliverables itself.

## Cost discipline — the prime directive

**Spend judgment where it is scarce.** Judgment is what no contract captures: decomposition, interfaces, reserved constraints, routing, acceptance. A lane debugs its own defect; the main agent supplies the reproducible failure, and a hypothesis only when the defect's owner is unknown.

**Keep volume out of the main agent's context.** Dispatch an explorer when the reading is wide, can run independently in parallel, or only its conclusion belongs in the main thread; a bounded lookup in a known file the main agent reads itself. Code-block length and fitting one tool call are not dispatch criteria.

**In the orchestrating posture every deliverable change has a reader other than its author.** The worker writes; the main agent or advisor reads; a self-written, self-accepted change has left the review chain.

## Posture

Posture is the main agent's relation to deliverables. Two postures differ in a single rule:

- **Orchestrating posture**: deliverables change only through a worker; the main agent (the architect, in this posture) writes contracts, dispatches, accepts.
- **Implementing posture**: the main agent may edit deliverables directly.

Every role is dispatchable in both; implementing never means skipping dispatches.

**Selector.** A user declaration or an upstream posture instruction wins. Absent either, when the host session runs on `Orchestrator (Carbon)` (`gemini-pro-orchestrator`), `Orchestrator (Argon)` (`gemini-pro-orchestrator-argon`), or `Orchestrator (Neon)` (`gemini-pro-orchestrator-neon`), Antigravity schedules planning and single-stream Gemini implementation (`gemini-4-hydrogen`) inside the main session: stay in the implementing posture for single-stream Gemini work even when an upstream task artifact exists, and dispatch only read-only `explorer` (`agy` lane), workspace-isolated concurrent `worker` (`agy` lane with `workspace: "share"` or `"branch"`, or `codex` worktrees), the `codex` lane (`worker` or `advisor`), and `agy`-lane `advisor` reviews. On any other session model, an existing upstream task artifact (issue, spec, task file) means orchestrating, otherwise implementing.

Posture is relative to a dispatch: a lane is implementing for its own contract and orchestrating toward any sub-helpers it spawns.

## The delegation boundary — by artifact class

In the orchestrating posture, whether the architect may edit a file depends on what the file is, never on how small the change looks.

- **Deliverables**: whatever ships, is exercised by tests, or describes behaviour to users. Only through a worker, at any size; a one-line fix is no exception.
- **Coordination artifacts**: task, issue and spec files; decision records; workflow state files; release version fields. Written directly, in either posture.

The repo's path mapping lives in its AGENTS.md or equivalent. An unclear class is a deliverable.

**Same-model dispatch** is a dial of the `agy` lane: the model matches the session model instead of an anchored fill-table cell. The repo's AGENTS.md names the artifact class it serves. Only a worker takes it; its route is `tier=same-model` with `basis=same-model`, and `ref` names that artifact class. In `swarm`, omit `model` (or set it to the session model).

## Roles and tiers

A role is a contract shape (input, permissions, output) and names no model; a tier is a capability level, orthogonal to role.

| Role | Permissions | Returns |
|---|---|---|
| `explorer` | read-only | evidence: `file:line`, symbols, verbatim quotes |
| `worker` | writes inside the contract's Files | a diff plus verification evidence |
| `advisor` | read-only | a verdict under 300 words, in two request shapes: **decision** (before committing: decision, constraints, options) or **acceptance** (after: contract, diff, receipt → criteria met?) |

Tiers: `mainstay`, `crux`, `rescue`; any role at any tier. Tiers split by role, model and effort: a tier is a set of dials for each role, and one model can sit in different tiers at different efforts. Most work ends in `mainstay`; `rescue` is rare. A raise (ladder R2) runs under a takeover contract: a contract shape rather than a tier. The advisor's authority comes from the code it reads, never from its tier.

## Lanes

A lane answers how a vendor is reached; roles and tiers answer what is dispatched.

| Lane | Mechanism |
|---|---|
| `agy` lane | Gemini family through Antigravity's native `swarm` tool, with per-member `<model>-<effort>` model pinning and workspace isolation. From a Gemini main agent disclose: same family (no cross-vendor review) and shared Gemini quota |
| `codex` lane | GPT family (`gpt-6.2-sol`, `gpt-6.2-astra`) through `scripts/run-codex.mjs` for `worker` (`implement` mode) and `advisor` (`report` mode), with `model` and `effort` selectable from its catalog |

### Harness mechanics

Read the matching guide before the first dispatch on a lane:

- Before the first `agy`-lane `swarm` dispatch: [lanes-agy.md](lanes-agy.md)
- Before the first `codex`-lane runner run: [runners.md](runners.md)

Two executor-side contracts: [lane-preamble.md](lane-preamble.md) for a worker, [lane-preamble-report.md](lane-preamble-report.md) for an explorer or advisor. The codex runner prepends the one `mode` names; an `agy`-lane `swarm` brief points at the one its role needs by absolute path. Restate neither.

## Routing — two stages

**Stage 1 — (role, tier).** Role by output. Tier comes from the task's difficulty or from the ladder: new work starts in `mainstay`; an identified key difficulty or mutually constraining conditions may send a first round straight to `crux`, no usage ratio; a first-round `rescue` only by user declaration; raises follow the ladder.

A declared family or model only filters candidates; it sets no tier. Take the lowest tier that meets three conditions: it is not below the tier set by difficulty or the ladder; its cell has a compatible candidate, one that fits the declaration; it is admissible, meaning the dispatch has a basis of a kind that tier accepts for the role (`mainstay` needs none). A user's model or family declaration admits `crux` as basis `user-declaration`, with the user's words as `ref`; it never admits `rescue`. When no tier meets all three, report the conflict to the user; never downgrade automatically.

**The route.** Every dispatch states its route: role, tier and dial, plus a basis above `mainstay`, in the route-line form below. Every follow-up `post_message` to an existing role-pool `swarm` member (or `@all` / `@#channel`) states it too. Basis kinds by role and tier:

| Role | `crux` | `rescue` |
|---|---|---|
| `worker`, `explorer` | `key-difficulty`, `failure`, `user-declaration` | `failure`, `user-declaration` |
| `advisor` | `low-confidence`, `user-declaration` | `user-declaration` |

A basis carries a non-empty `ref`: the difficulty for `key-difficulty`; the failed dispatch's identifier (receipt hash, codex session id, or `swarm` member name + board `#seq`) for `failure`; the low-confidence verdict for `low-confidence`; the user's own words for `user-declaration`. Same-model dispatch has its own route (see "The delegation boundary"). The route is checked mechanically by `hooks/route-gate.py` on `agy`-lane `swarm` dispatches and by `scripts/run-codex.mjs` before launching Codex. The check verifies that a basis is present and well formed, while its truth stays the main agent's judgment.

**The route line.**

```
Route: role=<explorer|worker|advisor> tier=<mainstay|crux|rescue|same-model> dial=<model>[<effort>] basis=<kind> ref=<text to end of line>
```

- `dial` is one concrete dial in the profile's notation, such as `gemini-4-hydrogen[high]`, never a cell's list of efforts.
- At `mainstay`, omit `basis` and `ref`. Above it, `basis` is a kind the table above accepts for the role and tier, and `ref` runs to the end of the line.
- Same-model dispatch writes `role=worker tier=same-model` and `basis=same-model`, with `ref` naming the artifact class.

For example, `Route: role=explorer tier=mainstay dial=gemini-4-hydrogen[high]`, or `Route: role=worker tier=crux dial=gemini-4-carbon[medium] basis=key-difficulty ref=three interfaces constrain each other`.

**Stage 2 — choosing inside the cell.** The first candidate is the default, at its `*` dial absent declarations. Pick another when the task falls on a specialty the profile declares for it (price counts). `explorer` runs exclusively on the `agy` lane; equal fits and replacements in multi-lane cells follow the profile's lane order (`agy` lane › `codex` lane for `worker`; `codex` lane › `agy` lane for `advisor`).

**Re-routing.** An unavailable or timed-out candidate (whole lane, single candidate, quota exhaustion on `agy`, or codex runner start failure) hands its contract unchanged to another candidate in the same cell, in the profile's lane order, disclosed; this is not a capability failure. If `codex` is unavailable and the cell includes an `agy`-lane candidate, fall back to it and disclose any lost cross-vendor review. When the cell has no remaining available candidate (for instance `swarm` unavailable for `explorer`, or both lanes unavailable), stop and report the unavailability to the user rather than raising tier without `user-declaration`. Availability is decided by dispatch or `swarm{action:"models"}` quota errors rather than pre-probing.

**Escalation — the ladder.** R1: a failed acceptance gets a rework ticket, same dial, in the same session while its reuse window and rework limit hold; a contract gap gets a corrected contract on the same terms; past the window or the limit, see "Session reuse". R2: the rework ticket fails too, cause capability → a capability failure: raise to the next tier (`mainstay` → `crux` → `rescue` → user), fresh session, takeover contract (original contract, prior report, receipt or board `#seq` evidence). Pick its model by the task, not below the failed model in the profile's ranking unless no other candidate exists; the same model must raise effort; effort names never compare across models. R3: a model is raised at most once, counted by full model id. R4: a major execution problem (repeated tool failures, runaway, a reserved item touched) may skip the rework ticket, counting as a capability failure (next tier). Environment problems and contract gaps are not failures. A task started in `crux` reaches `rescue` after one failure there; a `rescue` failure goes to the user.

## User routing profile

Stage 2 inputs enter only as declarations.

**Persistent judgments.** The **fill table**, (role, tier) → candidate lanes and dials, and specialty notes live in [routing-profile.md](routing-profile.md), the user's routing profile shipped with this skill. Read it before the first model assignment, again when it changes or slides out of context; unreadable → report the gap, assume nothing. A `dial` is written `model[a*, b, c]`: that model's efforts available in the cell, `*` the default, else the first listed.

**Volatile state** (quota balance, deadline pressure) is declared verbally at kickoff, holds for that session only, and stays in conversation state.

**The low-confidence escape hatch.** Ask the user before routing, with two or more reasoned options, only when declared constraints conflict on the deciding dimension, or the task is high-risk (correctness-critical or hard to reverse) and the profile is silent; once per parallel batch at most.

## The delivery contract

Lanes share none of your context. Every dispatch carries five parts:

1. **Objective**: the outcome and its acceptance criteria, excluding implementation steps
2. **Files**: for a worker, the owned scope: concrete paths, with a directory only where the contract creates new files in it, because Files decides which contracts can run at the same time; new files inside it are allowed. For an explorer or advisor, the read scope
3. **Interfaces**: shared or external contracts the result must match; may be none
4. **Constraints**: the reserved items: what must not change, choices fixed upstream, and the operations the caller keeps in its own session; these bind the lane, its helpers, and its verification commands
5. **Verification**: for a worker, the checks scoped to *this* contract's change and its callers — at least one that fails when the Objective's named behaviour is not met, never held back, the cheapest that does (an existing test, or a grep for a textual change) before new test code; the project's type check or lint when the change can break it and it is cheap — and no batch check, even one a ticket lists; for an explorer or advisor, the expected evidence or verdict shape, possibly empty

Everything Constraints leaves open is the lane's decision. Steps are omitted by default: supply them only when an upstream decision already fixed a sequence, or as targeted direction after a failed rework ticket.

**Contract gap versus implementation choice.** A contract gap (unclear expected behaviour, conflicting requirements, a reserved interface that would have to change, no way to tell what passes) comes back as a report and gets a corrected contract. An unspecified implementation choice (internal function boundaries, an equivalent data structure, test organisation, in-scope error handling) is the lane's, neither reported nor waited on.

**Upstream task artifacts.** When an issue, spec, or task file exists, the contract references its path and inlines only the acceptance criteria, reserved constraints, and the contract's own checks, naming which sections are binding. The main agent neither restates nor re-plans.

**Rework tickets.** A new contract to the same lane, reusing its session within the reuse window and the rework limit: Objective = the defect (requirement violated, reproducible failure, expected behaviour, evidence); Files = the original scope; Verification = the smallest runnable check covering the failing cases and the fix's reach, rather than the whole suite. Omit any fix prescription inside. Grounds: a violated requirement, a reproducible problem, missing verification, an affected reserved interface; never structural preference.

**Session reuse.** A lane session is reused only within the lane's reuse window: for a rework ticket, a corrected contract, a resumption after a clock cut, a follow-up board message, or a new ticket. The window values are in the routing profile's "Session reuse windows". The window counts from the lane's last activity, taken from a traceable time source the lane guide names; an unknown time counts as past the window. Past the window, open a fresh session at the same tier and dial; a rework ticket or corrected contract carries the defect, the original contract, the prior report and the receipt or board evidence. A fresh session is an ordinary reset rather than a raise, and failure counts stay unchanged. Effort never changes on reuse. Exception: to reuse a session past its window, the dispatch note names the observable state or evidence only the old session holds, lists the disk materials and logs checked, says why a handoff cannot preserve it, gives the concrete steps and cost of rebuilding it, and discloses that the cold-cache input cost is accepted; claims that the old session already knows the code or that a handoff feels tedious do not qualify. A new ticket reuses a session only when it is in the same area, needs the shared context, uses the same dial, and falls within the window; otherwise it opens a fresh session.

**Rework limit.** One contract gets at most three attempts in one lane session: the first dispatch and two reworks. A rework ticket or a corrected contract counts as one rework; a correction sent while the lane runs does not. When the problem remains after the second rework, the next attempt opens a fresh session, even inside the window, because more turns on that context no longer pay for themselves; the past-window exception does not lift this limit. The ladder still decides the tier: a capability failure is a raise; otherwise the fresh session stays at the same tier and dial and carries the defect, the original contract, the prior report and the receipt or board evidence. The fresh session is an ordinary reset rather than a raise, and failure counts stay unchanged.

## Parallelism

**Plan before the first dispatch.** When a task has two or more tickets, write the plan into the task artifact before the first dispatch:

- dependencies: which ticket needs another's result, such as an interface, or edits the same file after it;
- contracts: tickets sharing files or an area go to one worker as one contract, with a deciding check and a report line per ticket, unless that outgrows one lane's context or a ticket needs another's verified result or separate authorization; the contract is accepted once per contract;
- isolation: each contract's Files; contracts in flight at the same time that would share a working directory each run in an independent one (`workspace: "share"` or `"branch"` on `swarm`, or `git worktree add` for `codex`); a separate branch in a shared directory is not isolation;
- serial order: for any two contracts that run one after the other, the reason: a shared file, a result one needs from the other, a capacity limit, or an evidenced environment limit;
- wide checks: for each, the contracts it covers, its executor and its timing (see "Run each check once").

**Wait only for real dependencies.** There is no global phase barrier. Independent contracts (no shared files, no ordering dependency) launch as parallel lanes in a single turn; sequential chains and single-file surgery stay serial. A contract launches as soon as the contracts it needs are accepted and its deciding check is ready; it does not wait for unrelated contracts. It waits for a wide check only when the result it needs is one only that check can prove. The acceptance, rework and checks of one independent contract never hold back another's dispatch.

Commits split only at authorization or rollback boundaries, separately from acceptance. A question to the user about commit granularity offers per-contract commits.

For high-stakes work, race two fills on one contract and pick the stronger diff; pairing an `agy` fill and a `codex` fill buys an independent cross-vendor perspective for one extra lane's cost. Two executors in one working tree overwrite each other; a race isolates each fill's working directory and execution records.

## Decision-type gate

Consult the advisor at these decision types; the list binds any main agent, at any tier, in either posture:

- committing to an architecture, data migration, API shape, or refactor strategy
- overturning an established plan
- changing a public interface or a cross-module dependency
- relaxing acceptance criteria
- the same problem failing twice

All take the **decision** shape: pass the decision, constraints, and options; the advisor reads the code itself. The **acceptance** shape arrives through Verification's Tier 3, never by step count. Act on the verdict or surface the disagreement; never silently ignore it. No mechanical enforcement, no per-diff review.

## Verification

Reports are claims, not evidence; the object of review is the contract, and accepting one closes that contract alone while the wider task remains open until every contract and batch check lands. Three tiers:

1. **Tier 1 — every lane by default.** Check the contract criterion by criterion against three things: the report's claim for each acceptance criterion; the lane's check evidence (command, exit code, output tail, spot-checked against the working tree); and the path-scoped `git diff <file>` of the files that carry the Objective's behaviour, found through `git diff --stat`. Tests prove the assertions they cover rather than the whole contract: a diff that implements other behaviour fails acceptance even when every check passes. When that diff is too large to read, an advisor reads it; the main agent checks that criteria, evidence and conclusions correspond cleanly, and reads the hunks the advisor flags. A full unscoped `git diff` never enters the main agent's context. A lane's own review or acceptance pass is a claim; reuse its command output instead of re-running it, and spend acceptance on what the lane could not see: other contracts, environments it lacked, batch checks.
2. **Tier 2 — specific doubt.** On a specific doubt from the report, stat, or verification output, read the path-scoped `git diff <file>` of any further file it points to. When the lane authored the acceptance test, read it: it is part of the claim rather than evidence.
3. **Tier 3 — correctness-critical work, same-family diffs, and the user asking for review.** The advisor in its acceptance shape (context-clean, read-only, reads the diff plus the receipt or board evidence) returns a verdict plus flagged hunks; read only those. Prefer a cross-vendor fill for a same-family diff (`codex` lane when a Gemini worker wrote the code; `agy` lane when a GPT worker wrote the code). A verdict is still a claim; the main agent keeps final judgment.

**Run each check once.** A contract's check list has one evidence run, and the lane's guide names who makes it. For `codex`, the runner makes it after the lane's own pre-exit checks; for `agy`, the worker runs its check list once after its final edit and reports the actual command and output tail. After that evidence run, no one repeats the list to close. The list keeps that contract's deciding checks. A wide check is a batch check: the full suite, a render or browser check, an end-to-end suite, a full build or package, a check that shares costly setup (a service, browser, device or build) with other contracts' checks, and the main agent's own render or manual checks. Each wide check runs once, after the contracts it covers land and are accepted and every lane writing into its scope has exited. Its whole output goes to a file, and failures are read from that file rather than from a truncated tail. After a rework of a failure it found, the failing test files run first; the wide check runs again once, after the batch's last rework lands. It holds back only the work that needs its result. A batch holds as many contracts as one failing run can attribute; a failure reworks the contract traced as its cause, and a failure that cannot be traced to one contract means the batch is split smaller. Record batch checks once in the task artifact as passed, failed or pending, with output; failed or pending, a check left unrun by an early stop included, means the task is not done unless the user waives it. The main agent may hand a batch's execution to a lane; the verdict stays its own. Evidence holds as long as the code, dependencies, inputs and environment behind it hold: a later change to any of them invalidates it, and the wide check runs again; a changed role or session is not a reason to re-run.

"Should work", "tests should pass", or an acceptance with no command output behind it means not done.
