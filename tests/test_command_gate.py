#!/usr/bin/env python3
"""Tests for hooks/command-gate.py and hooks/run-hook.sh fast-path."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from test_edit_gate import APPROVE, TABLE, reject, setup, transcript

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


def session(repo):
    return dict(conversationId="test", rootConversationId="test", cwd=str(repo), workspacePaths=[str(repo)],
                transcriptPath=str(repo.parent / "transcript.jsonl"))


def launch(data, name, *, warning="", **env):
    result = subprocess.run(["/bin/sh", RUNNER_SH, name], input=json.dumps(data), capture_output=True,
                            encoding="utf-8", cwd=data["cwd"], env={**os.environ, **env})
    assert result.returncode == 0, result
    assert (warning in result.stderr if warning else not result.stderr), result.stderr
    return json.loads(result.stdout)


def command(data, cmd, **options):
    call = dict(name="run_command", args={"CommandLine": cmd})
    return launch(dict(data, toolCall=call), "command-gate", **options)


def denied(result, path):
    assert result["decision"] == "deny", result
    assert result["reason"].startswith("gemini-advisor command gate: ") and path in result["reason"], result


def obligations(repo):
    data = session(repo)
    transcript(repo, TABLE, APPROVE)
    for cmd in ("git commit -m fix", "git -C nested push", "git.exe PUSH"):
        denied(command(data, cmd), "src/api/")
    args = dict(ServerName="gemini-advisor_codex", ToolName="advisor_review")

    def mcp(value, **fields):
        return launch(dict(data, toolCall=dict(name="call_mcp_tool", args=value), **fields), "command-gate")

    reject(repo, "d")
    assert mcp(args) == {"decision": "allow"}
    reject(repo, "e")
    denied(mcp(args), "Stop patching")
    denied(mcp(json.dumps(args)), "Stop patching")
    denied(command(data, "git push"), "Stop patching")
    for other in (dict(args, ServerName="other"), dict(args, ToolName="advisor_dispatch"), "{advisor_review"):
        assert mcp(other, transcriptPath="missing") == {"decision": "allow"}
    transcript(repo, TABLE, APPROVE, "豁免验收")
    assert command(data, "git commit") == {"decision": "allow"}


def launcher_runtime(tmp):
    fallback = Path(tmp) / "python"
    fallback.symlink_to(sys.executable)
    payload = json.dumps({"toolCall": {"name": "run_command", "args": {"CommandLine": "node dispatch.mjs; sleep 1"}}})
    def run():
        return subprocess.run(["/bin/sh", RUNNER_SH, "command-gate"], input=payload,
                              capture_output=True, text=True, env={"PATH": tmp})

    assert json.loads(run().stdout)["decision"] == "deny"
    first = Path(tmp) / "python3"
    first.symlink_to("/bin/false")
    result = run()
    assert result.returncode == 1 and not result.stdout, result


def main():
    with tempfile.TemporaryDirectory() as tmp:
        launcher_runtime(tmp)
        home = Path(tmp) / "home"

        assert run_hook("not json", home) == {"decision": "allow"}

        hooks = json.loads((PLUGIN_ROOT / "hooks.json").read_text(encoding="utf-8"))
        assert "read-gate" not in json.dumps(hooks)
        assert hooks["command-gate"]["PreToolUse"][0]["matcher"] == "^(?:run_command|call_mcp_tool)$"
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
    with tempfile.TemporaryDirectory() as tmp:
        obligations(setup(tmp))
    print("PASS command-gate registration, polling, shell filter, commit and review cap")


if __name__ == "__main__":
    main()
