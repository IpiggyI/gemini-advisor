#!/usr/bin/env python3
"""Process tests for hooks/plan-gate.py."""
import json
import tempfile

from test_edit_gate import APPROVE, SELF, TABLE, WORK, check, reject, run_hook, setup, transcript


def plan(repo, text, **fields):
    return run_hook(repo, {"name": "exit_plan_mode", "args": {"plan": text}}, **fields)


def approvals(repo):
    transcript(repo)
    check(plan(repo, "", conversationId="child"))
    check(plan(repo, SELF, transcriptPath=str(repo.parent / "missing"), warning="Cannot read transcript"), "Plan-ID:")
    check(plan(repo, SELF), "Plan-ID:")
    transcript(repo, APPROVE, TABLE)
    check(plan(repo, WORK), "Plan-ID:")
    check(plan(repo, "Unit: survey who=self basis=readonly"))
    transcript(repo, TABLE, APPROVE)
    check(plan(repo, SELF + "\n" + WORK))
    check(plan(repo, SELF, git=False))
    check(plan(repo, "Unit: fix who=self files=src/api/x.py basis=patch"), "approved table")
    check(plan(repo, WORK.replace("backend-api", "other")), "approved table")
    transcript(repo, TABLE, APPROVE, "撤销 P1")
    check(plan(repo, SELF, git=False), "Plan-ID:")
    transcript(repo, TABLE, APPROVE, "Plan-ID: P1\n" + WORK, APPROVE)
    check(plan(repo, SELF), "new Plan-ID")
    transcript(repo, "Plan-ID: P1\n" + WORK, APPROVE)
    check(plan(repo, SELF), "approved table")


def unit_lines(repo):
    transcript(repo, TABLE, APPROVE)
    for text in ("", None, "## Steps\n1. Edit code"):
        check(plan(repo, text), "at least one assignment")
    check(plan(repo, "Unit: api who=codex basis=backend"), "scene=")
    check(plan(repo, "Unit: api who=self scene=work basis=local"), "scene=")

    # Unit lines tolerate list markers, backtick wrapping and any field order.
    for good_line in (
        "- `Unit: fix-bug who=self basis=bounded patch`",
        "`Unit: unclosed who=self basis=missing closing backtick",
        "1. Unit: backend-api basis=isolated module who=codex scene=work",
        "2) `Unit: review-pass scene=review who=codex basis=correctness check`",
        "* Unit: docs who=self dial=unused basis=wording fix",
        "Unit: who-check who=self basis=补全 who=self 检查",
    ):
        check(plan(repo, good_line))
    for bad_line in (
        "- `Unit: who=self basis=no name`",
        "Unit: no-basis who=self basis=",
        "`Unit: api basis=backend who=codex`",
    ):
        check(plan(repo, bad_line), "scene=" if "codex" in bad_line else "malformed Unit line")


def complex_plan(repo):
    transcript(repo, TABLE, APPROVE)
    # Complex plan checks (all markdown variants + CRLF must enforce merge sections + receipt).
    valid_hash = "a" * 64
    for variant in (
        "Plan: complex",
        "**Plan: complex**",
        "## Plan: complex",
        "Plan: complex\r",
        "## Plan: complex\r",
    ):
        sep = "\r\n" if variant.endswith("\r") else "\n"
        clean_var = variant.rstrip("\r")
        missing_sections = f"{clean_var}{sep}Unit: backend-api who=codex scene=work basis=multi-file{sep}Codex: {valid_hash}{sep}"
        check(plan(repo, missing_sections), "four merge sections")

    merge_headers = "\n".join([
        "Plan: complex",
        "## 一致结论",
        "## 采纳增量",
        "## 代码核验排除项",
        "## 待拍板分歧",
        "Unit: backend-api who=codex scene=work basis=multi-file",
    ])
    check(plan(repo, merge_headers), "Codex:")
    text = merge_headers + f"\nCodex: {valid_hash}\n"
    receipt = repo / ".gemini-advisor" / "receipts" / f"{valid_hash}.json"
    check(plan(repo, text), "scene=plan")
    for scene, status in (("check", "complete"), ("plan", "codex_failed"), ("plan", "complete")):
        data = {"spec_hash": valid_hash, "scene": scene, "error_class": status}
        receipt.write_text(json.dumps(data), encoding="utf-8")
        check(plan(repo, text), "" if (scene, status) == ("plan", "complete") else "scene=plan")
    check(plan(repo, text.replace(valid_hash, valid_hash[:12])))
    check(plan(repo, text.replace(valid_hash, valid_hash[:11])), "scene=plan")
    check(plan(repo, text.replace("\n", "\r\n")))
    check(plan(repo, text.replace(valid_hash, "b" * 64)), "scene=plan")
    transcript(repo, TABLE, APPROVE, "豁免验收")
    check(plan(repo, text), "run git commit directly")
    transcript(repo, TABLE, APPROVE)
    reject(repo, "d")
    reject(repo, "e")
    check(plan(repo, text), "Stop patching")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        repo = setup(tmp)
        approvals(repo)
        unit_lines(repo)
        complex_plan(repo)
    print("PASS plan-gate approval, conflicts, tolerant Unit lines, complex receipts and closure")


if __name__ == "__main__":
    main()
