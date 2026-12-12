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


def main():
    docs = {
        "delegation-card.md": (ORCH_EN / "delegation-card.md").read_text(encoding="utf-8"),
        "SKILL.md": (ORCH_EN / "SKILL.md").read_text(encoding="utf-8"),
        "plan-gate.md": (ORCH_EN / "plan-gate.md").read_text(encoding="utf-8"),
    }
    zh_plan_gate = (ORCH_ZH / "plan-gate.md").read_text(encoding="utf-8")

    # 1. Exact 5 decision-type gate items + item-specific routing bindings across all 3 EN coordination docs.
    for name in ("delegation-card.md", "SKILL.md"):
        lines = docs[name].splitlines()
        for idx, item in enumerate(GATE_ITEMS, 1):
            needle = item.lower()
            matches = [ln.lower() for ln in lines if re.match(rf"^\s*{idx}\.\s+", ln) and needle in ln.lower()]
            assert len(matches) == 1, f"{name} missing or duplicate numbered item {idx}: {item!r}"
            line = matches[0]
            if idx <= 3:
                assert "scene=plan" in line and "user" in line, f"{name} item {idx} must route to scene=plan + user: {line}"
            elif idx == 4:
                assert "user" in line, f"{name} item 4 must route to user: {line}"
                for forbidden in ("codex", "scene=plan", "scene=check"):
                    assert forbidden not in line, f"{name} item 4 must not route to {forbidden}: {line}"
            else:
                assert "codex" in line and "scene=check" in line, f"{name} item 5 must route to codex scene=check: {line}"
                assert "scene=plan" not in line, f"{name} item 5 must not route to scene=plan: {line}"

    pg_content = docs["plan-gate.md"]
    pg_lower = pg_content.lower()
    exec_marker = "**execution phase"
    assert "**planning phase" in pg_lower and exec_marker in pg_lower, "plan-gate.md missing Planning/Execution phase headers"
    planning_block, exec_block = pg_lower.split(exec_marker, 1)
    assert "scene=plan" in planning_block and "user" in planning_block, planning_block
    for idx, item in enumerate(GATE_ITEMS[:3], 1):
        assert item.lower() in planning_block, f"plan-gate.md planning block missing item {idx}: {item!r}"
    exec_lines = exec_block.splitlines()
    item4_lines = [ln for ln in exec_lines if re.match(r"^\s*4\.\s+", ln) and GATE_ITEMS[3].lower() in ln]
    item5_lines = [ln for ln in exec_lines if re.match(r"^\s*5\.\s+", ln) and GATE_ITEMS[4].lower() in ln]
    assert len(item4_lines) == 1 and "user" in item4_lines[0], item4_lines
    for forbidden in ("codex", "scene=plan", "scene=check"):
        assert forbidden not in item4_lines[0], item4_lines[0]
    assert len(item5_lines) == 1 and "codex" in item5_lines[0] and "scene=check" in item5_lines[0], item5_lines
    assert "scene=plan" not in item5_lines[0], item5_lines[0]
    print("PASS  decision-type gate 5-item parity across delegation-card, SKILL, and plan-gate")

    # 2. Trivial constant/copy exclusion present in delegation-card and plan-gate.
    for name in ("delegation-card.md", "plan-gate.md"):
        assert re.search(r"trivial|constant|copy tweak|single-line", docs[name], re.I), (
            f"{name} missing trivial-change gate exclusion"
        )

    # 3. User override phrases preserved verbatim in delegation-card and SKILL.
    for name in ("delegation-card.md", "SKILL.md"):
        for phrase in OVERRIDE_PHRASES:
            assert phrase in docs[name], f"{name} missing override phrase {phrase!r}"
    print("PASS  explicit override phrases and trivial-change exclusions")

    # 4. Concrete Unit: examples in all 3 docs validate cleanly under hooks/unit_rules.py.
    for name, content in docs.items():
        examples = _extract_concrete_unit_examples(content)
        assert examples, f"{name} must include at least one concrete Unit: example"
        parsed = unit_rules.parse_unit_lines("\n".join(examples))
        assert not parsed["invalid"], f"{name} invalid Unit example(s): {parsed['invalid']}"
        assert len(parsed["valid"]) == len(examples), (name, examples, parsed)
    print("PASS  concrete Unit: examples validate under unit_rules.py")

    # 5. Complex-plan merge section headers in EN and ZH plan-gate.md match plan-gate.py regexes.
    plan_gate_mod = _load_plan_gate_module()
    for label, pattern in plan_gate_mod.COMPLEX_SECTIONS:
        assert pattern.search(docs["plan-gate.md"]), f"EN plan-gate.md missing merge section for {label}"
        assert pattern.search(zh_plan_gate), f"ZH plan-gate.md missing merge section for {label}"
    assert "Plan: complex" in docs["plan-gate.md"] and "Plan: complex" in zh_plan_gate
    print("PASS  Plan: complex merge section parity with hooks/plan-gate.py")


if __name__ == "__main__":
    main()
