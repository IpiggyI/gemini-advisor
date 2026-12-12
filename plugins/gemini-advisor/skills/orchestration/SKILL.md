---
name: orchestration
description: "Four-stage swimlane workflow combining native Antigravity scheduling (research subagents, Orchestrator plan gate, conditional multi-module swarm) with the four Codex scenes (plan, check, work, review) via thin MCP tools or scripts/dispatch.mjs. Trigger before editing deliverables, launching multi-module swarm work, or crossing architecture, migration, interface, plan-reversal, acceptance, or twice-failed checkpoints."
---

# Orchestration — Swimlane Workflow & Multi-Engine Scheduling

The main session owns requirements, decomposition, contracts, approvals, and final acceptance. Keep bulky file reading and isolated implementation out of the main context window while matching Antigravity's execution mode.

## Adaptation Across Antigravity Modes

- **Direct model session:** Small bounded edits run inline once a coding `Unit:` line appears in the visible response. Wide exploration goes to `invoke_subagent(research)`. Isolated implementation, fact-checking, or reviews go to `codex`.
- **Orchestrator mode:** Plan stages present a `Unit:` table first (`plan-gate.py` enforces it on `exit_plan_mode`). Only read-only `codex` scenes (`plan`, `check`) run during planning; never dispatch `scene=work` before plan approval. Approved `exit_plan_mode` automatically clears `edit-gate.py` for implementation turns.
- **Native `/swarm` mode:** Use conditional multi-module `swarm` when two or more writable modules have disjoint files. Child `swarm` workers have MCP disabled and execute Codex via CLI `scripts/dispatch.mjs`. See `lanes-swarm.md`.

## Unit Declarations & User Overrides

Every coding intent or plan unit declares:

`Unit: <name> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] basis=<reason>`

Concrete examples:
- `Unit: config-tweak who=self basis=single-file default value update`
- `Unit: codebase-survey who=research basis=parallel read across multiple modules`
- `Unit: parallel-subsystems who=swarm basis=two non-overlapping writable modules`
- `Unit: worker-backend who=codex scene=work basis=isolated backend module with fixed contract`

Read-only basis phrases (`readonly`, `investigate`, `diagnose`, `只读`, `排查`, `诊断`) authorize exploration only; declare a new coding `Unit:` before editing files. User declarations `orchestrate throughout` (delegate all deliverable edits) and `do it yourself this time` (edit inline while preserving decision gates) override default `who` choices.

## Four-Stage Swimlane Workflow

1. **Stage 1 — Frame & Decide:** Read bounded targets directly; offload broad sweeps to `invoke_subagent(research)`. Trigger the 5-item decision gate before locking risky choices.
2. **Stage 2 — Plan & Approve:** For new features, 2+ modules, or `codex` `scene=work`, present a concise plan with `Unit:` assignments. Use `Plan: complex` blind dual-track workflow (see `plan-gate.md`) when crossing high-risk boundaries.
3. **Stage 3 — Execute by Unit:** Inline self-edits run bounded patches; parallel disjoint modules launch `swarm` (`workspace: "share"`); backend or structured multi-file units run on `codex` (`scene=work`, default `gpt-6.3-astra[medium]`).
4. **Stage 4 — Verify & Close:** Apply three-tier verification, merge any `swarm` workspaces before `kill`, record receipt evidence, and summarize remaining gaps loudly.

## Decision-Type Gate

Stop and apply the checkpoint route for each item before proceeding:
1. committing to an architecture, data migration, API shape, or refactor strategy -> consult `codex` (`scene=plan`) and get user approval
2. overturning an established plan -> consult `codex` (`scene=plan`) and get user approval
3. changing a public interface or cross-module dependency -> consult `codex` (`scene=plan`) and get user approval
4. relaxing acceptance criteria -> ask the user directly
5. continuing after the same problem failing twice -> dispatch `codex` (`scene=check`) first

## Codex Delivery Contracts, Reuse & Rework

Dispatch Codex via the `codex` MCP tools (`advisor_dispatch`, `advisor_review`, `advisor_status`, `advisor_doctor`) or `scripts/dispatch.mjs`. Every task carries five sections:
- **Objective:** What must change or be decided (scene prompt template loads automatically).
- **Files:** Write scope (`work`) or read scope (`plan` / `check` / `review`).
- **Interfaces:** Signatures and contracts that must remain intact.
- **Constraints:** Invariants, boundaries, and environment limits.
- **Verification:** Exact commands (`work` requires >= 1 command); runner captures exit codes and logs.

Check `routing-profile.md` for allowed dials (`gpt-6.3-astra[medium]` default; `gpt-6.3-astra[high]` or `gpt-6.3-astra[xhigh]` with non-empty `escalate_reason`).

- **Session reuse window:** `1 hour` from `lane_finished_at` on the prior receipt. Supply `resume_session_id` within the window; outside `1 hour`, start fresh or pass `allow_stale_reuse_reason`.
- **Rework cap:** Maximum three attempts per session (initial dispatch + 2 reworks). If unmet after two reworks or after capability failure, start a fresh escalated session or escalate to the user.

## Three-Tier Verification

1. **Tier 1 (Runner):** `run-codex.mjs` runs contract `verification` after the model exits and writes `.gemini-advisor/receipts/<spec_hash>.json`. Do not re-run checks whose receipt exit code is `0` unless subsequent edits touched relevant files.
2. **Tier 2 (Main Agent):** Inspect changed files, interface compatibility, and test intent.
3. **Tier 3 (Cross-Vendor Review & Batch):** Route high-risk self-edits, combined `swarm` diffs, and milestone completions through `advisor_review` (`scene=review`), resolved to zero blocking findings (max 2 rounds). Run shared expensive batch checks once after unit integration.

## On-Demand Reference Files

Read only what the current stage requires:
- `plan-gate.md`: Planning/execution decision split, `Plan: complex` blind dual-track rules, and `exit_plan_mode` gate.
- `lanes-swarm.md`: Native `/swarm` isolation, `plan.json` overview, and CLI bridge via `dispatch.mjs`.
- `runners.md`: Dual-mode MCP + CLI dispatch (`dispatch.mjs` / `wait-receipt.mjs`), `--images`, cooldown, and `flag.py`.
- `routing-profile.md`: Canonical Codex scene dial table (`gpt-6.3-astra`) and reuse window.
- `scenes/{plan,check,work,review}.md`: Prompts injected per scene.
