# Planning & Decision Gate (`plan-gate.py`)

This reference governs planning submissions, complex multi-track proposals, and phase separation between planning and execution.

## Decision-Type Gate Split

The five decision-type triggers apply in both phases with different routes:

**Planning phase (items 1-3 -> dual-track `codex` `scene=plan` + user decision):**
1. committing to an architecture, data migration, API shape, or refactor strategy
2. overturning an established plan
3. changing a public interface or cross-module dependency

**Execution phase (items 4-5):**
4. relaxing acceptance criteria -> escalate directly to the user; never lower test assertions or acceptance bars silently
5. the same problem failing twice -> dispatch `codex` (`scene=check`) to verify line-by-line facts and root cause before attempting a third fix

Trivial adjustments (constant values, copy edits, single-line config updates) are excluded from the gate.

## Plan Mode Guardrails

- **Never invoke `codex` `scene=work` during planning.** Planning turns only run read-only `plan` or `check` scenes (or `invoke_subagent(research)`). Implementation runs only after plan approval (`exit_plan_mode`).
- **Standard plans in Orchestrator:** Present a concise plan naming files, verification commands, and at least one valid `Unit:` line (`Unit: step-fix who=self basis=verified scope` or `Unit: api-impl who=codex scene=work basis=isolated backend`) for user review before `exit_plan_mode`.

## Complex Plan Protocol (`Plan: complex`)

When a plan spans high-risk architecture, migrations, or cross-module boundaries:
1. Run blind dual-track analysis: form your own draft outline first, and in parallel dispatch `codex` (`scene=plan`) with `objective`, `files`, and constraints (without biasing it with your draft conclusion).
2. Cross-check disagreements directly against local code (`file:line` verification).
3. Include `Plan: complex`, valid `Unit:` lines, `Codex: <64-hex spec_hash>` pointing to the completed `scene=plan` receipt at `.gemini-advisor/receipts/<spec_hash>.json`, and these four merge headings in `exit_plan_mode`:
   - **Agreed conclusions**
   - **Adopted additions**
   - **Excluded after code check**
   - **Open disagreements**
