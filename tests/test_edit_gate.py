#!/usr/bin/env python3
"""Tests for hooks/edit-gate.py."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK = REPO_ROOT / "plugins" / "gemini-advisor" / "hooks" / "edit-gate.py"


def run_hook(payload, home_dir):
    env = os.environ.copy()
    env["HOME"] = str(home_dir)
    env["USERPROFILE"] = str(home_dir)
    raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    res = subprocess.run([sys.executable, str(HOOK)], input=raw.encode("utf-8"), capture_output=True, env=env)
    assert res.returncode == 0, res.stderr.decode("utf-8", "replace")
    assert res.stderr == b"", res.stderr.decode("utf-8", "replace")
    return json.loads(res.stdout.decode("utf-8"))


def write_transcript(path, rows):
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def payload_for(target, repo, transcript_path, *, tool="write_file", conv="conv-1", root=None):
    return {
        "hookEventName": "PreToolUse",
        "conversationId": conv,
        "rootConversationId": conv if root is None else root,
        "cwd": str(repo),
        "workspacePaths": [str(repo)],
        "transcriptPath": str(transcript_path),
        "toolCall": {"name": tool, "args": {"Path": str(target)}},
    }


def main():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"
        repo = Path(tmp) / "repo"
        outside = Path(tmp) / "outside"
        repo.mkdir()
        outside.mkdir()
        t_full = Path(tmp) / "transcript_full.jsonl"
        t_compact = Path(tmp) / "transcript.jsonl"
        t_compact.write_text("", encoding="utf-8")

        # 1. Malformed input and exemptions allow silently without transcript or lock.
        assert run_hook("bad json", home) == {"decision": "allow"}
        write_transcript(t_full, [{"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 0, "content": "hi"}])

        exempt_targets = [
            repo / ".scratch" / "spec.md",
            repo / "docs" / "adr" / "0005.md",
            repo / "docs" / "agents" / "guide.md",
            repo / ".memory" / "note.md",
            repo / ".trellis" / "task.md",
            repo / ".gemini-advisor" / "pending" / "p.json",
            repo / "AGENTS.md",
            repo / "CONTEXT.md",
            repo / "GEMINI.md",
            Path("/tmp/scratch-probe.txt"),
            outside / "other.py",
        ]
        for tgt in exempt_targets:
            assert run_hook(payload_for(tgt, repo, t_full), home) == {"decision": "allow"}, tgt
        assert run_hook(payload_for(repo / "src" / "app.py", repo, t_full, conv="sub-1", root="conv-1"), home) == {"decision": "allow"}

        # 2. Same-message PLANNER_RESPONSE.content with coding who=self Unit passes on first attempt (0 false positives).
        app_py = repo / "src" / "app.py"
        write_transcript(t_full, [
            {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 0, "content": "fix typo"},
            {"type": "PLANNER_RESPONSE", "content": "Unit: typo-fix who=self basis=bounded one-line fix", "tool_calls": [{"name": "edit_file"}]},
        ])
        assert run_hook(payload_for(app_py, repo, t_compact, tool="edit_file", conv="conv-unit"), home) == {"decision": "allow"}

        # 3. Unit in thinking only or inside code fence still denies once; 2nd call under same step_index allows.
        write_transcript(t_full, [
            {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 2, "content": "edit feature"},
            {
                "type": "PLANNER_RESPONSE",
                "thinking": "Unit: hidden-only who=self basis=thinking",
                "content": "```text\nUnit: example-only who=self basis=fenced example\n```",
            },
        ])
        d1 = run_hook(payload_for(app_py, repo, t_full, conv="conv-deny"), home)
        assert d1["decision"] == "deny" and "Unit:" in d1["reason"], d1
        d2 = run_hook(payload_for(app_py, repo, t_full, conv="conv-deny"), home)
        assert d2 == {"decision": "allow"}, d2
        assert run_hook(payload_for(app_py, repo, t_full, conv="conv-other"), home)["decision"] == "deny"

        # New USER_INPUT resets deny-once.
        write_transcript(t_full, [
            {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 2, "content": "old"},
            {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 5, "content": "read-only check"},
            {"type": "PLANNER_RESPONSE", "content": "Unit: check who=self basis=只读排查代码"},
        ])
        d3 = run_hook(payload_for(app_py, repo, t_full, conv="conv-deny"), home)
        assert d3["decision"] == "deny" and "read-only" in d3["reason"], d3

        # 4. Non-self Unit denies once.
        write_transcript(t_full, [
            {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 7, "content": "delegate"},
            {"type": "PLANNER_RESPONSE", "content": "Unit: api who=codex scene=work basis=backend"},
        ])
        d4 = run_hook(payload_for(app_py, repo, t_full, conv="conv-nonself"), home)
        assert d4["decision"] == "deny" and "who=self" in d4["reason"], d4

        # 5. Approved exit_plan_mode allows subsequent edits; rejected exit_plan_mode does not.
        write_transcript(t_full, [
            {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 9, "content": "build"},
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "exit_plan_mode", "args": {"plan": "Unit: step1 who=self basis=plan"}}],
            },
            {"type": "GENERIC", "status": "ERROR", "content": "denied earlier"},
        ])
        d5 = run_hook(payload_for(app_py, repo, t_full, conv="conv-plan"), home)
        assert d5["decision"] == "deny", d5

        write_transcript(t_full, [
            {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 12, "content": "build"},
            {
                "type": "PLANNER_RESPONSE",
                "tool_calls": [{"name": "exit_plan_mode", "args": {"plan": "Unit: step1 who=self basis=plan"}}],
            },
            {"type": "GENERIC", "status": "DONE", "content": "User accepted. Plan mode is off."},
        ])
        assert run_hook(payload_for(app_py, repo, t_full, conv="conv-plan"), home) == {"decision": "allow"}

        # An approved plan authorizes writes only through a coding who=self unit.
        for plan_conv, plan_text in (
            ("conv-plan-codex", "Unit: api who=codex scene=work basis=backend"),
            ("conv-plan-readonly", "Unit: survey who=self basis=只读排查"),
        ):
            write_transcript(t_full, [
                {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 13, "content": "build"},
                {"type": "PLANNER_RESPONSE", "tool_calls": [{"name": "exit_plan_mode", "args": {"plan": plan_text}}]},
                {"type": "GENERIC", "status": "DONE", "content": "User accepted. Plan mode is off."},
            ])
            d_plan = run_hook(payload_for(app_py, repo, t_full, conv=plan_conv), home)
            assert d_plan["decision"] == "deny", (plan_text, d_plan)

        # A visible Unit line wrapped in backticks under a list marker counts as a declaration.
        write_transcript(t_full, [
            {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 14, "content": "fix"},
            {"type": "PLANNER_RESPONSE", "content": "- `Unit: typo-fix who=self basis=bounded one-line fix`"},
        ])
        assert run_hook(payload_for(app_py, repo, t_full, conv="conv-backtick"), home) == {"decision": "allow"}

        # Repo directory named `temp` is NOT misclassified as system temp.
        repo_temp = repo / "src" / "temp" / "helper.py"
        write_transcript(t_full, [
            {"type": "USER_INPUT", "source": "USER_EXPLICIT", "step_index": 15, "content": "add helper"},
        ])
        d6 = run_hook(payload_for(repo_temp, repo, t_full, conv="conv-repotemp"), home)
        assert d6["decision"] == "deny", d6

        assert not (home / ".gemini-advisor" / "telemetry.jsonl").exists()
    print("PASS all edit-gate assertions (exemptions, same-msg Unit, thinking ignored, readonly/non_self, deny-once, plan approval via coding who=self only, backtick Unit line, repo temp not skipped)")


if __name__ == "__main__":
    main()
