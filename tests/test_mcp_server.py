#!/usr/bin/env python3
"""Offline stdio JSON-RPC 2.0 tests for plugins/gemini-advisor/scripts/mcp-server.mjs."""
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from test_runner_contract import (
    REMOVED, catalog, check_routing, clock_jump, routing_fixture, runner_env, seed_prior_receipt, write_executable,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"
NODE = shutil.which("node")
GIT = shutil.which("git")
CANARY_VALUE = "super-secret-canary-999"


def setup_plugin_fixture(tmp):
    plugin = Path(tmp) / "plugin"
    scripts = plugin / "scripts"
    orch = plugin / "skills" / "orchestration"
    scenes = orch / "scenes"
    scripts.mkdir(parents=True, exist_ok=True)
    scenes.mkdir(parents=True, exist_ok=True)

    shutil.copy2(PLUGIN_ROOT / "plugin.json", plugin / "plugin.json")
    shutil.copy2(PLUGIN_ROOT / "mcp_config.json", plugin / "mcp_config.json")
    for name in (
        "mcp-server.mjs",
        "dispatch.mjs",
        "wait-receipt.mjs",
        "run-codex.mjs",
        "runner-common.mjs",
        "codex-models.mjs",
    ):
        shutil.copy2(PLUGIN_ROOT / "scripts" / name, scripts / name)

    shutil.copy2(PLUGIN_ROOT / "skills" / "orchestration" / "routing-profile.md", orch / "routing-profile.md")
    shutil.copy2(PLUGIN_ROOT / "skills" / "orchestration" / "lane-preamble.md", orch / "lane-preamble.md")
    shutil.copy2(PLUGIN_ROOT / "skills" / "orchestration" / "lane-preamble-report.md", orch / "lane-preamble-report.md")
    shutil.copytree(PLUGIN_ROOT / "skills/orchestration/scenes", scenes, dirs_exist_ok=True)
    return plugin


def fake_codex(directory):
    write_executable(
        directory,
        "codex",
        """#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
with open(os.environ["CALL_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(args) + "\\n")
if args == ["--version"]:
    print("codex-cli 0.177.3")
    raise SystemExit(0)
prompt = sys.stdin.read()
Path(os.environ["PROMPT_LOG"]).write_text(prompt, encoding="utf-8")
delay = float(os.environ.get("CODEX_DELAY_SEC", "0"))
print(json.dumps({"type": "thread.started", "thread_id": "mcp-codex-sess-1"}), flush=True)
if delay > 0:
    time.sleep(delay)
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "ACCEPT\\nMCP review complete."}}), flush=True)
print(json.dumps({"type": "turn.completed"}), flush=True)
""",
    )


def init_git_repo(cwd):
    subprocess.run([GIT, "-C", str(cwd), "init"], check=True, capture_output=True)
    subprocess.run([GIT, "-C", str(cwd), "config", "user.name", "Test"], check=True, capture_output=True)
    subprocess.run([GIT, "-C", str(cwd), "config", "user.email", "test@example.com"], check=True, capture_output=True)
    (cwd / "app.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run([GIT, "-C", str(cwd), "add", "app.py"], check=True, capture_output=True)
    subprocess.run([GIT, "-C", str(cwd), "commit", "-m", "init"], check=True, capture_output=True)
    (cwd / "app.py").write_text("x = 2\n", encoding="utf-8")


class McpClient:
    def __init__(self, server_path, env):
        self.proc = subprocess.Popen(
            [NODE, str(server_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=env,
        )
        self.lines = queue.Queue()
        self.stderr_lines = []
        self._out_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._err_thread = threading.Thread(target=self._read_stderr, daemon=True)
        self._out_thread.start()
        self._err_thread.start()

    def _read_stdout(self):
        for line in self.proc.stdout:
            if line.strip():
                self.lines.put(json.loads(line))

    def _read_stderr(self):
        for line in self.proc.stderr:
            self.stderr_lines.append(line)

    def send(self, payload):
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()

    def recv(self, timeout=5.0):
        return self.lines.get(timeout=timeout)

    def request(self, req_id, method, params=None, timeout=6.0):
        msg = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            msg["params"] = params
        self.send(msg)
        resp = self.recv(timeout=timeout)
        assert resp["id"] == req_id, (req_id, resp)
        return resp

    def close(self, timeout=3.0):
        if self.proc.stdin and not self.proc.stdin.closed:
            self.proc.stdin.close()
        return self.proc.wait(timeout=timeout)


def make_env(tmp, bin_dir, extra=None):
    home = Path(tmp) / "home"
    home.mkdir(parents=True, exist_ok=True)
    path_parts = [str(bin_dir), str(Path(sys.executable).parent)]
    if GIT:
        path_parts.append(str(Path(GIT).parent))
    path_parts.append("/bin")
    env = runner_env()
    env["PATH"] = os.pathsep.join(path_parts)
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["GEMINI_TEST_SECRET_CANARY"] = CANARY_VALUE
    if extra:
        env.update(extra)
    return env, home


def case_protocol_tools_doctor_and_dispatch():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin_fixture(tmp)
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        cwd = Path(tmp) / "repo"
        cwd.mkdir()
        init_git_repo(cwd)
        call_log = Path(tmp) / "calls.jsonl"
        prompt_log = Path(tmp) / "prompt.txt"
        env, home = make_env(tmp, bin_dir, {"CALL_LOG": str(call_log), "PROMPT_LOG": str(prompt_log)})

        # Check mcp_config.json uses shortened server name "codex".
        cfg = json.loads((plugin / "mcp_config.json").read_text(encoding="utf-8"))
        assert list(cfg["mcpServers"]) == ["codex"], cfg

        client = McpClient(plugin / "scripts" / "mcp-server.mjs", env)
        try:
            init = client.request(1, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test"}})
            assert init["result"]["serverInfo"]["name"] == "codex", init
            client.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            ping = client.request(2, "ping")
            assert ping["result"] == {}, ping

            listed = client.request(3, "tools/list")
            tools = {t["name"]: t for t in listed["result"]["tools"]}
            assert set(tools) == {"advisor_dispatch", "advisor_review", "advisor_status", "advisor_doctor"}, tools
            for tool in tools.values():
                schema = tool["inputSchema"]
                assert "_injected_conv_id" not in schema["properties"], tool
                assert schema["additionalProperties"] is False, tool
            assert tools["advisor_dispatch"]["annotations"]["readOnlyHint"] is False
            for ro in ("advisor_review", "advisor_status", "advisor_doctor"):
                assert tools[ro]["annotations"]["readOnlyHint"] is True, ro
            assert tools["advisor_dispatch"]["inputSchema"]["required"] == ["scene", "cwd", "objective"]
            assert tools["advisor_review"]["inputSchema"]["required"] == ["cwd", "objective"]
            for name in ("advisor_dispatch", "advisor_review"):
                description = tools[name]["inputSchema"]["properties"]["title"]["description"].lower()
                assert all(term in description for term in ("session list", "single line", "80", "objective", "chinese", "24", "6-14", "topic + action", "no file paths", "normalized")), description
                properties = tools[name]["inputSchema"]["properties"]
                assert not REMOVED.intersection(properties)
                for field in ("files", "interfaces", "constraints", "verification"):
                    assert set(properties[field]["type"]) == {"string", "array"}
                assert "enum" not in properties["service_tier"]
            assert "default" not in tools["advisor_review"]["inputSchema"]["properties"]["base_ref"]
            review_desc = tools["advisor_review"]["description"].lower()
            assert "verification" in review_desc and "constraints" in review_desc, review_desc
            constraints_desc = tools["advisor_review"]["inputSchema"]["properties"]["constraints"]["description"].lower()
            assert "verification" in constraints_desc and "read-only" in constraints_desc, constraints_desc
            for name in ("advisor_dispatch", "advisor_review"):
                tool_desc = tools[name]["description"].lower()
                assert "await_command" in tool_desc and "500" in tool_desc and "never poll" in tool_desc, (name, tool_desc)
                assert "kill active runners" in tool_desc and "and stop" not in tool_desc, (name, tool_desc)
                props = tools[name]["inputSchema"]["properties"]
                for field in ("files", "verification", "model", "effort", "no_diff", "force"):
                    assert props[field].get("description"), (name, field, props[field])
                assert "luna, sol, astra" in props["model"]["description"], props["model"]
                assert "review only" in props["no_diff"]["description"].lower(), props["no_diff"]
                assert "300s failure cooldown only" in props["force"]["description"].lower(), props["force"]
            assert "no_diff" in tools["advisor_review"]["inputSchema"]["properties"]["files"]["description"]

            assert tools["advisor_status"]["inputSchema"]["required"] == ["cwd"]
            for name in ("advisor_dispatch", "advisor_review"):
                base = {"objective": "Inspect"}
                if name == "advisor_dispatch":
                    base["scene"] = "plan"
                for fields, hint in (({}, "cwd"), ({"cwd": " "}, "cwd"), ({"cwd": str(plugin)}, "plugin directory")):
                    bad = client.request(40, "tools/call", {"name": name, "arguments": {**base, **fields}})["result"]
                    assert bad["isError"] is True and hint in bad["content"][0]["text"], bad
            assert not (plugin / ".gemini-advisor").exists() and not call_log.exists()
            valid = {"cwd": str(cwd), "objective": "Inspect", "no_diff": True}
            for tool, args, hint in (
                ("advisor_dispatch", {**valid, "scene": "plan", "session_id": "s"}, "resume_session_id"),
                ("advisor_dispatch", {**valid, "scene": "other"}, "scene"),
                ("advisor_dispatch", valid, "scene"),
                ("advisor_dispatch", {**valid, "scene": "check"}, "plan, work, review"),
                ("advisor_review", {**valid, "files": [""]}, "files"),
                ("advisor_review", {**valid, "verification": [1]}, "verification"),
                ("advisor_review", {**valid, "interfaces": {}}, "interfaces"),
                ("advisor_review", {**valid, "unknown": 1}, "unknown"),
                ("advisor_review", {**valid, "unit_names": [1]}, "unit_names"),
                ("advisor_review", {**valid, "async": 1}, "async"),
                ("advisor_doctor", {"unknown": True}, "unknown"),
                ("advisor_status", {}, "cwd"), ("advisor_status", {"cwd": " "}, "cwd"),
                ("advisor_status", {"cwd": str(cwd), "spec_hash": "../abcde"}, "spec_hash"),
            ):
                bad = client.request(40, "tools/call", {"name": tool, "arguments": args})["result"]
                assert bad["isError"] and hint in bad["content"][0]["text"], bad
            assert not call_log.exists() and not (cwd / ".gemini-advisor/pending").exists()

            # advisor_doctor: read-only, runs ONLY `codex --version`, never leaks env canary.
            doc_resp = client.request(4, "tools/call", {"name": "advisor_doctor", "arguments": {"cwd": str(cwd)}})
            assert doc_resp["result"]["isError"] is False, doc_resp
            raw_text = doc_resp["result"]["content"][0]["text"]
            assert CANARY_VALUE not in raw_text, "env canary leaked"
            doc = json.loads(raw_text)
            assert doc["ok"] is True
            assert doc["binaries"]["codex"]["available"] is True
            assert doc["routing_profile"]["valid"] is True
            assert doc["routing_profile"]["scenes"]["review"]["escalation"] == [
                "astra[high]",
            ], doc["routing_profile"]
            assert all(doc["scene_templates"].values())
            codex_calls = [json.loads(line) for line in call_log.read_text(encoding="utf-8").splitlines()]
            assert codex_calls == [["--version"]], codex_calls

            # advisor_dispatch defaults to async execution.
            disp_resp = client.request(5, "tools/call", {
                "name": "advisor_dispatch",
                "arguments": {
                    "scene": "work",
                    "cwd": str(cwd),
                    "objective": "Apply change",
                    "verification": "echo ran > work-sentinel",
                },
            })
            assert disp_resp["result"]["isError"] is False, disp_resp
            disp = json.loads(disp_resp["result"]["content"][0]["text"])
            assert disp["ok"] is True and disp["mode"] == "async"
            spec_hash = disp["spec_hash"]

            wait_res = subprocess.run(
                [NODE, str(plugin / "scripts" / "wait-receipt.mjs"), "--spec-hash", spec_hash, "--cwd", str(cwd), "--poll-ms", "50", "--timeout-sec", "6"],
                capture_output=True, text=True, env=env, timeout=8,
            )
            assert wait_res.returncode == 0, wait_res.stderr
            work = json.loads(Path(disp["receipt_path"]).read_text())
            assert not REMOVED.intersection(work) and (cwd / "work-sentinel").exists()
            assert json.loads(wait_res.stdout)["verification_summary"]["status"] == "passed"

            assert not (home / ".gemini-advisor" / "telemetry.jsonl").exists()

            # advisor_review auto-collects diff by default and skips when no_diff=true.
            rev1 = client.request(6, "tools/call", {
                "name": "advisor_review",
                "arguments": {"cwd": str(cwd), "objective": "Review changes", "async": False, "files": "app.py"},
            })
            assert rev1["result"]["isError"] is False, rev1
            assert "diff --git a/app.py" in prompt_log.read_text(encoding="utf-8")
            reviewed = json.loads(Path(json.loads(rev1["result"]["content"][0]["text"])["receipt_path"]).read_text())
            assert not REMOVED.intersection(reviewed)
            assert prompt_log.read_text().startswith("[车道] Review changes\n")

            rev2 = client.request(7, "tools/call", {
                "name": "advisor_review",
                "arguments": {"cwd": str(cwd), "objective": "\n=== Round 2 ===\nReview without diff",
                              "resume_session_id": "mcp-codex-sess-1", "no_diff": True, "async": False},
            })
            assert rev2["result"]["isError"] is False, rev2
            assert "diff --git a/app.py" not in prompt_log.read_text(encoding="utf-8")
            assert prompt_log.read_text().startswith("[车道] Review without diff\n")
            assert prompt_log.read_text().count("=== Round 2 ===") == 1
            rev3 = client.request(72, "tools/call", {
                "name": "advisor_review",
                "arguments": {"cwd": str(cwd), "objective": "Again", "no_diff": True, "async": False, "resume_session_id": "mcp-codex-sess-1"},
            })
            assert not rev3["result"]["isError"] and prompt_log.read_text().count("=== Round 3 ===") == 1, rev3

            state = cwd / ".gemini-advisor" / "state"
            session = state / "sessions" / "test.json"
            session.parent.mkdir(parents=True)
            root = os.path.normcase(str(cwd.resolve())).replace("\\", "/")
            head = subprocess.check_output([GIT, "rev-parse", "HEAD"], cwd=cwd, text=True).strip()
            blob = subprocess.check_output([GIT, "hash-object", "app.py"], cwd=cwd, text=True).strip()
            session.write_text(json.dumps({"schema_version": 1, "repos": {
                root: {"head_oid": head, "dirty": {"app.py": blob}},
            }}))
            (state / "current-baseline.json").write_text(json.dumps({
                "conversation_id": "test", "state_file": str(session), "updated_at": "2026-12-15T00:00:00Z",
            }))
            constraints_note = "Verification ran: python3 tests/test_mcp_server.py (3/3 passed)"
            for request_id, overrides in ((73, {}), (74, {"base_ref": "HEAD"})):
                review = client.request(request_id, "tools/call", {
                    "name": "advisor_review",
                    "arguments": {
                        "cwd": str(cwd),
                        "objective": "Check baseline",
                        "files": ["app.py"],
                        "constraints": constraints_note,
                        "async": False,
                        **overrides,
                    },
                })
                assert not review["result"]["isError"], review
                prompt_text = prompt_log.read_text(encoding="utf-8")
                assert "diff --git a/app.py" in prompt_text
                assert f"# Constraints\n\n{constraints_note}" in prompt_text
                assert "# Verification" not in prompt_text

            for tool, scene in (("advisor_review", None), ("advisor_dispatch", "plan"), ("advisor_dispatch", "review")):
                args = {"cwd": str(cwd), "objective": "Inspect", "verification": "echo ran > pwned",
                        "files": "app.py", "interfaces": ["one", "two"], "constraints": ["three", "four"],
                        "title": "Multi\nline", "async": False}
                if scene:
                    args["scene"] = scene
                reply = client.request(71, "tools/call", {"name": tool, "arguments": args})["result"]
                assert not reply["isError"] and not (cwd / "pwned").exists(), reply
                report = json.loads(reply["content"][0]["text"])
                prompt = prompt_log.read_text()
                assert "one\ntwo" in prompt and "three\nfour" in prompt and "pwned" not in prompt
                assert "# Verification" not in prompt and "did not run 1" in report["verification_summary"]["message"]
                assert report["verdict"] == (None if scene == "plan" else "ACCEPT")
                assert report["run_status"] == "complete" and report["verification_summary"]["all_passed"] is None
            args.update({"async": True, "model": "future", "service_tier": "other"})
            args.pop("scene")
            reply = client.request(75, "tools/call", {"name": "advisor_review", "arguments": args})["result"]
            launched = json.loads(reply["content"][0]["text"])
            for key in ("files", "title", "verification", "model", "service_tier", "did not run 1",
                        "Pass existing results via files, objective or constraints."):
                assert any(key in warning for warning in launched["warnings"]), launched
            assert not any(warning.startswith("Joined ") or "interfaces" in warning for warning in launched["warnings"]), launched
            waited = subprocess.check_output([NODE, str(plugin / "scripts/wait-receipt.mjs"), "--cwd", str(cwd),
                                              "--spec-hash", launched["spec_hash"], "--poll-ms", "50"], env=env, timeout=8)
            assert json.loads(waited)["verification_summary"]["status"] == "not_run_report" and not (cwd / "pwned").exists()

            # advisor_status single-spec completed + not_found + workspace overview.
            st1 = json.loads(client.request(8, "tools/call", {"name": "advisor_status", "arguments": {"cwd": str(cwd), "spec_hash": spec_hash}})["result"]["content"][0]["text"])
            assert st1["status"] == "completed" and st1["spec_hash"] == spec_hash, st1
            marker = cwd / ".gemini-advisor/running" / f"{spec_hash}.json"
            marker.write_text("{}")
            lookup = {"name": "advisor_status", "arguments": {"cwd": str(cwd), "spec_hash": spec_hash[:12].upper()}}
            unique = client.request(80, "tools/call", lookup)["result"]
            assert json.loads(unique["content"][0]["text"])["spec_hash"] == spec_hash
            other = spec_hash[:12] + "f" * 52
            marker.rename(marker.with_name(other + ".json"))
            ambiguous = client.request(81, "tools/call", lookup)["result"]
            assert ambiguous["isError"] and all(h in ambiguous["content"][0]["text"] for h in (other, spec_hash))
            marker.with_name(other + ".json").unlink()
            st2 = json.loads(client.request(9, "tools/call", {"name": "advisor_status", "arguments": {"cwd": str(cwd), "spec_hash": "abcdef00"}})["result"]["content"][0]["text"])
            assert st2["status"] == "not_found", st2
            st3 = json.loads(client.request(10, "tools/call", {"name": "advisor_status", "arguments": {"cwd": str(cwd)}})["result"]["content"][0]["text"])
            assert st3["recent_receipts"] and "running" in st3 and "pending" in st3, st3
            assert st3["recent_receipts"][0]["codex_session_id"] and st3["recent_receipts"][0]["lane_finished_at"], st3

            recent = next(item for item in st3["recent_receipts"] if item["spec_hash"] == spec_hash)
            for key in ("run_status", "verification_summary", "verdict"):
                assert recent[key] == st1[key] == json.loads(wait_res.stdout)[key], recent

            # Tampered spec_hash inside an on-disk receipt must NEVER enter await_command.
            tampered_path = cwd / ".gemini-advisor" / "receipts" / "tampered01.json"
            tampered_path.write_text(json.dumps({
                "spec_hash": "bad; rm -rf /", "plan_id": "legacy", "escalated": False,
                "scene": "review",
                "error_class": "complete",
            }), encoding="utf-8")
            st_tampered = json.loads(client.request(11, "tools/call", {"name": "advisor_status", "arguments": {"cwd": str(cwd)}})["result"]["content"][0]["text"])
            tampered_entries = [r for r in st_tampered["recent_receipts"] if r["receipt_path"] == str(tampered_path)]
            assert tampered_entries and tampered_entries[0]["await_command"] is None and tampered_entries[0]["spec_hash"] is None, tampered_entries
            tampered_path.unlink()
            clean_reply = client.request(76, "tools/call", {"name": "advisor_review", "arguments": {
                "cwd": str(cwd), "objective": "Clean array args", "files": ["app.py"],
                "interfaces": ["one", "two"], "constraints": ["three", "four"], "no_diff": True, "async": True,
            }})["result"]
            assert not clean_reply["isError"], clean_reply
            clean_launched = json.loads(clean_reply["content"][0]["text"])
            assert clean_launched["warnings"] == [], clean_launched
            waited_clean = subprocess.check_output([NODE, str(plugin / "scripts/wait-receipt.mjs"), "--cwd", str(cwd),
                                                    "--spec-hash", clean_launched["spec_hash"], "--poll-ms", "50"], env=env, timeout=8)
            assert json.loads(waited_clean)["run_status"] == "complete"
            orch = plugin / "skills/orchestration"
            (orch / "scenes/review.md").write_text("Missing frontmatter")
            (orch / "routing-profile.md").unlink()
            diagnosis = client.request(12, "tools/call", {"name": "advisor_doctor"})["result"]
            doc = json.loads(diagnosis["content"][0]["text"])
            assert not doc["ok"] and not doc["routing_profile"]["valid"]
            assert doc["scene_templates"] == {"plan": True, "work": True, "review": False}
        finally:
            code = client.close()
            assert code == 0, (code, client.stderr_lines)
    print("ASSERT mcp protocol: tools/list + doctor readonly + async dispatch + review + status + EOF exit 0")


def case_async_false_timeout_fallback_and_clean_eof():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin_fixture(tmp)
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        cwd = Path(tmp) / "repo"
        cwd.mkdir()
        init_git_repo(cwd)
        env, _ = make_env(tmp, bin_dir, {
            "CALL_LOG": str(Path(tmp) / "calls.jsonl"),
            "PROMPT_LOG": str(Path(tmp) / "prompt.txt"),
            "CODEX_DELAY_SEC": "1.2",
            "GEMINI_ADVISOR_MCP_SYNC_WAIT_MS": "300",
        })

        client = McpClient(plugin / "scripts" / "mcp-server.mjs", env)
        try:
            client.request(1, "initialize", {"protocolVersion": "2024-11-05"})
            t_sync = time.monotonic()
            resp = client.request(2, "tools/call", {
                "name": "advisor_dispatch",
                "arguments": {"scene": "plan", "cwd": str(cwd), "objective": "Slow sync check", "async": False},
            }, timeout=5.0)
            sync_elapsed = time.monotonic() - t_sync
            assert resp["result"]["isError"] is False, resp
            data = json.loads(resp["result"]["content"][0]["text"])
            assert data["ok"] is True and data["status"] == "running_in_background", data
            assert Path(data["running_log"]) == Path(data["running_marker"]).with_suffix(".log")
            assert sync_elapsed < 1.0, sync_elapsed
            assert "await_command" in data and data["spec_hash"]

            # advisor_status reports running before detached worker finishes.
            st = json.loads(client.request(3, "tools/call", {
                "name": "advisor_status",
                "arguments": {"cwd": str(cwd), "spec_hash": data["spec_hash"]},
            })["result"]["content"][0]["text"])
            assert st["status"] in ("running", "completed"), st

            # Wait for detached child to finish so receipt lands cleanly.
            wait_res = subprocess.run(
                [NODE, str(plugin / "scripts" / "wait-receipt.mjs"), "--spec-hash", data["spec_hash"], "--cwd", str(cwd), "--poll-ms", "50", "--timeout-sec", "6"],
                capture_output=True, text=True, env=env, timeout=8,
            )
            assert wait_res.returncode == 0, wait_res.stderr
        finally:
            assert client.close() == 0

        # Tiny GEMINI_ADVISOR_MCP_SYNC_WAIT_MS (e.g. 50ms) caps startup wait too without lingering 3s.
        env_tiny = {**env, "GEMINI_ADVISOR_MCP_SYNC_WAIT_MS": "50", "CODEX_DELAY_SEC": "1.2"}
        client_tiny = McpClient(plugin / "scripts" / "mcp-server.mjs", env_tiny)
        try:
            client_tiny.request(1, "initialize", {"protocolVersion": "2024-11-05"})
            t_tiny = time.monotonic()
            resp_tiny = client_tiny.request(2, "tools/call", {
                "name": "advisor_dispatch",
                "arguments": {"scene": "plan", "cwd": str(cwd), "objective": "Tiny sync deadline", "async": False},
            }, timeout=5.0)
            tiny_elapsed = time.monotonic() - t_tiny
            tiny_data = json.loads(resp_tiny["result"]["content"][0]["text"])
            assert resp_tiny["result"]["isError"] is False and tiny_data["status"] == "running_in_background", resp_tiny
            assert Path(tiny_data["running_log"]) == Path(tiny_data["running_marker"]).with_suffix(".log")
            assert tiny_elapsed < 0.5, (tiny_elapsed, resp_tiny)
        finally:
            assert client_tiny.close() == 0

        # Closing stdin while async: false is mid-wait exits immediately without waiting 30s.
        env_long = {**env, "GEMINI_ADVISOR_MCP_SYNC_WAIT_MS": "30000", "CODEX_DELAY_SEC": "1.5"}
        client2 = McpClient(plugin / "scripts" / "mcp-server.mjs", env_long)
        client2.request(1, "initialize", {"protocolVersion": "2024-11-05"})
        client2.send({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "advisor_dispatch",
                "arguments": {"scene": "plan", "cwd": str(cwd), "objective": "Abort on EOF", "async": False},
            },
        })
        time.sleep(0.25)
        t0 = time.monotonic()
        exit_code = client2.close(timeout=2.0)
        elapsed = time.monotonic() - t0
        assert exit_code == 0 and elapsed < 1.5, (exit_code, elapsed)
        # Wait briefly if detached worker is still winding down inside temp dir so cleanup won't fail.
        time.sleep(1.6)
    print("ASSERT mcp async:false fallback + stdin EOF clean exit verified")


def case_routing():
    with tempfile.TemporaryDirectory() as tmp:
        cwd, bin_dir, extra = routing_fixture(tmp)
        server = setup_plugin_fixture(tmp) / "scripts" / "mcp-server.mjs"
        env, _ = make_env(tmp, bin_dir, extra)
        nested = McpClient(server, {**env, "GEMINI_ADVISOR_LANE_ACTIVE": "1"})
        try:
            for tool in ("advisor_dispatch", "advisor_review"):
                args = {"cwd": str(cwd), "objective": "Inspect", "force": True}
                if tool == "advisor_dispatch":
                    args["scene"] = "work"
                result = nested.request(1, "tools/call", {"name": tool, "arguments": args})["result"]
                assert result["isError"] and "GEMINI_ADVISOR_LANE_ACTIVE" in result["content"][0]["text"]
                assert not Path(extra["CALL_LOG"]).exists()
        finally:
            nested.close()
        client = McpClient(server, env)
        try:
            def invoke(overrides):
                args = {"cwd": str(cwd), "objective": "Review", "no_diff": True, "async": False, **overrides}
                name = "advisor_review"
                if "model" in overrides:
                    name = "advisor_dispatch"
                    args["scene"] = "review"
                result = client.request(1, "tools/call", {"name": name, "arguments": args})["result"]
                payload = json.loads(result["content"][0]["text"])
                if result["isError"]:
                    return payload["error"]
                return json.loads(Path(payload["receipt_path"]).read_text())

            check_routing(invoke, env)
        finally:
            client.close()


def case_same_result_as_command_line():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin_fixture(tmp)
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        env, _ = make_env(tmp, bin_dir, {"CALL_LOG": str(Path(tmp) / "calls"), "PROMPT_LOG": str(Path(tmp) / "prompt"),
                                         "CATALOG": catalog(("gpt-7-astra", "list", ("medium",)))})
        by_mcp, by_cli = Path(tmp) / "mcp", Path(tmp) / "cli"
        for cwd in (by_mcp, by_cli):
            cwd.mkdir()
            seed_prior_receipt(cwd, "old", model="gpt-6.2-sol", effort="xhigh")
        client = McpClient(plugin / "scripts" / "mcp-server.mjs", env)
        keys = ("ok", "error_class", "reason", "model_used", "effort", "after", "next_action")
        try:
            def both(fields):
                args = {"cwd": str(by_mcp), "objective": "Review", "no_diff": True, "async": False, **fields}
                result = client.request(1, "tools/call", {"name": "advisor_review", "arguments": args})["result"]
                command = [NODE, str(plugin / "scripts/dispatch.mjs"), "--scene", "review", "--cwd", str(by_cli),
                           "--objective", "Review", "--no-diff"]
                for key, value in fields.items():
                    command += ["--resume" if key == "resume_session_id" else "--" + key, value]
                mcp = json.loads(result["content"][0]["text"])
                cli = json.loads(subprocess.run(command, capture_output=True, text=True, env=env, timeout=10).stdout)
                assert result["isError"] == (not cli["ok"]), (mcp, cli)
                return mcp, cli

            for fields, model, effort, words in (
                ({}, "gpt-7-astra", "medium", "--resume mcp-codex-sess-1"),
                ({"resume_session_id": "mcp-codex-sess-1"}, "gpt-7-astra", "medium", 'resume_session_id: "mcp-codex-sess-1"'),
                ({"resume_session_id": "mcp-codex-sess-1"}, "gpt-7-astra", "medium", "Start no further round"),
                ({"resume_session_id": "old"}, "gpt-6.2-sol", "xhigh", "--resume old"),
                ({"model": "gpt-6.1-sol"}, "gpt-6.1-sol", "high", "--resume mcp-codex-sess-1"),
                ({"model": "luna"}, None, "xhigh", "full model id"),
            ):
                mcp, cli = both(fields)
                assert [mcp[key] for key in keys] == [cli[key] for key in keys], (mcp, cli)
                assert (mcp["model_used"], mcp["effort"]) == (model, effort) and words in mcp["next_action"], mcp
                status = client.request(2, "tools/call", {"name": "advisor_status", "arguments": {
                    "cwd": str(by_mcp), "spec_hash": mcp["spec_hash"]}})["result"]
                status_data = json.loads(status["content"][0]["text"])
                assert status_data["next_action"] == mcp["next_action"], status
                assert status_data["after"] == mcp["after"] and status_data["lane_finished_at"] == mcp["lane_finished_at"], status
                assert bool(mcp["lane_finished_at"]) == mcp["ok"], mcp
            assert mcp["error_class"] == "model_unresolved", mcp
            assert len(list((by_mcp / ".gemini-advisor/pending").glob("*.json"))) == 1
            for fields in ({"resume_session_id": "absent"}, {"resume_session_id": "old", "model": "astra"}):
                mcp, cli = both(fields)
                assert mcp["error"].replace(str(by_mcp), "") == cli["error"].replace(str(by_cli), ""), (mcp, cli)
        finally:
            client.close()


def case_sync_wait_survives_clock_jump():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin_fixture(tmp)
        # Marker age follows the wall clock, so the jump would end the wait as stale.
        common = plugin / "scripts/runner-common.mjs"
        stale = "export const MARKER_STALE_MS = 180_000;"
        assert stale in common.read_text()
        common.write_text(common.read_text().replace(stale, "export const MARKER_STALE_MS = Infinity;"))
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        cwd = Path(tmp) / "repo"
        cwd.mkdir()
        env, _ = make_env(tmp, bin_dir, {"CALL_LOG": str(Path(tmp) / "calls"), "PROMPT_LOG": str(Path(tmp) / "prompt"),
                                         "CODEX_DELAY_SEC": "0.6", "NODE_OPTIONS": clock_jump(tmp)})
        client = McpClient(plugin / "scripts" / "mcp-server.mjs", env)
        try:
            result = client.request(1, "tools/call", {"name": "advisor_dispatch", "arguments": {
                "scene": "plan", "cwd": str(cwd), "objective": "Inspect", "async": False}}, timeout=15)["result"]
            assert json.loads(result["content"][0]["text"])["status"] == "completed", result
        finally:
            client.close()


CASES = [
    ("same model, effort and next_action as the command line", case_same_result_as_command_line),
    ("synchronous wait survives a clock jump", case_sync_wait_survives_clock_jump),
    ("routing contract", case_routing),
    ("mcp protocol, tools, doctor, review, status, dispatch", case_protocol_tools_doctor_and_dispatch),
    ("mcp async:false fallback and clean stdin EOF", case_async_false_timeout_fallback_and_clean_eof),
]


def main():
    failed = 0
    for name, fn in CASES:
        try:
            fn()
            print(f"PASS  {name}")
        except Exception as err:
            failed += 1
            print(f"FAIL  {name} — {type(err).__name__}: {err}")
    print(f"{len(CASES) - failed}/{len(CASES)} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
