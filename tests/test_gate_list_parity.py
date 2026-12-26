#!/usr/bin/env python3
"""Parity checks across delegation-card, SKILL, plan-gate, routing-profile, and ZH twins."""
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"
ORCH_EN = PLUGIN_ROOT / "skills" / "orchestration"
ORCH_ZH = REPO_ROOT / "docs" / "zh" / "skills" / "orchestration"
HOOKS_DIR = PLUGIN_ROOT / "hooks"

sys.path.insert(0, str(HOOKS_DIR))
import unit_rules  # noqa: E402

GATE_ITEMS_EN = (
    "architecture, data migration, api shape, or refactor strategy",
    "overturning an established plan",
    "changing a public interface or cross-module dependency",
    "relaxing acceptance criteria",
    "the same problem failing twice",
)
GATE_ITEMS_ZH = (
    "架构、数据迁移、api 形态或重构策略",
    "推翻既定方案",
    "修改公共接口或跨模块依赖",
    "放宽验收标准",
    "同一问题两次失败",
)
OVERRIDE_PHRASES = (
    "orchestrate throughout",
    "do it yourself this time",
)


def _extract_concrete_unit_examples(text):
    examples = []
    for match in re.finditer(r"`(Unit:[^`\n]+)`|^\s*(?:[-*+]\s+)?(Unit:[^\n]+)$", text, re.MULTILINE):
        candidate = (match.group(1) or match.group(2) or "").strip()
        if "<" in candidate or ">" in candidate or "…" in candidate:
            continue
        examples.append(candidate)
    return examples


def check_gate_items(card, skill, plan, items, lang):
    lines = re.findall(r"^(\d+)\. (.+)$", card.lower(), re.MULTILINE)
    assert [number for number, _ in lines] == list("12345"), (lang, lines)
    for (number, line), item in zip(lines, items):
        assert item in line and card.lower().count(item) == 1, (lang, item)
        for name, text in (("SKILL.md", skill), ("plan-gate.md", plan)):
            assert item not in text.lower(), f"{lang} {name} repeats gate {number}"
        if number in "123":
            approval = "user approval" if lang == "EN" else "用户批准"
            assert "codex" in line and "scene=plan" in line and approval in line, (lang, line)
        elif number == "4":
            approval = "user approval" if lang == "EN" else "用户批准"
            assert approval in line and "codex" not in line and "scene=" not in line, (lang, line)
        else:
            expected = "read-only `plan`" if lang == "EN" else "只读 `plan`"
            assert expected in line and "scene=check" not in line, (lang, line)
    print(f"PASS  {lang} five numbered decisions and routes only in delegation-card.md")


def check_phases(card, skill, plan):
    assert "ask_question" in card and "ask_question" in plan
    assert "never a gate" in card.lower()
    assert "scene=check" not in card and "scene=check" not in skill and "scene=check" not in plan
    execution = plan.split("**Execution phase (item 5)**")[1]
    item5 = next(line for line in execution.splitlines() if line.startswith("5. "))
    assert "implementation or check failures" in item5 and "plan" in item5 and "SKILL.md" in item5, item5
    assert "Accept when zero blockers remain." not in skill and "Closure follows `plan-gate.md`." in skill, skill
    print("PASS  approval via ask_question, three-scene scope and closure pointer")


def check_references(root):
    card = (root / "delegation-card.md").read_text(encoding="utf-8")
    skill = (root / "SKILL.md").read_text(encoding="utf-8")
    plan = (root / "plan-gate.md").read_text(encoding="utf-8")
    if root == ORCH_EN:
        check_gate_items(card, skill, plan, GATE_ITEMS_EN, "EN")
        check_phases(card, skill, plan)
    else:
        check_gate_items(card, skill, plan, GATE_ITEMS_ZH, "ZH")
        assert "ask_question" in card and "ask_question" in plan
        assert "scene=check" not in card and "scene=check" not in skill and "scene=check" not in plan
        assert "零阻断即验收" not in skill and "plan-gate.md" in skill, skill
    assert "{plugin_root}" in card and "SKILL.md" in card, root
    assert "delegation-card.md" in skill and "delegation-card.md" in plan, root
    assert "plan-gate.md" in skill and "scenes/review.md" in skill, root
    # Override phrases live solely in delegation-card.md across every EN/ZH shipped doc (ADR 0010).
    scan_root = PLUGIN_ROOT if root == ORCH_EN else REPO_ROOT / "docs" / "zh"
    card_path = (root / "delegation-card.md").resolve()
    for phrase in OVERRIDE_PHRASES:
        assert phrase in card, (root, phrase)
        for path in sorted(scan_root.rglob("*.md")):
            if path.resolve() == card_path:
                continue
            assert phrase not in path.read_text(encoding="utf-8"), (
                path.relative_to(REPO_ROOT), f"repeats override {phrase!r}",
            )
    review = (root / "scenes/review.md").read_text(encoding="utf-8")
    assert re.findall(r"^\*\*(.+?)\*\*$", review, re.MULTILINE) == [
        "Blocking", "Suggestion", "Rare", "Follow-up rounds",
    ], root
    for path in root.rglob("*.md"):
        examples = _extract_concrete_unit_examples(path.read_text(encoding="utf-8"))
        for example in examples:
            parsed = unit_rules.extract_latest_judgment([{"type": "PLANNER_RESPONSE", "content": example}])
            assert parsed and parsed[0] == "self", (path, example, parsed)
    print(f"PASS  {root.relative_to(REPO_ROOT)} pointers, single-home overrides, review headings and Unit examples")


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
    gemini_body = "\n".join(sections.get("## Gemini review", []))
    for scene in ("plan", "work", "review"):
        assert f"| {scene} |" in codex_body, (root, f"missing scene row {scene}")
    assert "| check |" not in codex_body, root
    assert "gemini-4-hydrogen[high]" not in codex_body, root
    assert "gemini-helium[xhigh]" not in codex_body, root
    assert "gemini-4-hydrogen[high]" in gemini_body, root
    assert "gemini-helium[xhigh]" in gemini_body, root
    print(f"PASS  {root.relative_to(REPO_ROOT)} three-scene profile separation")


def check_reminder_prefixes():
    for rel, prefix in (
        ("judgment-reminder.py", "gemini-advisor judgment reminder:"),
        ("receipt-reminder.py", "gemini-advisor receipt reminder:"),
    ):
        text = (HOOKS_DIR / rel).read_text(encoding="utf-8")
        assert prefix in text, (rel, prefix)
        review_doc = (REPO_ROOT / "docs" / "agents" / "periodic-review.md").read_text(encoding="utf-8")
        assert prefix in review_doc, (rel, prefix)
    print("PASS  reminder prefixes match hooks and periodic-review.md")


def main():
    for root in (ORCH_EN, ORCH_ZH):
        check_references(root)
        check_profile_separation(root)
    check_reminder_prefixes()


if __name__ == "__main__":
    main()
