#!/usr/bin/env python3
"""Cross-language parity tests for hooks/telemetry.py and scripts/telemetry.mjs."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"
HOOKS_DIR = PLUGIN_ROOT / "hooks"
TELEMETRY_MJS = PLUGIN_ROOT / "scripts" / "telemetry.mjs"
NODE = shutil.which("node")


def run_py_append(home_dir, event, fields, extra_env=None):
    env = os.environ.copy()
    env["HOME"] = str(home_dir)
    env["USERPROFILE"] = str(home_dir)
    if extra_env:
        env.update(extra_env)
    code = (
        f"import json, sys; sys.path.insert(0, {str(HOOKS_DIR)!r}); "
        f"from telemetry import append_event; "
        f"append_event({event!r}, json.loads({json.dumps(fields)!r}))"
    )
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)


def run_js_append(home_dir, event, fields, extra_env=None):
    env = os.environ.copy()
    env["HOME"] = str(home_dir)
    env["USERPROFILE"] = str(home_dir)
    if extra_env:
        env.update(extra_env)
    script = (
        f"import {{ appendEvent }} from {TELEMETRY_MJS.as_uri()!r}; "
        f"await appendEvent({json.dumps(event)}, {json.dumps(fields)});"
    )
    return subprocess.run(
        [NODE, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        env=env,
    )


def main():
    with tempfile.TemporaryDirectory() as tmp:
        py_home = Path(tmp) / "py_home"
        js_home = Path(tmp) / "js_home"
        py_home.mkdir()
        js_home.mkdir()

        common_fields = {
            "session_id": "conv-parity-1",
            "cwd": "/tmp/example-repo",
            "scene": "review",
            "escalated": True,
            "error_class": "complete",
            "verdict": "ACCEPT",
        }
        r_py = run_py_append(py_home, "runner_receipt", common_fields, {"ANTIGRAVITY_CONVERSATION_ID": "env-conv"})
        r_js = run_js_append(js_home, "runner_receipt", {**common_fields, "main_session_id": "conv-parity-1"}, {"ANTIGRAVITY_CONVERSATION_ID": "env-conv"})
        assert r_py.returncode == 0 and r_py.stderr == "", r_py
        assert r_js.returncode == 0 and r_js.stderr == "", r_js

        # Oversized UTF-8 + list payload must stay <= 4096 UTF-8 bytes in both implementations.
        huge_fields = {
            "session_id": "conv-huge",
            "changed_files": [f"src/module_{i}/file_name_padding_{i}.py" for i in range(120)],
            "reason": "中文超长诊断原因：" + ("边界溢出、" * 900),
            "note": "细节：" + ("😀" * 800),
        }
        r_py_big = run_py_append(py_home, "edit_gate", huge_fields)
        r_js_big = run_js_append(js_home, "edit_gate", huge_fields)
        assert r_py_big.returncode == 0 and r_py_big.stderr == "", r_py_big
        assert r_js_big.returncode == 0 and r_js_big.stderr == "", r_js_big

        py_lines = (py_home / ".gemini-advisor" / "telemetry.jsonl").read_bytes().splitlines()
        js_lines = (js_home / ".gemini-advisor" / "telemetry.jsonl").read_bytes().splitlines()
        assert len(py_lines) == 2 and len(js_lines) == 2

        for label, lines in (("python", py_lines), ("node", js_lines)):
            for raw in lines:
                assert len(raw) + 1 <= 4096, (label, len(raw) + 1)
                obj = json.loads(raw.decode("utf-8"))
                assert obj["v"] == 1 and obj["ts"].endswith("Z") and obj["plugin_version"], (label, obj)
            oversized = json.loads(lines[1].decode("utf-8"))
            assert "changed_files" in oversized.get("truncated", []), (label, oversized)

        # Unwritable telemetry path fails open without raising or changing exit code.
        bad_home = Path(tmp) / "bad_home"
        bad_home.write_text("file-blocking-mkdir", encoding="utf-8")
        r_fail = run_py_append(bad_home, "session_start", {"card": "injected"})
        assert r_fail.returncode == 0
        assert len(r_fail.stderr.strip().splitlines()) <= 1
    print("PASS cross-language telemetry parity and <=4096 UTF-8 byte cap")


if __name__ == "__main__":
    main()
