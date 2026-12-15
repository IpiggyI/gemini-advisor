# Planning and decision gate

Use the numbered gates in `delegation-card.md`. Trivial constant tweaks, copy edits and single-line config values are exempt from them but still need an approved table.

**Planning phase (items 1-3)**

Run blind `codex` `scene=plan` and get user approval. During planning allow only read-only `plan`, `check` and native research. Defer `scene=work` until approval.

**Execution phase (items 4-5)**

4. Ask the user directly before lowering the bar.
5. Apply `codex` `scene=check` only to implementation or check failures. Verify the root cause before a third attempt. Exclude review blockers at the same spot for two rounds. Follow the stop rule in `SKILL.md`.

## Coverage

Commits and turn ends need every session change covered as it now stands: an `ACCEPT` review, a matching receipt when the only coding unit is `scene=work`, or the user's `豁免验收`. Coverage closes the table; later edits need a new one.

## Submit via `exit_plan_mode`

It checks the plan against the approved table. Name files and verification commands, with at least one assignment on its own line:

`Unit: parser who=self basis=bounded parser fix`

For high-risk architecture, migrations or cross-module changes, draft independently and send Codex the objective, files and constraints without your conclusion. Check disputes against `file:line` evidence.

Include `Plan: complex` and `Codex: <hash>` using the 64-hex `spec_hash` of the completed `scene=plan` receipt. Merge under four headings:

- **Agreed conclusions**
- **Adopted additions**
- **Excluded after code check**
- **Open disagreements**
