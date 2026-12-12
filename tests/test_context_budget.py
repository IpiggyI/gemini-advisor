#!/usr/bin/env python3
"""Enforce hard character caps on shipped rules, cards, and skill markdown files."""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"

BUDGETS = (
    ("rules/AGENTS.md", 800),
    ("skills/orchestration/delegation-card.md", 3000),
    ("skills/orchestration/SKILL.md", 10000),
    ("skills/orchestration/routing-profile.md", 3500),
    ("skills/orchestration/runners.md", 9000),
    ("skills/orchestration/plan-gate.md", 4500),
    ("skills/orchestration/lanes-swarm.md", 4000),
)


def main():
    failed = 0
    for rel, limit in BUDGETS:
        target = PLUGIN_ROOT / rel
        if not target.is_file():
            print(f"FAIL  missing budgeted file: plugins/gemini-advisor/{rel}")
            failed += 1
            continue
        length = len(target.read_text(encoding="utf-8"))
        if length > limit:
            print(f"FAIL  plugins/gemini-advisor/{rel}: {length} chars > budget {limit}")
            failed += 1
        else:
            print(f"PASS  plugins/gemini-advisor/{rel}: {length}/{limit} chars")
    print(f"{len(BUDGETS) - failed}/{len(BUDGETS)} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
