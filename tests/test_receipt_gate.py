#!/usr/bin/env python3
"""Regression tests for hooks/receipt-gate.py (Antigravity Stop contract)."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO_ROOT, "plugins", "gemini-advisor", "hooks", "receipt-gate.py")


def run_hook(cwd, stdin_payload):
    """Run receipt-gate.py with the given stdin (str or dict). Returns (CompletedProcess, parsed_json)."""
    stdin_text = json.dumps(stdin_payload) if isinstance(stdin_payload, dict) else stdin_payload
    result = subprocess.run(
        [sys.executable, HOOK],
        input=stdin_text,
        capture_output=True,
        text=True,
        cwd=cwd,
    )
    assert result.returncode == 0, "expected exit 0, got %s stderr=%r stdout=%r" % (
        result.returncode, result.stderr, result.stdout)
    assert result.stderr == "", "expected empty stderr, got %r" % result.stderr
    return result, json.loads(result.stdout)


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
        json.dump(receipt_obj, f)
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
        assert "orphan.json" in out.get("reason", ""), out


def case_4_continuation_false_blocks_true_allows():
    with tempfile.TemporaryDirectory() as tmp:
        write_pending_spec(tmp, "still.json", b'{"task":"still"}')
        _, out_false = run_hook(tmp, {"cwd": tmp, "continuationActive": False})
        assert out_false.get("decision") == "continue", out_false
        assert "still.json" in out_false.get("reason", ""), out_false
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
        assert "timeout" in out.get("reason", ""), out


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
            assert "report.json" in out.get("reason", ""), out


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
        assert "killed.json" in out.get("reason", ""), out


def case_11_marker_covers_only_its_spec():
    with tempfile.TemporaryDirectory() as tmp:
        _, inflight = write_pending_spec(tmp, "inflight.json", b'{"task":"inflight"}')
        write_pending_spec(tmp, "orphan.json", b'{"task":"orphan"}')
        write_running_marker(tmp, inflight)
        _, out = run_hook(tmp, {"cwd": tmp})
        assert out.get("decision") == "continue", out
        assert "orphan.json" in out.get("reason", ""), out
        assert "inflight.json" not in out.get("reason", ""), out


def case_12_workspace_paths_fallback():
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
        write_pending_spec(tmp, "ws.json", b'{"task":"ws"}')
        _, out = run_hook(other, {"workspacePaths": [tmp]})
        assert out.get("decision") == "continue", out
        assert "ws.json" in out.get("reason", ""), out


CASES = [
    ("1: no pending dir → allow", case_1_no_pending_dir),
    ("2: complete receipt → allow", case_2_complete_receipt),
    ("3: no receipt → continue + reason names spec", case_3_no_receipt_blocks),
    ("4: continuationActive false blocks, true allows", case_4_continuation_false_blocks_true_allows),
    ("5: USER_CANCELED / ERROR / MAX_INVOCATIONS → allow", case_5_non_normal_termination_allows),
    ("6: timeout receipt → continue mentioning timeout", case_6_timeout_receipt_blocks),
    ("7: invalid JSON → allow (fail-open)", case_7_invalid_json_fail_open),
    ("8: report pending without complete receipt → continue", case_8_report_pending_blocks),
    ("9: fresh running marker → allow", case_9_fresh_marker_allows_stop),
    ("10: stale running marker → continue", case_10_stale_marker_blocks),
    ("11: marker covers only its own spec → continue naming orphan", case_11_marker_covers_only_its_spec),
    ("12: workspacePaths fallback when cwd absent", case_12_workspace_paths_fallback),
]


def main():
    passed = 0
    failed = 0
    for desc, fn in CASES:
        try:
            fn()
            print("PASS  %s" % desc)
            passed += 1
        except AssertionError as e:
            print("FAIL  %s — %s" % (desc, e))
            failed += 1
        except Exception as e:
            print("FAIL  %s — unexpected %s: %s" % (desc, type(e).__name__, e))
            failed += 1
    total = passed + failed
    print("%d/%d passed, %d failed" % (passed, total, failed))
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
