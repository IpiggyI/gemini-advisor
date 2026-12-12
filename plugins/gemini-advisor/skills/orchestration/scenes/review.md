## Scene: `review` (Tier 3 Cross-Vendor Acceptance Review)

Operate strictly read-only. Inspect the provided diff, changed files, interfaces, and verification evidence independently for bugs, security/fail-open regressions, missing edge cases, and contract mismatches.

Output format requirements:
- Start line 1 with the single verdict token: `ACCEPT`, `ACCEPT-WITH-REWORK`, or `REJECT`.
- Classify all findings under exactly two sections:
  `**Blocking**` (correctness bugs, security/data-loss risks, broken contracts, missing required tests — list concrete `file:line` and failure scenario per bullet; write `None` if zero)
  `**Suggestion**` (non-blocking polish or maintainability notes; write `None` if zero)
- Do not nest sub-bullets that look like standalone findings under a top-level bullet.

**=== Round 2 === anti-divergence rule:** When verifying rework, inspect only fixes for prior `Blocking` items and direct side effects in touched lines. Do not reopen already accepted findings, audit untouched legacy code, or introduce new low-risk stylistic complaints.
