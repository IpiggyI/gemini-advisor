#!/usr/bin/env python3
"""Parity checks across delegation-card, SKILL, plan-gate, ZH twin, and Python hooks."""
import importlib.util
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

GATE_ITEMS = (
    "architecture, data migration, API shape, or refactor strategy",
    "overturning an established plan",
    "changing a public interface or cross-module dependency",
    "relaxing acceptance criteria",
    "the same problem failing twice",
)
OVERRIDE_PHRASES = (
    "orchestrate throughout",
    "do it yourself this time",
)


def _load_plan_gate_module():
    spec = importlib.util.spec_from_file_location("plan_gate_mod", HOOKS_DIR / "plan-gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _extract_concrete_unit_examples(text):
    examples = []
    # Match either standalone Unit: lines or backtick-wrapped `Unit: ...` inline examples.
    for match in re.finditer(r"`(Unit:[^`\n]+)`|^\s*(?:[-*+]\s+)?(Unit:[^\n]+)$", text, re.MULTILINE):
        candidate = (match.group(1) or match.group(2) or "").strip()
        if "<" in candidate or ">" in candidate or "…" in candidate:
            continue
        examples.append(candidate)
    return examples


def check_gate_items(card, skill, plan):
    lines = re.findall(r"^(\d+)\. (.+)$", card.lower(), re.MULTILINE)
    assert [number for number, _ in lines] == list("12345"), lines
    for (number, line), item in zip(lines, GATE_ITEMS):
        assert item.lower() in line and card.lower().count(item.lower()) == 1, item
        for name, text in (("SKILL.md", skill), ("plan-gate.md", plan)):
            assert item.lower() not in text.lower(), f"{name} repeats gate {number}"
        if number in "123":
            assert "codex" in line and "scene=plan" in line and "user approval" in line, line
        elif number == "4":
            assert "user approval" in line and "codex" not in line and "scene=" not in line, line
        else:
            assert "codex" in line and "scene=check" in line and "scene=plan" not in line, line
    print("PASS  five numbered decisions and routes only in delegation-card.md")


def check_phases(card, skill, plan):
    planning, execution = plan.split("**Execution phase (items 4-5)**")
    planning = planning.split("**Planning phase (items 1-3)**")[1]
    assert "scene=plan" in planning and "user approval" in planning, planning
    assert re.search(r"^4\. Ask the user directly", execution, re.MULTILINE), execution
    item5 = next(line for line in execution.splitlines() if line.startswith("5. "))
    assert "scene=check" in item5 and "only to implementation or check failures" in item5, item5
    assert "Exclude review blockers at the same spot for two rounds" in item5, item5
    assert "SKILL.md" in item5, item5
    for text in (card, plan):
        assert re.search(r"Trivial .*constant.*copy edits.*single-line config.*skip the decision gate\.", text), text
        assert "still need an approved table" not in text, text
    assert "worth a lane dispatch" in card and "skipping cross-vendor review" in card and "if unsure" in card, card
    assert "Accept when zero blockers remain." not in skill and "Closure follows `plan-gate.md`." in skill, skill
    print("PASS  phase split, review exclusion, small-edit questions and closure pointer")


def check_examples(path):
    text = path.read_text(encoding="utf-8")
    plans = unit_rules.parse_plans(text)
    if path.name in ("delegation-card.md", "plan-gate.md"):
        assert plans, f"{path} missing concrete Plan-ID Markdown table example"
        for plan in plans:
            assert plan["id"] and plan["valid"] and not plan["invalid"], (path, plan)
    elif plans:
        for plan in plans:
            assert not plan["invalid"], (path, plan)
    examples = _extract_concrete_unit_examples(text)
    if examples:
        parsed = unit_rules.parse_unit_lines("\n".join(examples))
        assert not parsed["invalid"] and len(parsed["valid"]) == len(examples), (path, parsed)
        if path.name == "delegation-card.md":
            import gemini_adapter
            for example in examples:
                assert gemini_adapter._small_edit_unit(example), (path, example)


def check_references(root, gate):
    card = (root / "delegation-card.md").read_text(encoding="utf-8")
    skill = (root / "SKILL.md").read_text(encoding="utf-8")
    plan = (root / "plan-gate.md").read_text(encoding="utf-8")
    if root == ORCH_EN:
        check_gate_items(card, skill, plan)
        check_phases(card, skill, plan)
    else:
        assert "值得" in card and "拿不准" in card, card
        assert "零阻断即验收" not in skill and "plan-gate.md" in skill, skill
        assert "已获批的分工表" not in card and "已获批的分工表" not in plan, (card, plan)
    assert "{plugin_root}" in card and "SKILL.md" in card, root
    assert "delegation-card.md" in skill and "delegation-card.md" in plan, root
    assert "plan-gate.md" in skill and "scenes/review.md" in skill, root
    for phrase in OVERRIDE_PHRASES:
        assert phrase in card and phrase in skill, (root, phrase)
    assert "Plan: complex" in plan and "Codex: <12-hex>" in plan, root
    headings = re.findall(r"^- \*\*(.+?)\*\*$", plan, re.MULTILINE)
    for label, pattern in gate.COMPLEX_SECTIONS:
        assert any(pattern.fullmatch(h) for h in headings), (root, label)
    review = (root / "scenes/review.md").read_text(encoding="utf-8")
    assert re.findall(r"^\*\*(.+?)\*\*$", review, re.MULTILINE) == [
        "Blocking", "Suggestion", "Rare", "=== Round 2 ===",
    ], root
    for path in root.rglob("*.md"):
        check_examples(path)
    print(f"PASS  {root.relative_to(REPO_ROOT)} pointers, overrides, merge and review headings, Unit examples")


def check_profile_and_prompt(root):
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
    assert "gemini-4-hydrogen[high*, xhigh]" not in codex_body, root
    assert "gemini-4-hydrogen[high*, xhigh]" in gemini_body, root
    import gemini_adapter
    good = gemini_adapter._prompt({
        "subagent_id": "s1",
        "created_at": "2026-12-19T10:00:00Z",
        "prompt": "Review: P1 unit=api\nFiles: [\"src/app.py\"]\nRead-only review.",
    })
    assert good and good["readonly_declared"] is True and good["parse_error"] is None, good
    bad = gemini_adapter._prompt({
        "subagent_id": "s2",
        "created_at": "2026-12-19T10:00:00Z",
        "prompt": "Review: P1 unit=api\nFiles: [\"src/app.py\"] 只读",
    })
    assert bad and bad["readonly_declared"] is False and bad["parse_error"] is not None, bad
    print(f"PASS  {root.relative_to(REPO_ROOT)} routing-profile section separation and 3-line subagent prompt")


def main():
    gate = _load_plan_gate_module()
    for root in (ORCH_EN, ORCH_ZH):
        check_references(root, gate)
        check_profile_and_prompt(root)


if __name__ == "__main__":
    main()
