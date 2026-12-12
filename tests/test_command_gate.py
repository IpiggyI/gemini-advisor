#!/usr/bin/env python3
"""Tests for hooks/command-gate.py and hooks/run-hook.sh fast-path."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"
HOOK = PLUGIN_ROOT / "hooks" / "command-gate.py"
RUNNER_SH = PLUGIN_ROOT / "hooks" / "run-hook.sh"


def run_hook(payload, home_dir):
    env = os.environ.copy()
    env["HOME"] = str(home_dir)
    env["USERPROFILE"] = str(home_dir)
    raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    res = subprocess.run([sys.executable, str(HOOK)], input=raw.encode("utf-8"), capture_output=True, env=env)
    assert res.returncode == 0, res.stderr.decode("utf-8", "replace")
    assert res.stderr == b"", res.stderr.decode("utf-8", "replace")
    return json.loads(res.stdout.decode("utf-8"))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"

        assert run_hook("not json", home) == {"decision": "allow"}

        # 1. MCP call_mcp_tool injection for all 4 tools (dict and string Arguments).
        for tool_name in ("advisor_dispatch", "advisor_review", "advisor_status", "advisor_doctor"):
            out = run_hook(
                {
                    "hookEventName": "PreToolUse",
                    "conversationId": "conv-root-99",
                    "rootConversationId": "conv-root-99",
                    "cwd": tmp,
                    "toolCall": {
                        "name": "call_mcp_tool",
                        "args": {
                            "ServerName": "gemini-advisor_codex",
                            "ToolName": tool_name,
                            "Arguments": {"scene": "check", "objective": "inspect"},
                        },
                    },
                },
                home,
            )
            assert out == {
                "decision": "allow",
                "overwrite": {
                    "Arguments": {
                        "scene": "check",
                        "objective": "inspect",
                        "_injected_conv_id": "conv-root-99",
                    }
                },
            }, (tool_name, out)

        out_str = run_hook(
            {
                "conversationId": "conv-str-1",
                "toolCall": {
                    "name": "call_mcp_tool",
                    "args": {
                        "ServerName": "gemini-advisor_codex",
                        "ToolName": "advisor_status",
                        "Arguments": '{"spec_hash":"abc"}',
                    },
                },
            },
            home,
        )
        assert out_str["overwrite"]["Arguments"] == {"spec_hash": "abc", "_injected_conv_id": "conv-str-1"}

        # Unrelated MCP server or tool stays untouched (no overwrite).
        unrelated = run_hook(
            {
                "conversationId": "conv-1",
                "toolCall": {
                    "name": "call_mcp_tool",
                    "args": {"ServerName": "other_mcp", "ToolName": "advisor_dispatch", "Arguments": {"x": 1}},
                },
            },
            home,
        )
        assert unrelated == {"decision": "allow"}, unrelated

        # 2. run_command polling block vs benign pipe/quoted allows.
        bad_cmds = (
            'node "/p/scripts/run-codex.mjs" --spec job.json & sleep 5',
            'node /p/scripts/dispatch.mjs --async && while pgrep -f run-codex.mjs; do sleep 1; done',
            'node.exe C:\\plugin\\scripts\\wait-receipt.mjs --spec-hash x ; until test -f done; do sleep 2; done',
            'node /p/scripts/dispatch.mjs --scene check --async\nsleep 2',
            'node /p/scripts/dispatch.mjs --async;\nsleep 2',
            'node /p/scripts/dispatch.mjs --async &\nsleep 2',
            'node /p/scripts/dispatch.mjs --async\n\nsleep 2',
            'node /p/scripts/dispatch.mjs # don\'t poll\nsleep 1',
            'node .\\scripts\\dispatch.mjs --async; sleep 2',
        )
        for bad_cmd in bad_cmds:
            res = run_hook(
                {
                    "conversationId": "conv-poll-1",
                    "cwd": tmp,
                    "toolCall": {"name": "run_command", "args": {"CommandLine": bad_cmd}},
                },
                home,
            )
            assert res["decision"] == "deny" and "dispatch.mjs --async" in res["reason"], (bad_cmd, res)

        for ok_cmd in (
            'grep run-codex.mjs notes.log | while read line; do echo "$line"; done',
            'node /p/scripts/dispatch.mjs --scene check --objective "while sleep 5" --cwd .',
            'node /p/scripts/dispatch.mjs --objective "a;\nsleep 2" --cwd .',
            'node /p/scripts/dispatch.mjs # example; sleep 1',
            'node /p/scripts/wait-receipt.mjs --spec-hash abc123 --cwd .',
            'node /other/tool.js --flag dispatch.mjs & sleep 1',
            'node .\\other\\tool.js dispatch.mjs; sleep 1',
            'git status -s',
        ):
            res = run_hook(
                {
                    "conversationId": "conv-ok-1",
                    "cwd": tmp,
                    "toolCall": {"name": "run_command", "args": {"CommandLine": ok_cmd}},
                },
                home,
            )
            assert res == {"decision": "allow"}, (ok_cmd, res)

        # 3. run-hook.sh fast-path short-circuit avoids Python completely on unrelated run_command.
        env_no_py = {"PATH": "", "HOME": str(home)}
        unrelated_payload = json.dumps({"toolCall": {"name": "run_command", "args": {"CommandLine": "ls -la"}}})
        sh_fast = subprocess.run(
            ["/bin/sh", str(RUNNER_SH), "command-gate"],
            input=unrelated_payload.encode("utf-8"),
            capture_output=True,
            env=env_no_py,
        )
        assert sh_fast.returncode == 0 and sh_fast.stderr == b""
        assert json.loads(sh_fast.stdout.decode("utf-8")) == {"decision": "allow"}

        matched_payload = json.dumps({
            "conversationId": "c1",
            "toolCall": {"name": "call_mcp_tool", "args": {"ServerName": "gemini-advisor_codex", "ToolName": "advisor_doctor"}},
        })
        sh_nopy = subprocess.run(
            ["/bin/sh", str(RUNNER_SH), "command-gate"],
            input=matched_payload.encode("utf-8"),
            capture_output=True,
            env=env_no_py,
        )
        assert sh_nopy.returncode == 0
        assert json.loads(sh_nopy.stdout.decode("utf-8")) == {"decision": "allow"}
        assert b"python runtime missing" in sh_nopy.stderr

        telemetry = [json.loads(ln) for ln in (home / ".gemini-advisor" / "telemetry.jsonl").read_text().splitlines()]
        actions = [e.get("action") for e in telemetry]
        assert actions.count("mcp_inject") == 5 and actions.count("poll_block") == len(bad_cmds), actions
    print("PASS all command-gate assertions (MCP _injected_conv_id, poll block, pipe/quote allow, sh fast-path)")


if __name__ == "__main__":
    main()
