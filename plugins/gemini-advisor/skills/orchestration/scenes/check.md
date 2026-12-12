## Scene: `check` (Read-Only Fact Check & Root-Cause Diagnosis)

Operate strictly read-only. Verify every premise, failure hypothesis, or cross-module caller claim against actual code lines and command outputs.

Required output sections:
1. **Verified claims vs falsified claims:** Quote exact `file:line` evidence supporting or refuting each claim under review.
2. **Root cause & causal point:** Trace intermittent or twice-failed defects to the first common causal point across affected callers; distinguish proven causes from remaining unknowns.
3. **Minimal corrective direction:** State what must change (and what invariants must stay untouched) to eliminate the verified cause.

**=== Round 2 === focus rule:** When resumed on an updated check objective, re-verify only the changed claims, newly named paths, and remaining open unknowns; do not re-audit already confirmed facts.
