#!/usr/bin/env python3
"""Replay normalized session events against the pure gate rules."""
import ast
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "plugins/gemini-advisor/hooks/gate_core.py"
SUITE = ROOT / "tests/replay"
CASES = {
    "nested-commit", "product-answer", "approval-lifetime", "superseded",
    "plan-conflict", "review-versions", "continuation", "returned-files",
    "single-work", "same-second", "waiver-revoke", "review-limit", "read-budget",
}


def check_manifest():
    manifest = json.loads((SUITE / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["suite_version"] == 1
    assert manifest["core"]["path"] == CORE.relative_to(ROOT).as_posix()
    assert manifest["core"]["sha256"] == hashlib.sha256(CORE.read_bytes()).hexdigest()
    cases = manifest["cases"]
    assert cases.keys() == {f"cases/{key}.json" for key in CASES}
    assert set((SUITE / "cases").glob("*.json")) == {SUITE / p for p in cases}
    for path, digest in cases.items():
        assert hashlib.sha256((SUITE / path).read_bytes()).hexdigest() == digest, path
    for node in ast.walk(ast.parse(CORE.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert not node.level, node.lineno
            names = [node.module]
        else:
            continue
        for name in names:
            assert name.split(".")[0] in sys.stdlib_module_names, (node.lineno, name)


session_kinds = {"light": 0, "patched": 0}


def replay(core, key):
    case = json.loads((SUITE / "cases" / f"{key}.json").read_text(encoding="utf-8"))
    assert case["id"] == key and "gemini-advisor" in case["applies_to"] and case["steps"]
    session = {k: case[k] for k in ("baseline", "state", "receipts")}
    session.update(timeline=[], repo_state={})
    reads = []
    for index, step in enumerate(case["steps"], 1):
        session["timeline"].extend(step.get("timeline", []))
        session.update({k: step[k] for k in ("repo_state", "receipts", "mtimes", "work_units") if k in step})
        before = deepcopy(session)
        context = core.evaluate(session)
        plan = core.current_plan(session["timeline"], session["state"])
        if not core.may_change_state(session["timeline"], session["state"], plan, session["receipts"]):
            # Only such a session may be read from one repository, so both contexts must agree.
            assert not context["state_patch"], (key, index, context["state_patch"])
            light = core.read_context(session)
            assert light == {field: context[field] for field in light}, (key, index, light)
            session_kinds["light"] += 1
        elif context["state_patch"]:
            session_kinds["patched"] += 1
        result = getattr(core, step["gate"] + "_gate")(context, **step.get("args", {}))
        assert set(result) == {"decision", "reason_code", "reason", "state_patch"}
        expected = step["expect"]
        assert {"decision", "reason_code"} <= expected.keys()
        if step["gate"] == "read":
            read = step["read"]
            flags = core.classify_read(context, read, reads)
            reads.append({**read, **flags})
            result["flags"] = flags
        for field, value in expected.items():
            assert result[field] == value, (key, index, field, value, result)
        for phrase in step.get("reason_contains", []):
            assert phrase in result["reason"], (key, index, phrase, result)
        assert session == before, (key, index, "mutated session")
        session["state"].update(result["state_patch"])
    return len(case["steps"])


def check_parsing(core):
    import unit_rules
    assert unit_rules.is_coordination_relpath("./docs/agents/")
    assert unit_rules.UNIT_LINE_PREFIX_RE.match("1. `Unit: x`").groups() == ("`", " x`")
    line = "- **Unit:** api basis=bounded patch files=./a,src\\ who=codex scene=work"
    expected = {"valid": [{"name": "api", "who": "codex", "scene": "work",
                           "basis": "bounded patch", "readonly": False, "files": ["a", "src/"]}],
                "invalid": []}
    assert core.parse_unit_lines(line) == unit_rules.parse_unit_lines(line) == expected
    assert unit_rules.parse_unit_lines("Unit: x who=self basis=fix")["valid"][0]["files"] == []
    for unit in ("who=codex scene=work", "who=swarm files=", "who=swarm files=../x"):
        plan = core.parse_plans(f"Plan-ID: P1\nUnit: x {unit} basis=fix")[0]
        assert plan["invalid"] and not plan["valid"], plan
    assert core.parse_commands("批准 P3，撤销 P4。豁免验收") == [("批准", "P3"), ("撤销", "P4"), ("豁免验收", None)]
    assert not core.parse_commands("不批准 P3 批准 P3x 撤销 P4a 未豁免验收 approve P3 waive")
    for command in ("git -C 'two words' -c \"a=b c\" commit", "echo a | Git.exe --git-dir='a b' PUSH",
                    'git -c user.name="A B" commit', 'git -C"/ws/a b" push',
                    "git --no-pager --work-tree /ws/a commit", "git status;git push", "git commit --amend"):
        assert core.is_commit_attempt(command), command
    for command in ("git add a; commit", "git log --grep push", "git commit-tree", "git -C push status",
                    "git --git-dir push status", "git.exe status && echo push", "legit commit", "git pushy"):
        assert not core.is_commit_attempt(command), command


def check_plan(core):
    session = dict(timeline=[], state={}, receipts=[], repo_state={})
    context = core.evaluate(session)
    for path, opts in ((None, {}), ("a", {"subagent": True}), ("a", {"temporary": True}),
                       ("docs/adr/a", {}), ("AGENTS.md", {})):
        assert core.edit_gate(context, path, **opts)["decision"] == "allow"
    assert core.plan_gate(context, "", subagent=True)["decision"] == "allow"
    assert core.plan_gate(context, "Unit: bad who=codex basis=work")["reason_code"] == "invalid_plan"
    plain = "Unit: inspect who=self basis=diagnose"
    digest = "b" * 64
    text = f"## Plan: complex\r\n{plain}\r\nCodex: {digest}"
    assert core.plan_gate(context, text)["reason_code"] == "invalid_plan"
    text += "\nAgreed conclusions\nAdopted additions\nExcluded after code check\nOpen disagreements"
    for scene, error in (("check", "complete"), ("plan", "failed"), ("plan", "complete")):
        session["receipts"] = [dict(scene=scene, error_class=error, spec_hash=digest)]
        result = core.plan_gate(core.evaluate(session), text)
        assert result["decision"] == ("allow" if scene == "plan" and error == "complete" else "deny")
    assert core.stop_gate(context, pending_reason="missing")["decision"] == "continue"


def main():
    check_manifest()
    sys.path.insert(0, str(CORE.parent))
    import gate_core
    check_parsing(gate_core)
    check_plan(gate_core)
    total = sum(replay(gate_core, key) for key in sorted(CASES))
    assert all(session_kinds.values()), session_kinds
    print(f"PASS gate core: {len(CASES)} cases, {total} steps, parsing, plan checks, stdlib imports and manifest hashes")


if __name__ == "__main__":
    main()
