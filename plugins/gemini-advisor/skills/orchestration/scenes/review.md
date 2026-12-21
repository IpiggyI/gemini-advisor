## Scene: `review` (Tier 3)

Inspect the diff, callers, contract and check evidence independently. Codex puts only `ACCEPT`, `ACCEPT-WITH-REWORK` or `REJECT` on line 1; readonly Gemini subagents put `Verdict: ACCEPT|REJECT` and `Blocking: <n>` on lines 1-2. Use all three standalone headings below; write `None` alone when empty. Give each finding one top-level bullet with `file:line`, trigger path, user consequence and frequency (`common` or `rare`). Never nest standalone findings.

**Blocking**

Unexecuted contract verification commands block directly. Five harms always block:
- Unauthorized access or authentication bypass
- Exposure of credentials or another user's data
- Irrecoverable loss or corruption of user data
- Incorrect billing
- Unapproved irreversible external writes, including sent messages

Otherwise count contract-named scenarios in usual forms as common and block common violations of acceptance criteria, preserved constraints, tests, crashes, wrong results or release failures.

**Suggestion**

Structural or quality improvements; no re-review required.

**Rare**

Defects needing exotic settings or input, extreme timing, mid-run damage or unsupported platforms; list without repair.

**=== Round 2 ===**

When the objective starts with this marker, check only prior blocking fixes, side effects and disputed blockers with evidence. Keep accepted items closed. Report zero new Rare items.
