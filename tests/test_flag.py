#!/usr/bin/env python3
"""Tests for plugins/gemini-advisor/scripts/flag.py."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FLAG_SCRIPT = REPO_ROOT / "plugins" / "gemini-advisor" / "scripts" / "flag.py"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"
        state_dir = home / ".gemini-advisor"
        state_dir.mkdir(parents=True)

        telemetry_rows = [
            {"v": 1, "event": "runner_receipt", "ts": "2026-12-12T01:00:00.000Z", "main_session_id": "sess-A", "spec_hash": "hash-A1"},
            {"v": 1, "event": "runner_receipt", "ts": "2026-12-12T01:05:00.000Z", "main_session_id": "sess-B", "spec_hash": "hash-B1"},
            {"v": 1, "event": "runner_receipt", "ts": "2026-12-12T01:10:00.000Z", "main_session_id": "sess-A", "spec_hash": "hash-A2"},
        ]
        (state_dir / "telemetry.jsonl").write_text(
            "\n".join(json.dumps(r) for r in telemetry_rows) + "\n",
            encoding="utf-8",
        )

        env = os.environ.copy()
        env["HOME"] = str(home)
        env["USERPROFILE"] = str(home)
        env["ANTIGRAVITY_CONVERSATION_ID"] = "sess-A"

        # 1. Empty note fails loud.
        empty = subprocess.run([sys.executable, str(FLAG_SCRIPT)], input="   \n", capture_output=True, text=True, env=env)
        assert empty.returncode == 1 and "empty" in empty.stderr

        # 2. Positional note correlates latest receipt for sess-A.
        r1 = subprocess.run([sys.executable, str(FLAG_SCRIPT), "false", "positive", "note"], capture_output=True, text=True, env=env)
        assert r1.returncode == 0, r1.stderr
        out1 = json.loads(r1.stdout)
        assert out1["ok"] is True and out1["main_session_id"] == "sess-A" and out1["last_spec_hash"] == "hash-A2", out1

        # 3. Stdin + --session-id override correlates sess-B.
        r2 = subprocess.run(
            [sys.executable, str(FLAG_SCRIPT), "--session-id", "sess-B"],
            input="stdin diagnostic note\n",
            capture_output=True,
            text=True,
            env=env,
        )
        assert r2.returncode == 0, r2.stderr
        out2 = json.loads(r2.stdout)
        assert out2["main_session_id"] == "sess-B" and out2["last_spec_hash"] == "hash-B1", out2

        # 4. Over-long CJK note gets truncated within 4096 UTF-8 bytes.
        long_note = "超长备注：" + ("记录异常样本；" * 600)
        r3 = subprocess.run([sys.executable, str(FLAG_SCRIPT), long_note], capture_output=True, text=True, env=env)
        assert r3.returncode == 0, r3.stderr
        out3 = json.loads(r3.stdout)
        assert out3["truncated"] == ["note"], out3

        raw_lines = (state_dir / "flags.jsonl").read_bytes().splitlines()
        assert len(raw_lines) == 3
        for raw in raw_lines:
            assert len(raw) + 1 <= 4096
            rec = json.loads(raw.decode("utf-8"))
            assert rec["v"] == 1 and rec["event"] == "flag"
    print("PASS all flag.py tests (empty guard, positional + stdin, last_spec_hash lookup, note truncation)")


if __name__ == "__main__":
    main()
