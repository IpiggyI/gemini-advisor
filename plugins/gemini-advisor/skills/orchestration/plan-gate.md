# Planning and decision gate

Follow gates 1-5 in `delegation-card.md`.

**Planning phase (items 1-3)**

Put unit table + dispatch/review calls in `exit_plan_mode`. Default blind dual-track `codex` `scene=plan` unless waived: send only user words, goals, constraints, read scope; draft yours first; merge agreements, additions, exclusions, choices.

**Approval**

Features, cross-module and `work` confirm table once via `ask_question`; choice decides. Typed replies: stop on revocation; restate negations, conditions, ambiguity.

**Execution phase (item 5)**

5. On twice-failed implementation or check failures, send read-only `plan` or subagent with both failures. Exclude review caps; see `SKILL.md`.

## Review closure

Small edits get Tier 1-2 self-review. Features, cross-module, multi-file behavior edits, or costly-error risks (data loss, auth, billing, irreversible writes) default to batch-end cross-vendor review unless waived: Gemini edits to `advisor_review`, Codex edits to readonly Gemini subagent (`Model="pro"`), splitting `files` by author on mixed edits. Stop if user-named reviewer is unavailable; log and proceed if default.
