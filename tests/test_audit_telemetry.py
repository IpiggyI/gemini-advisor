#!/usr/bin/env python3
"""Tests for scripts/audit-telemetry.py across multi-home sanitized fixtures."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
AUDIT_SCRIPT = REPO_ROOT / "scripts" / "audit-telemetry.py"
FIXTURE_ROOT = REPO_ROOT / "tests" / "fixtures" / "telemetry"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "fixtures"
        shutil.copytree(FIXTURE_ROOT, stage)
        wsl_home = stage / "wsl_home"
        win_home = stage / "win_home"

        # Backdate conv-ancient transcript mtime to 2025 so --since skips opening it.
        ancient_log = (
            wsl_home / ".gemini" / "antigravity-cli" / "brain" / "conv-ancient"
            / ".system_generated" / "logs" / "transcript_full.jsonl"
        )
        old_ts = 1746086400  # 2025-05-01
        os.utime(ancient_log, (old_ts, old_ts))

        # 1. Multi-home audit filtered with --since 2026-12-01 and --redact.
        res = subprocess.run(
            [
                sys.executable,
                str(AUDIT_SCRIPT),
                "--home", str(wsl_home),
                "--home", str(win_home),
                "--since", "2026-12-01",
                "--redact",
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, res.stderr
        raw_out = res.stdout
        assert "/srv/work/project-alpha" not in raw_out, raw_out
        assert "C:\\\\Users\\\\dev\\\\work\\\\app-b" not in raw_out and "app-b" not in raw_out, raw_out
        assert str(wsl_home) not in raw_out and str(win_home) not in raw_out, raw_out

        data = json.loads(raw_out)
        # 4 post-Dec interactive sessions (conv-gated, conv-ungated, conv-dry, conv-win-swarm); conv-ancient excluded.
        assert data["interactive_sessions"] == 4, data
        # Deliverable edits in conv-gated, conv-ungated, conv-win-swarm = 3.
        assert data["deliverable_edit_sessions"] == 3, data
        # Codex dispatches on deliverable sessions: conv-gated & conv-win-swarm = 2.
        assert data["codex_dispatch_sessions"] == 2, data
        assert data["deliverable_codex_dispatch_sessions"] == 2, data
        assert abs(data["dispatch_rate"] - (2 / 3)) < 0.01, data

        assert data["session_start"] == {"injected": 2, "skipped": 1}, data["session_start"]
        assert data["edit_gate"]["decisions"] == {"deny": 1, "allow_after_deny": 1}, data["edit_gate"]
        assert data["edit_gate"]["transcript_ungated_edits"] == 1, data["edit_gate"]
        assert data["edit_gate"]["transcript_ungated_sessions"] == 1, data["edit_gate"]
        assert data["edit_gate"]["run_command_write_candidates"] == 1, data["edit_gate"]

        assert data["plan_gate"] == {"decisions": {"allow": 1}, "complex_count": 1}, data["plan_gate"]
        assert data["command_gate"] == {"mcp_inject": 1, "poll_block": 1}, data["command_gate"]
        assert data["receipt_gate"] == {"continue": 1}, data["receipt_gate"]

        rr = data["runner_receipt"]
        assert rr["total"] == 4, rr
        assert rr["by_scene"] == {"work": 1, "review": 2, "plan": 1}, rr
        assert rr["escalated"] == 1, rr
        assert rr["verdicts"] == {"ACCEPT-WITH-REWORK": 1, "REJECT": 1}, rr
        assert rr["blocking_total"] == 3 and rr["suggestion_total"] == 2, rr

        # Skill dry loads: conv-gated (has receipt) vs conv-dry (no receipt) => 1 dry load of 2.
        assert data["skill_dry_loads"] == {"loaded_sessions": 2, "dry_load_sessions": 1}, data["skill_dry_loads"]
        assert data["anomalies"] == {"swarm_sessions": 1, "plan_phase_work_suspect_sessions": 1}, data["anomalies"]
        assert len(data["flags"]) == 1 and "<repo-" in data["flags"][0]["note"], data["flags"]
        assert "Observed regression" not in data["flags"][0]["note"], data["flags"]

        # Mixed-date transcript must NOT count pre-since turns after the file passes mtime filter.
        mixed_log = (
            wsl_home / ".gemini" / "antigravity-cli" / "brain" / "conv-gated"
            / ".system_generated" / "logs" / "transcript_full.jsonl"
        )
        old_turn = (
            '{"type":"USER_INPUT","source":"USER_EXPLICIT","step_index":0,"created_at":"2026-11-01T00:00:00Z","content":"Old pre-cutoff"}\n'
            '{"type":"PLANNER_RESPONSE","step_index":1,"created_at":"2026-11-01T00:01:00Z","content":"Old ungated","tool_calls":[{"name":"write_file","args":{"Path":"/srv/work/project-alpha/src/old.py"}}]}\n'
        )
        mixed_log.write_text(old_turn + mixed_log.read_text(encoding="utf-8"), encoding="utf-8")
        res_mixed = subprocess.run(
            [sys.executable, str(AUDIT_SCRIPT), "--home", str(wsl_home), "--home", str(win_home), "--since", "2026-12-01", "--redact", "--json"],
            capture_output=True, text=True,
        )
        assert res_mixed.returncode == 0
        mixed_data = json.loads(res_mixed.stdout)
        assert mixed_data["edit_gate"]["transcript_ungated_edits"] == 1, mixed_data["edit_gate"]

        # 2. Recent transcript NOT present in active telemetry/flags is skipped unless --all-transcripts is passed.
        unrelated_logs = (
            wsl_home / ".gemini" / "antigravity-cli" / "brain" / "conv-unrelated"
            / ".system_generated" / "logs"
        )
        unrelated_logs.mkdir(parents=True)
        (unrelated_logs / "transcript_full.jsonl").write_text(
            '{"type":"USER_INPUT","source":"USER_EXPLICIT","step_index":0,"created_at":"2026-12-10T12:00:00Z","content":"Unrelated session"}\n'
            '{"type":"PLANNER_RESPONSE","step_index":1,"created_at":"2026-12-10T12:01:00Z","content":"Untracked edit","tool_calls":[{"name":"write_file","args":{"Path":"/srv/work/project-alpha/src/unrelated.py"}}]}\n',
            encoding="utf-8",
        )
        prefilter_res = subprocess.run(
            [sys.executable, str(AUDIT_SCRIPT), "--home", str(wsl_home), "--home", str(win_home), "--since", "2026-12-01", "--redact", "--json"],
            capture_output=True, text=True,
        )
        assert prefilter_res.returncode == 0
        prefilter_data = json.loads(prefilter_res.stdout)
        assert prefilter_data["interactive_sessions"] == 4, prefilter_data
        assert prefilter_data["deliverable_edit_sessions"] == 3, prefilter_data

        all_res = subprocess.run(
            [sys.executable, str(AUDIT_SCRIPT), "--home", str(wsl_home), "--home", str(win_home), "--since", "2026-12-01", "--all-transcripts", "--redact", "--json"],
            capture_output=True, text=True,
        )
        assert all_res.returncode == 0
        all_data = json.loads(all_res.stdout)
        assert all_data["interactive_sessions"] == 5 and all_data["deliverable_edit_sessions"] == 4, all_data
        shutil.rmtree(wsl_home / ".gemini" / "antigravity-cli" / "brain" / "conv-unrelated")

        # 3. Empty telemetry/flags home must NOT scan transcripts unless --all-transcripts is passed.
        empty_home = Path(tmp) / "empty_home"
        orphan_logs = empty_home / ".gemini" / "antigravity-cli" / "brain" / "conv-orphan" / ".system_generated" / "logs"
        orphan_logs.mkdir(parents=True)
        (orphan_logs / "transcript_full.jsonl").write_text(
            '{"type":"USER_INPUT","source":"USER_EXPLICIT","step_index":0,"created_at":"2026-12-10T12:00:00Z","content":"Orphan"}\n'
            '{"type":"PLANNER_RESPONSE","step_index":1,"created_at":"2026-12-10T12:01:00Z","content":"Edit","tool_calls":[{"name":"write_file","args":{"Path":"/tmp/o.py"}}]}\n',
            encoding="utf-8",
        )
        empty_default = subprocess.run(
            [sys.executable, str(AUDIT_SCRIPT), "--home", str(empty_home), "--json"],
            capture_output=True, text=True,
        )
        assert empty_default.returncode == 0
        assert json.loads(empty_default.stdout)["interactive_sessions"] == 0, empty_default.stdout

        empty_all = subprocess.run(
            [sys.executable, str(AUDIT_SCRIPT), "--home", str(empty_home), "--all-transcripts", "--json"],
            capture_output=True, text=True,
        )
        assert empty_all.returncode == 0
        assert json.loads(empty_all.stdout)["interactive_sessions"] == 1, empty_all.stdout

        # 4. Text mode without --since includes conv-ancient (interactive_sessions = 5) and prints cleanly.
        text_res = subprocess.run(
            [sys.executable, str(AUDIT_SCRIPT), "--home", str(wsl_home), "--home", str(win_home)],
            capture_output=True,
            text=True,
        )
        assert text_res.returncode == 0, text_res.stderr
        assert "Interactive sessions: 5" in text_res.stdout, text_res.stdout
        assert "/srv/work/project-alpha" in text_res.stdout, text_res.stdout
    print("PASS all audit-telemetry assertions (multi-home merge, --since mtime skip, --redact, all 8 metrics)")


if __name__ == "__main__":
    main()
