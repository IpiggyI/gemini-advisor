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

        hooks = json.loads((PLUGIN_ROOT / "hooks.json").read_text(encoding="utf-8"))
        assert hooks["command-gate"]["PreToolUse"][0]["matcher"] == "^run_command$"
        mcp = {
            "conversationId": "c1",
            "toolCall": {"name": "call_mcp_tool", "args": {"ServerName": "gemini-advisor_codex", "ToolName": "advisor_doctor"}},
        }
        assert run_hook(mcp, home) == {"decision": "allow"}

        # run_command polling block vs benign pipe/quoted allows.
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

        # The shell skips Python for unrelated commands and MCP calls.
        env_no_py = {"PATH": "", "HOME": str(home)}
        unrelated = {"toolCall": {"name": "run_command", "args": {"CommandLine": "ls -la"}}}
        matched = {"toolCall": {"name": "run_command", "args": {"CommandLine": bad_cmds[0]}}}
        for payload in (unrelated, mcp, matched):
            result = subprocess.run(
                ["/bin/sh", str(RUNNER_SH), "command-gate"],
                input=json.dumps(payload).encode("utf-8"),
                capture_output=True,
                env=env_no_py,
            )
            assert result.returncode == 0
            assert json.loads(result.stdout) == {"decision": "allow"}
            if payload is matched:
                assert b"python runtime missing" in result.stderr
            else:
                assert result.stderr == b""

        assert not (home / ".gemini-advisor" / "telemetry.jsonl").exists()
    print("PASS all command-gate assertions (MCP passthrough, poll block, pipe/quote allow, sh fast-path)")


if __name__ == "__main__":
    main()
