#!/usr/bin/env python3
"""Tests for hooks/plan-gate.py."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK = REPO_ROOT / "plugins" / "gemini-advisor" / "hooks" / "plan-gate.py"


def run_hook(payload, home_dir):
    env = os.environ.copy()
    env["HOME"] = str(home_dir)
    env["USERPROFILE"] = str(home_dir)
    raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    res = subprocess.run([sys.executable, str(HOOK)], input=raw.encode("utf-8"), capture_output=True, env=env)
    assert res.returncode == 0, res.stderr.decode("utf-8", "replace")
    assert res.stderr == b"", res.stderr.decode("utf-8", "replace")
    return json.loads(res.stdout.decode("utf-8"))


def make_payload(plan, cwd, *, conv="c1", root="c1"):
    return {
        "hookEventName": "PreToolUse",
        "conversationId": conv,
        "rootConversationId": root,
        "cwd": str(cwd),
        "toolCall": {"name": "exit_plan_mode", "args": {"plan": plan}},
    }


def main():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"
        cwd = Path(tmp) / "repo"
        receipts = cwd / ".gemini-advisor" / "receipts"
        receipts.mkdir(parents=True)

        assert run_hook("not json", home) == {"decision": "allow"}
        assert run_hook(make_payload("", cwd), home)["decision"] == "deny"
        assert run_hook(make_payload("## Steps\n1. Edit code", cwd), home)["decision"] == "deny"

        bad_codex = run_hook(make_payload("Unit: api who=codex basis=backend", cwd), home)
        assert bad_codex["decision"] == "deny" and "scene=" in bad_codex["reason"], bad_codex

        bad_self = run_hook(make_payload("Unit: api who=self scene=work basis=local", cwd), home)
        assert bad_self["decision"] == "deny", bad_self

        # Subagent exempt.
        assert run_hook(make_payload("", cwd, conv="sub-1", root="c1"), home) == {"decision": "allow"}

        # Valid simple plan.
        simple_plan = "Plan summary\nUnit: fix-bug who=self basis=bounded patch\nUnit: backend-api who=codex scene=work basis=isolated module\n"
        assert run_hook(make_payload(simple_plan, cwd), home) == {"decision": "allow"}

        # Unit lines tolerate list markers, backtick wrapping and any field order.
        for good_line in (
            "- `Unit: fix-bug who=self basis=bounded patch`",
            "`Unit: unclosed who=self basis=missing closing backtick",
            "1. Unit: backend-api basis=isolated module who=codex scene=work",
            "2) `Unit: review-pass scene=review who=codex basis=correctness check`",
            "* Unit: docs who=self dial=unused basis=wording fix",
            "Unit: who-check who=self basis=补全 who=self 检查",
        ):
            assert run_hook(make_payload(good_line, cwd), home) == {"decision": "allow"}, good_line
        for bad_line in (
            "- `Unit: who=self basis=no name`",
            "Unit: no-basis who=self basis=",
            "`Unit: api basis=backend who=codex`",
        ):
            res_bad = run_hook(make_payload(bad_line, cwd), home)
            assert res_bad["decision"] == "deny" and "invalid Unit line" in res_bad["reason"], (bad_line, res_bad)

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
            missing_sections = f"{clean_var}{sep}Unit: core who=codex scene=work basis=multi-file{sep}Codex: {valid_hash}{sep}"
            res_var = run_hook(make_payload(missing_sections, cwd), home)
            assert res_var["decision"] == "deny" and "four merge sections" in res_var["reason"], (variant, res_var)

        merge_headers = "\n".join([
            "Plan: complex",
            "## 一致结论",
            "## 采纳增量",
            "## 代码核验排除项",
            "## 待拍板分歧",
            "Unit: core who=codex scene=work basis=multi-file",
        ])
        assert run_hook(make_payload(merge_headers, cwd), home)["decision"] == "deny"

        with_wrong_receipt = merge_headers + f"\nCodex: {valid_hash}\n"
        (receipts / f"{valid_hash}.json").write_text(json.dumps({"scene": "check", "error_class": "complete"}), encoding="utf-8")
        assert run_hook(make_payload(with_wrong_receipt, cwd), home)["decision"] == "deny"

        (receipts / f"{valid_hash}.json").write_text(json.dumps({"scene": "plan", "error_class": "codex_failed"}), encoding="utf-8")
        assert run_hook(make_payload(with_wrong_receipt, cwd), home)["decision"] == "deny"

        (receipts / f"{valid_hash}.json").write_text(json.dumps({"scene": "plan", "error_class": "complete"}), encoding="utf-8")
        assert run_hook(make_payload(with_wrong_receipt, cwd), home) == {"decision": "allow"}
        assert run_hook(make_payload(with_wrong_receipt.replace("\n", "\r\n"), cwd), home) == {"decision": "allow"}

        assert not (home / ".gemini-advisor" / "telemetry.jsonl").exists()
    print("PASS all plan-gate assertions (simple, tolerant Unit lines, codex scene, complex merge + plan receipt, subagent)")


if __name__ == "__main__":
    main()
