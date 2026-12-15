## Scene: `review` (Tier 3)

Inspect the diff, callers, contract and check evidence independently. On the first non-empty line put only `ACCEPT`, `ACCEPT-WITH-REWORK` or `REJECT`. Use all three standalone headings below. Write `None` alone for an empty section. Give each finding one top-level bullet with `file:line`, trigger path, real user consequence and frequency (`common` or `rare`) with reasons. Never nest standalone findings.

**Blocking**

An unexecuted contract verification command blocks directly. Five harms always block regardless of frequency:
- Unauthorized access or authentication bypass
- Exposure of credentials or another user's data
- Irrecoverable loss or corruption of user data
- Incorrect billing
- Unapproved irreversible external writes, including sent messages

Otherwise check frequency. Count contract-named scenarios as common. Block common violations of acceptance criteria or preserved constraints, inadequate test coverage, wrong results, crashes and release failures.

**Suggestion**

Report structural or quality improvements; they need no re-review.

**Rare**

List without repair defects needing exotic settings, extreme timing, mid-run environment damage or unsupported platforms.

**=== Round 2 ===**

When the task objective starts with this marker, check only prior blocking fixes, their side effects and disputed blockers against given evidence. Keep accepted items closed. Report zero new Rare items.
