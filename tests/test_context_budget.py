#!/usr/bin/env python3
"""Enforce pre-set character caps on shipped rules, cards, skill docs, and README.md.

Caps are set before trimming (ADR 0010). Never raise a cap from a measurement.
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"

TOTAL_BUDGET = 12000
README_BUDGET = 9000
BUDGETS = (
    ("rules/AGENTS.md", 400),
    ("skills/orchestration/delegation-card.md", 1550),
    ("skills/orchestration/SKILL.md", 2350),
    ("skills/orchestration/routing-profile.md", 1100),
    ("skills/orchestration/runners.md", 1200),
    ("skills/orchestration/plan-gate.md", 1150),
    ("skills/orchestration/lanes-swarm.md", 1300),
    ("skills/orchestration/lane-preamble.md", 370),
    ("skills/orchestration/lane-preamble-report.md", 280),
    ("skills/orchestration/scenes/plan.md", 430),
    ("skills/orchestration/scenes/work.md", 340),
    ("skills/orchestration/scenes/review.md", 1450),
)


def main():
    failed = total = 0
    shipped = {path.relative_to(PLUGIN_ROOT).as_posix() for path in PLUGIN_ROOT.rglob("*.md")}
    unbudgeted = shipped - set(dict(BUDGETS))
    if unbudgeted:
        print(f"FAIL  unbudgeted markdown: {sorted(unbudgeted)}")
        failed += 1
    for rel, limit in BUDGETS:
        target = PLUGIN_ROOT / rel
        if not target.is_file():
            print(f"FAIL  missing budgeted file: plugins/gemini-advisor/{rel}")
            failed += 1
            continue
        length = len(target.read_text(encoding="utf-8"))
        total += length
        if length > limit:
            print(f"FAIL  plugins/gemini-advisor/{rel}: {length} chars > budget {limit}")
            failed += 1
        else:
            print(f"PASS  plugins/gemini-advisor/{rel}: {length}/{limit} chars")
    if total > TOTAL_BUDGET:
        print(f"FAIL  total: {total} chars > budget {TOTAL_BUDGET}")
        failed += 1
    else:
        print(f"PASS  total: {total}/{TOTAL_BUDGET} chars")
    readme = REPO_ROOT / "README.md"
    if not readme.is_file():
        print("FAIL  missing README.md")
        failed += 1
    else:
        rlen = len(readme.read_text(encoding="utf-8"))
        if rlen > README_BUDGET:
            print(f"FAIL  README.md: {rlen} chars > budget {README_BUDGET}")
            failed += 1
        else:
            print(f"PASS  README.md: {rlen}/{README_BUDGET} chars")
    print(f"{len(BUDGETS)} shipped files + README.md checked, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
