#!/usr/bin/env python3
"""Regression tests for hooks/receipt-gate.py (Antigravity Stop contract)."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from test_command_gate import launch, session
from test_gemini_adapter import create_agent
from test_edit_gate import APPROVE, TABLE, reject, setup, transcript


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN_ROOT = os.path.join(REPO_ROOT, "plugins", "gemini-advisor")
HOOK = os.path.join(PLUGIN_ROOT, "hooks", "receipt-gate.py")
HOOKS_JSON = os.path.join(PLUGIN_ROOT, "hooks.json")


def run_hook(cwd, stdin_payload, extra_env=None, *, home_dir=None):
    """Run receipt-gate.py with the given stdin (str or dict). Returns (CompletedProcess, parsed_json)."""
    env = os.environ.copy()
    isolated_home = home_dir or os.path.join(cwd, ".test-home")
    os.makedirs(isolated_home, exist_ok=True)
    env["HOME"] = isolated_home
    env["USERPROFILE"] = isolated_home
    if extra_env:
        for k, v in extra_env.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
    raw = (
        json.dumps(stdin_payload, ensure_ascii=False)
        if isinstance(stdin_payload, dict)
        else stdin_payload
    ).encode("utf-8")
    result = subprocess.run(
        [sys.executable, HOOK],
        input=raw,
        capture_output=True,
        env=env,
        cwd=cwd,
    )
    stdout = result.stdout.decode("utf-8")
    stderr = result.stderr.decode("utf-8")
    assert result.returncode == 0, "expected exit 0, got %s stderr=%r stdout=%r" % (
        result.returncode, stderr, stdout)
    assert stderr == "", "expected empty stderr, got %r" % stderr
    return result, json.loads(stdout)


def write_pending_spec(tmpdir, name, content):
    pending_dir = os.path.join(tmpdir, ".gemini-advisor", "pending")
    os.makedirs(pending_dir, exist_ok=True)
    path = os.path.join(pending_dir, name)
    data = content if isinstance(content, bytes) else content.encode("utf-8")
    with open(path, "wb") as f:
        f.write(data)
    return path, data


def write_receipt(tmpdir, spec_bytes, receipt_obj):
    digest = hashlib.sha256(spec_bytes).hexdigest()
    receipts_dir = os.path.join(tmpdir, ".gemini-advisor", "receipts")
    os.makedirs(receipts_dir, exist_ok=True)
    path = os.path.join(receipts_dir, digest + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(receipt_obj, spec_hash=digest, scene="work"), f)
    return path


def write_running_marker(tmpdir, spec_bytes, age_sec=0):
    digest = hashlib.sha256(spec_bytes).hexdigest()
    running_dir = os.path.join(tmpdir, ".gemini-advisor", "running")
    os.makedirs(running_dir, exist_ok=True)
    path = os.path.join(running_dir, digest + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"runner": "codex", "pid": 1}, f)
    stamp = time.time() - age_sec
    os.utime(path, (stamp, stamp))
    return path


def case_1_no_pending_dir():
    with tempfile.TemporaryDirectory() as tmp:
        _, out = run_hook(tmp, {"cwd": tmp})
        assert out == {"decision": "allow"}, out


def case_2_complete_receipt():
    with tempfile.TemporaryDirectory() as tmp:
        _, spec_bytes = write_pending_spec(tmp, "job.json", b'{"task":"x"}')
        write_receipt(tmp, spec_bytes, {"error_class": "complete"})
        _, out = run_hook(tmp, {"cwd": tmp})
        assert out == {"decision": "allow"}, out


def case_3_no_receipt_blocks():
    with tempfile.TemporaryDirectory() as tmp:
        write_pending_spec(tmp, "orphan.json", b'{"task":"orphan"}')
        _, out = run_hook(tmp, {"cwd": tmp, "terminationReason": "NO_TOOL_CALL"})
        assert out.get("decision") == "continue", out
        assert "pending contracts" in out.get("reason", ""), out


def case_4_continuation_false_blocks_true_allows():
    with tempfile.TemporaryDirectory() as tmp:
        write_pending_spec(tmp, "still.json", b'{"task":"still"}')
        _, out_false = run_hook(tmp, {"cwd": tmp, "continuationActive": False})
        assert out_false.get("decision") == "continue", out_false
        assert "pending contracts" in out_false.get("reason", ""), out_false
        _, out_true = run_hook(tmp, {"cwd": tmp, "continuationActive": True})
        assert out_true == {"decision": "allow"}, out_true


def case_5_non_normal_termination_allows():
    with tempfile.TemporaryDirectory() as tmp:
        write_pending_spec(tmp, "pending.json", b'{"task":"cancelled"}')
        for reason in ("USER_CANCELED", "ERROR", "MAX_INVOCATIONS"):
            _, out = run_hook(tmp, {"cwd": tmp, "terminationReason": reason})
            assert out == {"decision": "allow"}, (reason, out)


def case_6_timeout_receipt_blocks():
    with tempfile.TemporaryDirectory() as tmp:
        _, spec_bytes = write_pending_spec(tmp, "slow.json", b'{"task":"slow"}')
        write_receipt(tmp, spec_bytes, {"error_class": "timeout"})
        _, out = run_hook(tmp, {"cwd": tmp, "continuationActive": False})
        assert out.get("decision") == "continue", out
        assert "pending contracts" in out.get("reason", ""), out


def case_7_invalid_json_fail_open():
    with tempfile.TemporaryDirectory() as tmp:
        _, out = run_hook(tmp, "not json")
        assert out == {"decision": "allow"}, out


def case_8_report_pending_blocks():
    for error_class in (None, "unexpected_diff"):
        with tempfile.TemporaryDirectory() as tmp:
            _, spec_bytes = write_pending_spec(tmp, "report.json", b'{"mode":"report"}')
            if error_class is not None:
                write_receipt(tmp, spec_bytes, {"mode": "report", "error_class": error_class})
            _, out = run_hook(tmp, {"cwd": tmp})
            assert out.get("decision") == "continue", out
            assert "pending contracts" in out.get("reason", ""), out


def case_9_fresh_marker_allows_stop():
    for error_class in (None, "verification_failed"):
        with tempfile.TemporaryDirectory() as tmp:
            _, spec_bytes = write_pending_spec(tmp, "inflight.json", b'{"task":"inflight"}')
            if error_class is not None:
                write_receipt(tmp, spec_bytes, {"error_class": error_class})
            write_running_marker(tmp, spec_bytes, age_sec=30)
            _, out = run_hook(tmp, {"cwd": tmp})
            assert out == {"decision": "allow"}, out


def case_10_stale_marker_blocks():
    with tempfile.TemporaryDirectory() as tmp:
        _, spec_bytes = write_pending_spec(tmp, "killed.json", b'{"task":"killed"}')
        write_running_marker(tmp, spec_bytes, age_sec=200)
        _, out = run_hook(tmp, {"cwd": tmp})
        assert out.get("decision") == "continue", out
        assert "pending contracts" in out.get("reason", ""), out


def case_11_marker_covers_only_its_spec():
    with tempfile.TemporaryDirectory() as tmp:
        _, inflight = write_pending_spec(tmp, "inflight.json", b'{"task":"inflight"}')
        write_running_marker(tmp, inflight)
        _, out = run_hook(tmp, {"cwd": tmp})
        assert out == {"decision": "allow"}, out
        write_pending_spec(tmp, "orphaned.json", b'{"task":"orphan"}')
        _, out = run_hook(tmp, {"cwd": tmp})
        assert out.get("decision") == "continue", out
        assert "pending contracts" in out.get("reason", ""), out


def case_12_workspace_paths_fallback():
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
        write_pending_spec(tmp, "ws.json", b'{"task":"ws"}')
        _, out = run_hook(other, {"workspacePaths": [tmp]})
        assert out.get("decision") == "continue", out
        assert "pending contracts" in out.get("reason", ""), out


def case_13_utf8_stdin_and_hooks_json_launcher():
    hooks = json.load(open(HOOKS_JSON, encoding="utf-8"))
    stop_cmd = hooks["receipt-gate"]["Stop"][0]["command"]
    with tempfile.TemporaryDirectory() as tmp:
        write_pending_spec(tmp, "zh.json", b'{"task":"zh"}')
        payload = {"cwd": tmp, "lastUserInput": "请修复 Windows 钩子问题"}
        ascii_env = {"PYTHONIOENCODING": "ascii", "PYTHONUTF8": "0", "LC_ALL": "C"}
        _, out = run_hook(tmp, payload, extra_env=ascii_env)
        assert out.get("decision") == "continue", out
        assert "pending contracts" in out.get("reason", ""), out

        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        env = os.environ.copy()
        env.pop("PLUGIN_ROOT", None)
        env["HOME"] = env["USERPROFILE"] = os.path.join(tmp, ".test-home")
        res = subprocess.run(
            ["/bin/sh", "-c", stop_cmd],
            input=raw,
            capture_output=True,
            env=env,
            cwd=PLUGIN_ROOT,
        )
        assert res.returncode == 0 and res.stderr == b"", res
        data = json.loads(res.stdout.decode("utf-8"))
        assert data.get("decision") == "continue" and "pending contracts" in data.get("reason", ""), data
        assert "<plugin-root>" not in data["reason"], data["reason"]
        telemetry_file = os.path.join(tmp, ".test-home", ".gemini-advisor", "telemetry.jsonl")
        assert not os.path.exists(telemetry_file), telemetry_file

        env["PATH"] = ""
        fail_open = subprocess.run(
            ["/bin/sh", "-c", stop_cmd],
            input=raw,
            capture_output=True,
            env=env,
            cwd=PLUGIN_ROOT,
        )
        assert fail_open.returncode == 0, fail_open
        assert json.loads(fail_open.stdout.decode("utf-8")) == {"decision": "allow"}, fail_open.stdout
        assert "receipt gate skipped: python runtime missing" in fail_open.stderr.decode("utf-8"), fail_open.stderr
        assert not os.path.exists(os.path.join(PLUGIN_ROOT, "NUL")), "stray NUL file created"


def reviews():
    with tempfile.TemporaryDirectory() as tmp:
        repo = setup(tmp)
        data = session(repo)
        transcript(repo, TABLE, APPROVE)
        def stop():
            return launch(data, "receipt-gate")

        result = stop()
        assert result["decision"] == "continue" and "ACCEPT" in result["reason"]
        create_agent(repo)
        assert stop() == {"decision": "allow"}
        reject(repo, "d")
        reject(repo, "e")
        result = stop()
        assert result["decision"] == "continue" and "Stop patching" in result["reason"]
        transcript(repo)
        (repo / ".gemini-advisor/receipts/broken.json").write_text("{")
        result = stop()
        assert result["decision"] == "continue" and "unreadable" in result["reason"]


if __name__ == "__main__":
    case_1_no_pending_dir()
    case_2_complete_receipt()
    case_3_no_receipt_blocks()
    case_4_continuation_false_blocks_true_allows()
    case_5_non_normal_termination_allows()
    case_6_timeout_receipt_blocks()
    case_7_invalid_json_fail_open()
    case_8_report_pending_blocks()
    case_9_fresh_marker_allows_stop()
    case_10_stale_marker_blocks()
    case_11_marker_covers_only_its_spec()
    case_12_workspace_paths_fallback()
    case_13_utf8_stdin_and_hooks_json_launcher()
    reviews()
    print("PASS pending receipts, marker freshness, continuation, UTF-8 launcher and review obligations")
