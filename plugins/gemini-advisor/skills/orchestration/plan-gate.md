# Planning and decision gate

Use the numbered gates in `delegation-card.md`. Trivial constant tweaks, copy edits and single-line config values skip the decision gate.

**Planning phase (items 1-3)**

Run blind `codex` `scene=plan` and get user approval. Allow only read-only `plan`, `check` and native `research`. Defer `scene=work` until approval.

**Execution phase (items 4-5)**

4. Ask the user directly before lowering the bar.
5. Apply `codex` `scene=check` only to implementation or check failures. Verify the root cause before a third attempt. Exclude review blockers at the same spot for two rounds. Follow the stop rule in `SKILL.md`.

## Closure

Every coding table closes via non-empty opposite-vendor `ACCEPT` (`Blocking: 0`) or `豁免验收`, derived from timeline, receipts and subagent logs:
- `self`/`swarm` (and GBK/command edits): Codex `advisor_review` freezes raw-byte SHA-256 of `Files`.
- `work`: readonly Gemini `invoke_subagent`:
  1. `Review: P<n> unit=<u1[,u2]|all>`
  2. `Files: [...]` (JSON only)
  3. Readonly notice; reply `Verdict: ACCEPT|REJECT` and `Blocking: <n>`.

Two non-`ACCEPT` verdicts on either carrier in one approval cycle stop the cycle. Closed tables allow commit-handoff plans only.

## Submit via `exit_plan_mode`

Put declarations outside code fences:

Plan-ID: P1
| Unit | Who | Basis |
| --- | --- | --- |
| parser | self | bounded fix |

For `Plan: complex`, cite `Codex: <12-hex>` from a complete `scene=plan` receipt and merge under four headings:
- **Agreed conclusions**
- **Adopted additions**
- **Excluded after code check**
- **Open disagreements**
