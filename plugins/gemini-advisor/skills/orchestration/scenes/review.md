---
scene: review
mode: report
default_dial: gpt-6.3-astra[medium]
escalation_dial: gpt-6.3-astra[high]
auto_diff: true
after: Assess the findings and decide on fixes.
---

## Scene: `review` (Tier 3)

Inspect diff, callers, contract and evidence. Codex: line 1 only `ACCEPT`, `ACCEPT-WITH-REWORK` or `REJECT`. Gemini subagents: lines 1-2 `Verdict: ACCEPT|REJECT` and `Blocking: <n>`. Use all three headings with `None` for empty sections. Use one top-level bullet per finding with `file:line`, trigger path, user consequence and frequency (`common` or `rare`).

**Blocking**

Missing required checks and these harms always block:
- Unauthorized access or authentication bypass
- Exposure of credentials or another user's data
- Irrecoverable loss or corruption of user data
- Incorrect billing
- Unapproved irreversible external writes, including sent messages

Otherwise treat contract-named usual scenarios as common; block common violations of acceptance criteria, constraints, tests, crashes, wrong results or release failures.

**Suggestion**

Optional improvements without re-review.

**Rare**

List defects requiring unusual inputs, settings, timing, mid-run damage or unsupported platforms, except the five always-blocking harms above.

**Follow-up rounds**

After round one, check only prior blocking fixes, side effects and disputed blockers with evidence. Keep accepted items closed. Report zero new Rare items.
