# Orchestration Delegation Card

Judge every unit of work before editing deliverables. Declare assignments with:

`Unit: <name> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] basis=<reason>`

(`scene=` is required iff `who=codex`; concrete examples: `Unit: bug-fix who=self basis=bounded single-file fix` and `Unit: backend-api who=codex scene=work basis=isolated backend module`). Read-only `basis` words (`readonly`, `investigate`, `diagnose`) do not authorize deliverable edits.

## Delegation defaults

1. **Isolated backend or fixed-contract multi-file work** -> dispatch `codex` (`scene=work` via `advisor_dispatch` or `node "{plugin_root}/scripts/dispatch.mjs" --scene work ...`). Default dial is `gpt-6.3-astra[medium]`; escalate to `gpt-6.3-astra[high]` or `gpt-6.3-astra[xhigh]` only with a concrete `escalate_reason`.
2. **Wide or parallel read-only investigation** -> delegate to native `invoke_subagent` with `TypeName="research"`.
3. **Two or more non-overlapping writable modules** -> you are explicitly authorized to invoke native `swarm` (`workspace: "share"`), or parallel worktrees. Prefer `gemini-4-hydrogen[high]` (`gemini-4-hydrogen-high`) for lightweight shell bridge workers calling `scripts/dispatch.mjs`.

## Approval & decision-type gate

Present a plan with `Unit:` lines for user approval before coding when introducing a new feature, spanning two or more modules, or dispatching `codex` `scene=work`. Before proceeding, apply each checkpoint route explicitly:
1. committing to an architecture, data migration, API shape, or refactor strategy -> consult `codex` (`scene=plan`) and get user approval
2. overturning an established plan -> consult `codex` (`scene=plan`) and get user approval
3. changing a public interface or cross-module dependency -> consult `codex` (`scene=plan`) and get user approval
4. relaxing acceptance criteria -> ask the user directly
5. continuing after the same problem failing twice -> dispatch `codex` (`scene=check`) before retrying

Trivial constant tweaks, copy edits, or single-line config values skip this gate. Route correctness-critical self-edits through `advisor_review` (`scene=review`) for receipt-backed Tier 3 acceptance.

**User override phrases:** `orchestrate throughout` (delegate all deliverable edits) and `do it yourself this time` (keep implementation inline, still consulting decision gates). Detailed workflow: `{plugin_root}/skills/orchestration/SKILL.md`.
