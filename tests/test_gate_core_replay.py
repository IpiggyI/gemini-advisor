#!/usr/bin/env python3
"""Replay normalized session events against the pure gate rules."""
import ast
from copy import deepcopy
import hashlib
import inspect
import json
from pathlib import Path, PureWindowsPath
import sys

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "plugins/gemini-advisor/hooks/gate_core.py"
SUITE = ROOT / "tests/replay"
CASES = {
    "approval-lifetime", "closed-commit-handoff", "command-shorthands", "compaction-recovery", "continuation",
    "coordination-only-self", "duplicate-verdict", "external-running-marker", "fenced-complex-marker",
    "fenced-hint", "gap-post-close-cmd-edit", "gap-post-subagent-cmd-edit", "gap-pure-cmd-no-plan",
    "gbk-self-cmd-review", "inline-plan-id-parens", "legacy-single-line-compat", "markdown-table-zh-en",
    "mixed-table", "nested-commit", "omitted-files-inflight-lock-and-r3", "plan-conflict",
    "product-answer", "prose-progress-ref", "r3-dir-boundary", "returned-files",
    "review-cap", "review-freshness", "review-limit", "review-no-diff",
    "review-scope", "review-sha256", "review-verdict", "review-versions",
    "same-second", "short-codex-hash-and-ambiguity", "single-work", "superseded",
    "prose-complex-mention", "revoke-and-reapprove", "superseded-tamper", "windows-case-paths",
    "unnamed-work-3-columns", "unnamed-work-4-columns",
    "waiting-suspend", "waiver-revoke", "wrong-vendor",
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
    tree = ast.parse(CORE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in {"open", "__import__", "exec", "eval"}, node.lineno
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert not node.level, node.lineno
            names = [node.module]
        else:
            continue
        for name in names:
            assert name.split(".")[0] not in {"subprocess", "os", "pathlib", "io"}, name
            assert name.split(".")[0] in sys.stdlib_module_names, (node.lineno, name)


PREPARED = {"plan", "approval", "open_approvals", "required_paths", "candidate_codex_reviews", "scope_files_to_hash"}
CONTEXT = {"plan", "approval", "open_approvals", "status", "coding_units", "delegated", "self_units", "r3",
           "required_paths", "missing_reviews", "failed_reviews", "review_in_flight", "in_flight_reason",
           "receipts", "pending", "subreviews", "evidence_errors"}


def check_context(core, session, step, location):
    unversioned = dict(session, scope_versions={})
    prepared = core.prepare(unversioned)
    assert PREPARED <= prepared.keys() and prepared == core.prepare(unversioned), location
    paths = sorted({p for r in prepared["candidate_codex_reviews"] for p in r["review_files"]})
    assert prepared["scope_files_to_hash"] == step.get("hash_paths", paths), location
    # Supply only what the host would have read at this checkpoint.
    disk = session["scope_versions"]
    if PureWindowsPath(session["cwd"]).drive:
        disk = {p.replace("\\", "/").lower(): v for p, v in disk.items()}
    versions = {p: disk[p] for p in prepared["scope_files_to_hash"] if p in disk}
    context = core.evaluate(dict(session, scope_versions=versions))
    assert CONTEXT <= context.keys() and context == core.evaluate(session) == core.evaluate(session), location
    assert len(set(context["open_approvals"])) == len(context["open_approvals"]), location
    values = dict(context, open_count=len(context["open_approvals"]), plan_id=(context["plan"] or {}).get("id"))
    for field, expected in step.get("context", {}).items():
        assert values[field] == expected, (location, field, expected, values[field])
    return context


def replay(core, key):
    case = json.loads((SUITE / "cases" / f"{key}.json").read_text(encoding="utf-8"))
    assert case["id"] == key and "gemini-advisor" in case["applies_to"] and case["steps"]
    session = case["session"]
    assert session.keys() == {"timeline", "receipts", "pending", "in_flight", "scope_versions", "cwd",
                              "subreviews", "evidence_errors"}
    for index, step in enumerate(case["steps"], 1):
        session["timeline"].extend(step.get("timeline", []))
        session.update({k: step[k] for k in session if k != "timeline" and k in step})
        before = deepcopy(session)
        context = check_context(core, session, step, (key, index))
        saved = deepcopy(context)
        result = getattr(core, step["gate"] + "_gate")(context, **step.get("args", {}))
        assert set(result) == {"decision", "reason_code", "reason"}
        expected = step["expect"]
        assert {"decision", "reason_code"} <= expected.keys()
        for field, value in expected.items():
            assert result[field] == value, (key, index, field, value, result)
        for phrase in step.get("reason_contains", []):
            assert phrase in result["reason"], (key, index, phrase, result)
        for phrase in step.get("reason_excludes", []):
            assert phrase not in result["reason"], (key, index, phrase, result)
        assert session == before and context == saved, (key, index, "mutated input")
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
    for unit in ("who=codex", "who=swarm files=", "who=swarm files=../x"):
        plan = core.parse_plans(f"Plan-ID: P1\nUnit: x {unit} basis=fix")[0]
        assert plan["invalid"] and not plan["valid"], plan
    assert core.parse_commands("批准 P3，撤销 P4。豁免验收") == [("批准", "P3"), ("撤销", "P4"), ("豁免验收", None)]
    assert core.parse_commands("批准 p3，撤销 p4") == [("批准", "P3"), ("撤销", "P4")]
    assert core.parse_commands("批准") == [("批准", None)]
    assert core.parse_commands("  批准。 ") == [("批准", None)]
    assert core.parse_commands("\n批准\n") == [("批准", None)]
    assert core.parse_commands("  撤销 p1。 ") == [("撤销", "P1")]
    assert core.parse_commands("豁免") == [("豁免验收", None)]
    assert core.parse_commands("豁免！") == [("豁免验收", None)]
    assert core.parse_commands("豁免，批准") == [("豁免验收", None), ("批准", None)]
    assert core.parse_commands("豁免 批准 p2") == [("豁免验收", None), ("批准", "P2")]
    assert core.parse_commands("豁免验收，批准") == [("豁免验收", None), ("批准", None)]
    assert core.parse_commands("豁免验收，说明") == [("豁免验收", None)]
    assert core.parse_commands("批准 P6；做法A") == [("批准", "P6")]
    assert core.parse_commands("豁免验收，批准P3；顺便问下……还会这样吗？") == [("豁免验收", None), ("批准", "P3")]
    assert core.parse_commands("豁免验收 批准 P2，顺便修下注释") == [("豁免验收", None), ("批准", "P2")]
    assert core.parse_commands("撤销 P1，什么都别改了") == [("撤销", "P1")]
    assert core.parse_commands("方案我看完了。\n批准 p1") == [("批准", "P1")]
    assert core.parse_commands("先停一下。\n撤销 p1\n不要继续改了") == [("撤销", "P1")]
    assert core.parse_commands("```批准 p1```\n批准 P2") == [("批准", "P2")]
    assert core.parse_commands("```text\n日志\n```\n批准 P2") == [("批准", "P2")]
    assert core.parse_commands("```python\ns = \"unclosed\n```\n批准 P2") == [("批准", "P2")]
    assert core.parse_commands("「示例」\n批准 P2") == [("批准", "P2")]
    assert core.parse_commands("`「`\n批准 P2") == [("批准", "P2")]
    assert core.parse_commands("I'm ready.\n批准 P1\nIt's fine.") == [("批准", "P1")]
    assert core.parse_commands("> ```text\n> 批准 P1\n> ```\n批准 P2") == [("批准", "P2")]
    assert core.parse_commands("- ```text\n  批准 P1\n  ```\n批准 P2") == [("批准", "P2")]
    assert not core.parse_commands("不批准 P3 批准 P3x 撤销 P4a 未豁免验收 approve P3 waive")
    for non_command in (
        "这笔手续费可以豁免吗", "需要管理员批准", "批准，顺便改一下", "「豁免」呢？", "撤销", "p1",
        "请不要执行「批准 p1」", "批准 p1？", "「批准 P1」是什么意思？", "先别撤销 p1", "要豁免验收吗",
        "请解释 `批准 p1` 的含义", "「 批准 p1 」", "「　批准 p1　」",
        "请问可以 批准 p1 么", "批准 p1 不行", "批准 p1 不行，换方案",
        "请问，批准 p1，是什么意思？", "请问，批准 p1，可以吗？",
        "```text\n批准 p1\n```", "~~~md\n批准 p1\n~~~", "```text\n撤销 P1\n```",
        "```text\n- ```\n批准 P1\n```", "```text\n- ```\n豁免验收\n```", "```text\n> ```\n批准 P1\n```",
        "```text\n    ```\n批准 P1\n```", "- ```text\n  - ```\n  批准 P1\n  ```",
        "> ```text\n> - ```\n> 批准 P1\n> ```", "> ```text\n批准 P1\n> ```",
        "~~~foo~bar\n批准 P1\n~~~", "~~~foo~bar\n豁免验收\n~~~",
        "「示例\n批准 P1\n」", "「示例\n豁免验收\n」", "「外层「内层」\n批准 P1\n」", "「未闭合示例\n批准 P1",
        "‘示例\n批准 P1\n’", "`示例\n批准 P1\n`", "`示例\n豁免验收\n`", "``示例\n批准 P1\n``",
        "\"示例\n批准 P1\n\"", "\"示例 \\\"引号\\\"\n批准 P1\n\"", "“示例\n批准 P1\n”",
        "『示例\n豁免验收\n』", "'示例\n批准 P1\n'",
        "- 示例\n  批准 P1", "- 示例\n  豁免验收", "1. 示例\n   批准 P1", "- 示例\n\n  批准 P1",
        "示例：\n\n    批准 P1", "    批准 P1", "\t批准 P1", "    批准 P1，说明",
        "- ```text\n  批准 p1\n  ```", "1. ```text\n   批准 p1\n   ```", "> ```text\n> 批准 p1\n> ```",
        ">```text\n>批准 p1\n>```", "````md\n```\n批准 p1\n```\n````",
        "``批准 p1``", "「不要」批准 p1", "「这笔手续费」豁免", "> 批准 p1", "> 撤销 P1", "- 批准 p1",
        "不要撤销 p1", "请问可以 撤销 p1 么",
        "批准 P1.0", "批准 P1x，说明", "豁免\n批准", "待审\n批准\n驳回", "正常收取\n豁免",
        "```text\n日志\n```\n批准 P1，说明", "第一行说明\n批准 P1，第二行不是首行",
    ):
        assert not core.parse_commands(non_command), non_command
    for command in ("git -C 'two words' -c \"a=b c\" commit", "echo a | Git.exe --git-dir='a b' PUSH",
                    'git -c user.name="A B" commit', 'git -C"/ws/a b" push',
                    "git --no-pager --work-tree /ws/a commit", "git status;git push", "git commit --amend"):
        assert core.is_commit_attempt(command), command
    for command in ("git add a; commit", "git log --grep push", "git commit-tree", "git -C push status",
                    "git --git-dir push status", "git.exe status && echo push", "legit commit", "git pushy"):
        assert not core.is_commit_attempt(command), command


def check_plan(core):
    session = dict(timeline=[], receipts=[])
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
    assert core.current_plan([]) is None
    assert core.plan_gate(context, "Plan-ID: bad\n" + plain)["reason_code"] == "invalid_plan"
    for fence in ("~~~", "```"):
        hidden = f"{fence}md\nPlan-ID: P1\n{plain}\n{fence}"
        assert not core.parse_plans(hidden) and not core.parse_unit_lines(hidden)["valid"]
        assert core.plan_gate(core.evaluate(session), text.replace(f"Codex: {digest}",
                              f"{fence}\nCodex: {digest}\n{fence}"))["decision"] == "deny"


def check_tables(core):
    import unit_rules
    roles = {
        ("self", None): ["主会话", "主控", "self"], ("swarm", None): ["蜂群", "swarm"],
        ("research", None): ["研究", "调研", "research"],
        ("codex", "work"): ["Codex 执行", "codex/work", "codex work", "work"],
        ("codex", "review"): ["交叉审查", "Codex 审查", "Gemini 审查", "审查", "codex/review", "review"],
        ("codex", "plan"): ["Codex 规划", "规划", "plan"], ("codex", "check"): ["Codex 核查", "核查", "check"],
    }
    header = "**Plan-ID: P9**（说明）\n| Unit | Who | Basis | Files |\n| --- | --- | --- | --- |\n"
    for role, labels in roles.items():
        for label in labels:
            text = header + f"| 数据 模块 | {label} | edit | a, src/api/, lib/*.py |"
            plan, = unit_rules.parse_plans(text)
            assert plan["id"] == "P9" and not plan["invalid"], label
            unit, = plan["valid"]
            assert (unit["who"], unit["scene"]) == role and unit["files"] == ["a", "src/api/", "lib/*.py"]
    marker = ".example-advisor/running/" + "b" * 64 + ".json"
    assert unit_rules.EXTERNAL_RUNNING_MARKER_RE is core.EXTERNAL_RUNNING_MARKER_RE
    assert unit_rules.is_external_running_marker(marker) and not core.is_coordination_relpath(marker)
    assert not core.is_external_running_marker(marker + ".bak")
    for basis in ("只读", "不改动", "仅提交", "提交交接", "commit-only", "排查", "诊断", "readonly", "investigate", "diagnose"):
        assert core.plan_gate(core.evaluate({"timeline": []}), f"Unit: x who=self basis={basis}")["decision"] == "allow"


def check_boundaries(core):
    assert list(inspect.signature(core.current_plan).parameters) == ["timeline"]
    paths = [f"file-{i:02}.py" for i in range(25)]
    table = "Plan-ID: P1\nUnit: main who=self basis=fix files=" + ",".join(paths)
    table += "\nUnit: other who=swarm basis=fix files=lib/*.py"
    timeline = [dict(kind="assistant", text=table, step_index=1, created_at="2026-12-19T10:00:00Z"),
                dict(kind="user", text="批准 P1", step_index=2, created_at="2026-12-19T10:00:01Z")]
    context = core.evaluate(dict(timeline=timeline))
    assert core.current_plan(timeline)["approval"] == timeline[1]
    assert core.edit_gate(context, "lib/x.py")["reason_code"] == "delegated_file"
    assert core.edit_gate(context, "lib/x.js")["decision"] == "allow"
    for result in (core.command_gate(context, "git commit"), core.stop_gate(context)):
        reason = result["reason"]
        assert "26 total" in reason and [p for p in paths if p in reason] == paths[:20], reason
    timeline.append(dict(timeline[1], text="撤销 P1", step_index=3))
    assert core.current_plan(timeline)["approval"] is None


def check_review_matrix(core):
    case = json.loads((SUITE / "cases/mixed-table.json").read_text(encoding="utf-8"))
    session = dict(case["session"], **{k: v for k, v in case["steps"][0].items() if k in case["session"]})
    work, review = session["receipts"]
    sub, = case["steps"][2]["subreviews"]
    session["subreviews"] = [sub]
    assert core.stop_gate(core.evaluate(session))["decision"] == "allow"
    rejected = dict(review, spec_hash="9" * 64, verdict="REJECT", finished_at="2026-12-19T10:00:07Z")
    retry = dict(review, spec_hash="8" * 64, review_frozen_at="2026-12-19T10:00:08Z",
                 finished_at="2026-12-19T10:00:09Z")
    stale = dict(session, receipts=[work, rejected, review])
    assert core.stop_gate(core.evaluate(stale))["decision"] == "continue"
    assert not core.prepare(stale)["scope_files_to_hash"]
    assert core.stop_gate(core.evaluate(dict(session, receipts=[work, retry, rejected])))["decision"] == "allow"
    newer = dict(sub, subagent_id="second", verdict="REJECT", created_at="2026-12-19T10:00:07Z")
    assert core.stop_gate(core.evaluate(dict(session, subreviews=[newer, sub])))["decision"] == "continue"
    for change in ({"producer": "gemini"}, {"scene": "check"}, {"review_frozen_at": session["timeline"][1]["created_at"]},
                   {"review_files": ["b.py"], "review_sha256": {"b.py": "a" * 64}},
                   {"review_sha256": {}}, {"blocking_count": None}):
        invalid = dict(session, receipts=[work, dict(review, **change)])
        assert not core.prepare(invalid)["scope_files_to_hash"], change
        assert core.stop_gate(core.evaluate(invalid))["decision"] == "continue", change
    for change in ({"finished": False}, {"files": []}, {"files": ["a.py"]}, {"plan_id": "P2"},
                   {"blocking_count": 1}, {"verdict": "REJECT"}, {"unit_names": ["接口 开发", "missing"]}):
        invalid = dict(session, subreviews=[dict(sub, **change)])
        assert core.stop_gate(core.evaluate(invalid))["decision"] == "continue", change
    extended = deepcopy(session)
    extended["timeline"][0]["text"] += "\n| 第二 模块 | work | edit | b.py |"
    for names, decision in ((["接口 开发"], "continue"), (["接口 开发", "第二 模块"], "allow"), (["all"], "allow")):
        extended["subreviews"] = [dict(sub, unit_names=names)]
        assert core.stop_gate(core.evaluate(extended))["decision"] == decision, names
    check_work_scopes(core, extended, work, sub)


def check_work_scopes(core, session, work, sub):
    table = session["timeline"][0]
    table["text"] = table["text"].replace("第二 模块 | work | edit | b.py", "第二 模块 | work | edit | ")
    first = dict(sub, unit_names=["接口 开发"])
    second = dict(sub, subagent_id="s2", unit_names=["第二 模块"], files=["c.py"], created_at="2026-12-19T10:00:09Z")
    session["subreviews"] = [first, second]
    assert core.evaluate(session)["missing_reviews"] == ["第二 模块"]
    later = dict(work, unit_names=["第二 模块"], spec_files=["c.py"], spec_hash="f" * 64,
                 finished_at="2026-12-19T10:00:08Z")
    unnamed = dict(session, receipts=session["receipts"] + [dict(later, unit_names=[])])
    assert core.stop_gate(core.evaluate(unnamed))["decision"] == "allow"
    unknown = dict(session, receipts=session["receipts"] + [dict(later, unit_names=["unknown"])])
    assert core.evaluate(unknown)["missing_reviews"] == ["第二 模块"]
    assert "c.py" not in core.evaluate(unknown)["r3"]
    session["receipts"].append(later)
    assert core.stop_gate(core.evaluate(session))["decision"] == "allow"
    for change in ({"files": ["b.py"]}, {"created_at": later["finished_at"]}):
        invalid = dict(session, subreviews=[first, dict(second, **change)])
        assert core.evaluate(invalid)["missing_reviews"] == ["第二 模块"]
    session["subreviews"] = [dict(second, unit_names=["all"])]
    assert core.stop_gate(core.evaluate(session))["decision"] == "continue"
    session["subreviews"][0]["files"].append("b.py")
    assert core.stop_gate(core.evaluate(session))["decision"] == "allow"


def check_rework(core):
    steps = json.loads((SUITE / "cases/review-cap.json").read_text(encoding="utf-8"))["steps"]
    session = {k: steps[0][k] for k in ("timeline", "receipts", "subreviews")}
    mixed = core.evaluate(session)
    assert mixed["failed_reviews"] == 1 and core.edit_gate(mixed, "a.py")["decision"] == "allow"
    sub, = session["subreviews"]
    second = dict(sub, subagent_id="s2", created_at="2026-12-19T10:00:07Z")
    gemini = dict(session, receipts=session["receipts"][:1], subreviews=[sub, second])
    codex = dict(session, receipts=steps[4]["receipts"], subreviews=[])
    for rejected in (codex, gemini):
        limited = core.evaluate(rejected)
        assert limited["failed_reviews"] == 2
        assert core.edit_gate(limited, "a.py")["reason_code"] == "review_limit"
        assert core.stop_gate(limited)["reason_code"] == "review_limit"
    session = codex
    table, approval = session["timeline"]
    text = table["text"].replace("P1", "P2")
    session["timeline"].extend([dict(table, text=text, step_index=8, created_at="2026-12-19T10:00:08Z"),
                                dict(approval, text="批准 P2", step_index=9, created_at="2026-12-19T10:00:09Z")])
    active = core.evaluate(session)
    assert active["failed_reviews"] == 0 and len(active["open_approvals"]) == 2
    assert core.edit_gate(active, "a.py")["decision"] == core.plan_gate(active, text)["decision"] == "allow"
    assert core.command_gate(active, mcp_server="gemini-advisor_codex", mcp_tool="advisor_review")["decision"] == "allow"
    assert core.command_gate(active, "git commit")["decision"] == "deny"
    session["timeline"].append(dict(approval, text="撤销 P2", step_index=10, created_at="2026-12-19T10:00:10Z"))
    capped = core.evaluate(session)
    assert capped["failed_reviews"] == 2 and core.stop_gate(capped)["reason_code"] == "review_limit"


def check_superseding_paths(core):
    steps = json.loads((SUITE / "cases/superseded-tamper.json").read_text(encoding="utf-8"))["steps"]
    first = steps[0]
    timeline = first["timeline"][:2] + steps[1]["timeline"]
    approval = timeline[-1]
    session = dict(timeline=timeline, receipts=first["receipts"], scope_versions={"a.py": "b" * 64})
    assert core.evaluate(dict(session, receipts=[]))["open_approvals"] == [("P1", 2), ("P3", 11)]
    assert core.evaluate(session)["open_approvals"] == [("P3", 11)]
    revoke = dict(approval, text="撤销 P3", step_index=13, created_at="2026-12-19T10:00:13Z")
    timeline[2]["text"] = timeline[2]["text"].replace("b.py", "a.py")
    revoked = dict(session, timeline=timeline + [revoke])
    assert core.prepare(revoked)["scope_files_to_hash"] == ["a.py"]
    assert core.evaluate(revoked)["open_approvals"] == [("P1", 2)]
    timeline[2]["text"] = "Plan-ID: P3\nUnit: api who=codex scene=work basis=edit"
    write = dict(kind="write", path="a.py", step_index=12, created_at="2026-12-19T10:00:12Z")
    work = dict(plan_id="P3", scene="work", error_class="complete", finished_at=write["created_at"],
                unit_names=["api"], spec_files=["a.py"])
    for changed in (dict(session, timeline=timeline + [write]), dict(session, receipts=session["receipts"] + [work])):
        assert not core.prepare(changed)["scope_files_to_hash"]
        assert core.evaluate(changed)["open_approvals"] == [("P3", 11)]
    late = dict(first["receipts"][0], finished_at=write["created_at"])
    assert core.prepare(dict(session, receipts=[late, work]))["scope_files_to_hash"] == ["a.py"]
    timeline.extend([revoke, dict(approval, step_index=14, created_at="2026-12-19T10:00:14Z")])
    sub = dict(plan_id="P3", created_at="2026-12-19T10:00:15Z", finished=True, unit_names=["api"],
               files=["a.py"], verdict="ACCEPT", blocking_count=0)
    session["receipts"].append(work)
    assert core.evaluate(session)["r3"] == ["a.py"]
    assert core.stop_gate(core.evaluate(dict(session, subreviews=[sub])))["decision"] == "allow"


def check_historical_acceptance(core):
    steps = json.loads((SUITE / "cases/mixed-table.json").read_text(encoding="utf-8"))["steps"]
    first = steps[0]
    work, accepted = first["receipts"]
    sub, = steps[2]["subreviews"]
    table, approval = first["timeline"]
    later = [dict(table, text="Plan-ID: P2\nUnit: fix who=self basis=edit files=c.py",
                  step_index=10, created_at="2026-12-19T10:00:10Z"),
             dict(approval, text="批准 P2", step_index=11, created_at="2026-12-19T10:00:11Z")]
    failures = [dict(sub, subagent_id=str(i), verdict="REJECT", created_at=f"2026-12-19T10:00:0{i}Z")
                for i in (3, 4)]
    session = dict(timeline=first["timeline"] + later, receipts=[work, accepted], subreviews=failures)
    assert core.prepare(session)["scope_files_to_hash"] == ["a.py"]
    assert core.evaluate(session)["open_approvals"] == [("P1", 2), ("P2", 11)]
    session["subreviews"] = failures + [sub]
    assert core.prepare(session)["scope_files_to_hash"] == []
    assert core.evaluate(session)["open_approvals"] == [("P2", 11)]
    session["timeline"].append(dict(kind="subagent_finished", subagent_id=sub["subagent_id"],
                                    step_index=12, created_at="2026-12-19T10:00:12Z"))
    assert core.prepare(session)["scope_files_to_hash"] == ["a.py"]
    assert core.evaluate(session)["open_approvals"] == [("P1", 2), ("P2", 11)]


def check_unnamed_work(core):
    case = json.loads((SUITE / "cases/unnamed-work-4-columns.json").read_text(encoding="utf-8"))
    first = case["steps"][0]
    work, = first["receipts"]
    sub, = first["subreviews"]
    unrelated = dict(work, spec_files=["c.py"])
    session = dict(timeline=first["timeline"], receipts=[unrelated], subreviews=[dict(sub, files=["a.py", "b.py", "c.py"])])
    context = core.evaluate(session)
    assert context["required_paths"] == ["a.py", "b.py", "c.py"] and not context["r3"]
    assert context["missing_reviews"] == ["api", "ui"]
    session["subreviews"][0]["created_at"] = "2026-12-19T10:00:08Z"
    assert core.stop_gate(core.evaluate(session))["decision"] == "allow"
    session["timeline"][0]["text"] = session["timeline"][0]["text"].replace("b.py", "src/b.py")
    session["receipts"] = [dict(work, spec_files=["src/"])]
    session["subreviews"] = [dict(sub, unit_names=["api"], files=["a.py"]),
                             dict(sub, subagent_id="ui", unit_names=["ui"], files=["src/b.py"])]
    assert core.evaluate(session)["missing_reviews"] == ["ui"]


def check_edge_cases(core):
    malformed = "| Unit | Who | Basis | Other |\n| invalid |\n| x | self | edit | a |"
    parsed = core.parse_unit_lines(malformed)
    assert not parsed["valid"] and len(parsed["invalid"]) == 1
    assert "Invalid assignment columns" in parsed["invalid"][0]["reason"]
    plain = "Unit: inspect who=self basis=readonly"
    for marker in ("## **Plan: complex**", "复杂方案", "复杂方案：", "Plan-ID: P3 (复杂方案)"):
        result = core.plan_gate(core.evaluate({"timeline": []}), marker + "\n" + plain)
        assert result["reason_code"] == "invalid_plan" and "merge sections" in result["reason"], result
    case = json.loads((SUITE / "cases/windows-case-paths.json").read_text(encoding="utf-8"))
    timeline = case["steps"][0]["timeline"]
    posix = core.evaluate(dict(timeline=timeline, cwd="/mnt/c/ws"))
    assert core.edit_gate(posix, "src/api/user.cs")["decision"] == "allow"
    assert core.edit_gate(posix, "src/Api/user.cs")["reason_code"] == "delegated_file"
    for cwd in (r"C:\ws", r"\\server\share", r"workspace\sub"):
        windows = core.evaluate(dict(timeline=timeline, cwd=cwd))
        assert core.edit_gate(windows, "SRC/API/user.cs")["reason_code"] == "delegated_file"
        assert core.plan_gate(windows, "Unit: x who=self basis=edit files=src/API/x")["reason_code"] == "plan_conflict"


def main():
    check_manifest()
    sys.path.insert(0, str(CORE.parent))
    import gate_core
    check_parsing(gate_core)
    check_plan(gate_core)
    check_tables(gate_core)
    check_boundaries(gate_core)
    check_review_matrix(gate_core)
    check_rework(gate_core)
    check_superseding_paths(gate_core)
    check_historical_acceptance(gate_core)
    check_unnamed_work(gate_core)
    check_edge_cases(gate_core)
    total = sum(replay(gate_core, key) for key in sorted(CASES))
    print(f"PASS gate core: {len(CASES)} cases, {total} steps, parsing, plan checks, stdlib imports and manifest hashes")


if __name__ == "__main__":
    main()
