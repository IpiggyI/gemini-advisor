#!/usr/bin/env python3
"""Enforce hard character caps on shipped rules, cards, and skill markdown files."""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"

TOTAL_BUDGET = 17000
BUDGETS = (
    ("rules/AGENTS.md", 530),
    ("skills/orchestration/delegation-card.md", 1950),
    ("skills/orchestration/SKILL.md", 3760),
    ("skills/orchestration/routing-profile.md", 1190),
    ("skills/orchestration/runners.md", 2170),
    ("skills/orchestration/plan-gate.md", 1340),
    ("skills/orchestration/lanes-swarm.md", 1420),
    ("skills/orchestration/lane-preamble.md", 370),
    ("skills/orchestration/lane-preamble-report.md", 280),
    ("skills/orchestration/scenes/plan.md", 460),
    ("skills/orchestration/scenes/check.md", 470),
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
    print(f"{len(BUDGETS)} files checked, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
