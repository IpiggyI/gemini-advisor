#!/usr/bin/env python3
"""Parity and deletion checks across the slimmed 9-file orchestration surface and ZH twins."""
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"
ORCH_EN = PLUGIN_ROOT / "skills" / "orchestration"
ORCH_ZH = REPO_ROOT / "docs" / "zh" / "skills" / "orchestration"
HOOKS_DIR = PLUGIN_ROOT / "hooks"

REMOVED_FILES = (
    PLUGIN_ROOT / "skills" / "orchestration" / "plan-gate.md",
    PLUGIN_ROOT / "skills" / "orchestration" / "runners.md",
    PLUGIN_ROOT / "skills" / "orchestration" / "lanes-swarm.md",
    ORCH_ZH / "plan-gate.md",
    ORCH_ZH / "runners.md",
    ORCH_ZH / "lanes-swarm.md",
    HOOKS_DIR / "judgment-reminder.py",
)
REMOVED_REFS = ("plan-gate.md", "runners.md", "lanes-swarm.md", "judgment-reminder.py", "scene=check")


def check_removed():
    for path in REMOVED_FILES:
        assert not path.exists(), f"retired file still exists: {path.relative_to(REPO_ROOT)}"
    for root in (PLUGIN_ROOT, REPO_ROOT / "docs" / "zh"):
        for path in sorted(root.rglob("*.md")):
            text = path.read_text(encoding="utf-8")
            for ref in REMOVED_REFS:
                assert ref not in text, f"{path.relative_to(REPO_ROOT)} references retired {ref!r}"
    print("PASS  retired docs/hooks removed and zero dangling references")


def check_surface(root):
    card = (root / "delegation-card.md").read_text(encoding="utf-8")
    skill = (root / "SKILL.md").read_text(encoding="utf-8")
    review = (root / "scenes" / "review.md").read_text(encoding="utf-8")
    table = "| Unit | Who | Reviewer | Basis |" if root == ORCH_EN else "| 单元 | 执行方 | 评审方 | 依据 |"
    for token in (
        table, "ask_question", "{plugin_root}", "scenes/review.md",
        'dispatch.mjs" --help', 'Model="Gemini Neon (XHigh)"', "scene=plan", "scene=work",
    ):
        assert token in card, (root, f"missing {token!r} in delegation-card.md")
    for token in ("wt-1", "wt-2", "routing-profile.md"):
        assert token in skill, (root, f"missing {token!r} in SKILL.md")
    assert re.findall(r"^\*\*(.+?)\*\*$", review, re.MULTILINE) == [
        "Blocking", "Suggestion", "Rare", "Follow-up rounds",
    ], root
    rare_body = review.split("**Rare**", 1)[1].split("**Follow-up rounds**", 1)[0]
    if root == ORCH_EN:
        assert "five always-blocking harms" in rare_body, root
    else:
        assert "五类一律阻断" in rare_body and "Blocking" in rare_body, root
    print(f"PASS  {root.relative_to(REPO_ROOT)} self-contained card, lean SKILL, and review rubric")


def check_profile_separation(root):
    profile = (root / "routing-profile.md").read_text(encoding="utf-8")
    sections = {}
    current = None
    for line in profile.splitlines():
        if line.startswith("## "):
            current = line.strip()
            sections[current] = []
        elif current is not None:
            sections[current].append(line)
    codex_body = "\n".join(sections.get("## Codex scenes", []))
    gemini_body = "\n".join(sections.get("## Gemini subagents", []))
    for scene in ("plan", "work", "review"):
        assert f"| {scene} |" in codex_body, (root, f"missing scene row {scene}")
    assert "| check |" not in codex_body, root
    for dial in ("gemini-4-neon[xhigh]", "gemini-4-hydrogen[high]", "gemini-helium[xhigh]"):
        assert dial not in codex_body, (root, dial)
        assert dial in gemini_body, (root, dial)
    print(f"PASS  {root.relative_to(REPO_ROOT)} three-scene profile separation")


def check_reminder_prefixes():
    prefix = "gemini-advisor receipt reminder:"
    text = (HOOKS_DIR / "receipt-reminder.py").read_text(encoding="utf-8")
    assert prefix in text, prefix
    review_doc = (REPO_ROOT / "docs" / "agents" / "periodic-review.md").read_text(encoding="utf-8")
    assert prefix in review_doc, prefix
    print("PASS  receipt reminder prefix matches hook and periodic-review.md")


def main():
    check_removed()
    for root in (ORCH_EN, ORCH_ZH):
        check_surface(root)
        check_profile_separation(root)
    check_reminder_prefixes()


if __name__ == "__main__":
    main()
