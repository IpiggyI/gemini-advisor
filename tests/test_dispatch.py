#!/usr/bin/env python3
"""Offline process-boundary tests for dispatch.mjs and wait-receipt.mjs."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from test_runner_contract import check_routing, routing_fixture


REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"
NODE = shutil.which("node")
GIT = shutil.which("git")


def write_executable(directory, name, contents):
    path = Path(directory) / name
    path.write_text(contents, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def setup_plugin_fixture(tmp, *, include_scenes=True):
    plugin = Path(tmp) / "plugin"
    scripts = plugin / "scripts"
    orch = plugin / "skills" / "orchestration"
    scenes = orch / "scenes"
    scripts.mkdir(parents=True, exist_ok=True)
    scenes.mkdir(parents=True, exist_ok=True)

    shutil.copy2(PLUGIN_ROOT / "plugin.json", plugin / "plugin.json")
    for name in (
        "dispatch.mjs",
        "wait-receipt.mjs",
        "run-codex.mjs",
        "runner-common.mjs",
        "routing-profile.mjs",
    ):
        shutil.copy2(PLUGIN_ROOT / "scripts" / name, scripts / name)

    shutil.copy2(orch_src := (PLUGIN_ROOT / "skills" / "orchestration" / "routing-profile.md"), orch / "routing-profile.md")
    shutil.copy2(PLUGIN_ROOT / "skills" / "orchestration" / "lane-preamble.md", orch / "lane-preamble.md")
    shutil.copy2(PLUGIN_ROOT / "skills" / "orchestration" / "lane-preamble-report.md", orch / "lane-preamble-report.md")
    assert orch_src.is_file()

    if include_scenes:
        for scene in ("plan", "check", "work", "review"):
            (scenes / f"{scene}.md").write_text(
                f"## Fixture Scene `{scene}`\nFollow `{scene}` instructions.\n",
                encoding="utf-8",
            )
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
print(json.dumps({"type": "thread.started", "thread_id": os.environ.get("CODEX_THREAD_ID", "dispatch-sess-1")}), flush=True)
if delay > 0:
    time.sleep(delay)
report = os.environ.get("CODEX_REPORT", "ACCEPT\\nAll checks verified.")
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": report}}), flush=True)
print(json.dumps({"type": "turn.completed"}), flush=True)
""",
    )


def make_env(tmp, bin_dir, extra=None):
    home = Path(tmp) / "home"
    home.mkdir(parents=True, exist_ok=True)
    path_parts = [str(bin_dir), str(Path(sys.executable).parent)]
    if GIT:
        path_parts.append(str(Path(GIT).parent))
    path_parts.append("/bin")
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join(path_parts)
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    if extra:
        env.update(extra)
    return env


def init_git_repo(cwd):
    subprocess.run([GIT, "-C", str(cwd), "init"], check=True, capture_output=True)
    subprocess.run([GIT, "-C", str(cwd), "config", "user.name", "Test"], check=True, capture_output=True)
    subprocess.run([GIT, "-C", str(cwd), "config", "user.email", "test@example.com"], check=True, capture_output=True)
    (cwd / "tracked.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    subprocess.run([GIT, "-C", str(cwd), "add", "tracked.py"], check=True, capture_output=True)
    subprocess.run([GIT, "-C", str(cwd), "commit", "-m", "init"], check=True, capture_output=True)


def case_validation_and_missing_scene():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin_fixture(tmp, include_scenes=True)
        dispatch = plugin / "scripts" / "dispatch.mjs"
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        cwd = Path(tmp) / "repo"
        cwd.mkdir()
        init_git_repo(cwd)
        call_log = Path(tmp) / "calls.jsonl"
        prompt_log = Path(tmp) / "prompt.txt"
        env = make_env(tmp, bin_dir, {"CALL_LOG": str(call_log), "PROMPT_LOG": str(prompt_log)})

        # Missing scene template fails loud.
        (plugin / "skills" / "orchestration" / "scenes" / "plan.md").unlink()
        res = subprocess.run(
            [NODE, str(dispatch), "--scene", "plan", "--cwd", str(cwd), "--objective", "Plan task"],
            capture_output=True, text=True, env=env,
        )
        assert res.returncode == 1, res
        payload = json.loads(res.stdout)
        assert payload["ok"] is False and "plan.md" in payload["error"], payload
        assert not call_log.exists()

        res = subprocess.run(
            [NODE, str(dispatch), "--scene", "check", "--cwd", str(cwd), "--objective", "Check", "--main-session-id", "old"],
            capture_output=True, text=True, env=env,
        )
        assert res.returncode == 1 and "unknown argument: --main-session-id" in json.loads(res.stdout)["error"], res
        assert not call_log.exists()

        # Missing objective fails loud.
        res = subprocess.run(
            [NODE, str(dispatch), "--scene", "check", "--cwd", str(cwd)],
            capture_output=True, text=True, env=env,
        )
        assert res.returncode == 1
        assert json.loads(res.stdout)["ok"] is False

        # Work scene without --verification fails loud.
        res = subprocess.run(
            [NODE, str(dispatch), "--scene", "work", "--cwd", str(cwd), "--objective", "Implement feature"],
            capture_output=True, text=True, env=env,
        )
        assert res.returncode == 1
        assert "verification" in json.loads(res.stdout)["error"]

        # Escalation without --escalate-reason fails loud.
        res = subprocess.run(
            [NODE, str(dispatch), "--scene", "check", "--cwd", str(cwd), "--objective", "Check", "--effort", "high"],
            capture_output=True, text=True, env=env,
        )
        assert res.returncode == 1
        assert "escalate_reason" in json.loads(res.stdout)["error"]

        # --objective-file loads objective cleanly and handles leading --- in text.
        obj_file = Path(tmp) / "objective.md"
        obj_file.write_text("---\nInspect module boundaries.\n", encoding="utf-8")
        res = subprocess.run(
            [NODE, str(dispatch), "--scene", "check", "--cwd", str(cwd), "--objective-file", str(obj_file)],
            capture_output=True, text=True, env=env,
        )
        assert res.returncode == 0, (res.stdout, res.stderr)
        summary = json.loads(res.stdout)
        assert summary["ok"] is True and summary["mode"] == "sync" and summary["scene"] == "check"
        assert "Inspect module boundaries." in prompt_log.read_text(encoding="utf-8")
    print("ASSERT dispatch validation: missing scene/objective/verification/escalate_reason fail loud; --objective-file works")


def case_sync_report_truncation_images_and_diff():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin_fixture(tmp, include_scenes=True)
        dispatch = plugin / "scripts" / "dispatch.mjs"
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        cwd = Path(tmp) / "repo"
        cwd.mkdir()
        init_git_repo(cwd)

        # Dirty tracked + untracked files, plus .gemini-advisor file that must be excluded from diff.
        (cwd / "tracked.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
        (cwd / "new_helper.py").write_text("VALUE = 42\n", encoding="utf-8")
        (cwd / ".gemini-advisor" / "state").mkdir(parents=True)
        (cwd / ".gemini-advisor" / "state" / "ignore.json").write_text('{"secret": true}\n', encoding="utf-8")
        (cwd / "a.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (cwd / "b.png").write_bytes(b"\x89PNG\r\n\x1a\n")

        call_log = Path(tmp) / "calls.jsonl"
        prompt_log = Path(tmp) / "prompt.txt"
        long_report = "ACCEPT\n\n```python\n" + ("print('line')\n" * 800) + "```\n"
        env = make_env(tmp, bin_dir, {
            "CALL_LOG": str(call_log),
            "PROMPT_LOG": str(prompt_log),
            "CODEX_REPORT": long_report,
        })

        res = subprocess.run(
            [
                NODE, str(dispatch),
                "--scene", "review",
                "--cwd", str(cwd),
                "--objective", "Review dirty tree",
                "--diff", "HEAD",
                "--images", "a.png,b.png",
            ],
            capture_output=True, text=True, env=env,
        )
        assert res.returncode == 0, (res.stdout, res.stderr)
        summary = json.loads(res.stdout)
        assert summary["ok"] is True and summary["mode"] == "sync", summary
        assert summary["truncated"] is True, summary
        assert len(summary["report_excerpt"]) <= 8_000
        assert summary["report_excerpt"].count("```") % 2 == 0, summary["report_excerpt"]
        full_receipt = json.loads(Path(summary["receipt_path"]).read_text(encoding="utf-8"))
        assert full_receipt["report"] == long_report

        prompt_text = prompt_log.read_text(encoding="utf-8")
        assert "Fixture Scene `review`" in prompt_text
        assert "diff --git a/tracked.py" in prompt_text
        assert "new_helper.py" in prompt_text
        assert "ignore.json" not in prompt_text

        calls = [json.loads(line) for line in call_log.read_text(encoding="utf-8").splitlines()]
        exec_args = calls[-1]
        assert f"--image={cwd / 'a.png'}" in exec_args and f"--image={cwd / 'b.png'}" in exec_args, exec_args

        # Large diff (> 60 KB) writes temp .diff file and cleans it up after sync run.
        big_file = cwd / "big_blob.txt"
        big_file.write_text("0123456789abcdef\n" * 4500, encoding="utf-8")
        env_short = {**env, "CODEX_REPORT": "ACCEPT\nLarge diff inspected."}
        res = subprocess.run(
            [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Review large diff", "--diff"],
            capture_output=True, text=True, env=env_short,
        )
        assert res.returncode == 0, (res.stdout, res.stderr)
        large_prompt = prompt_log.read_text(encoding="utf-8")
        assert "Diff exceeds 60 KB" in large_prompt, large_prompt
        diff_marker = "Read full diff at: "
        diff_path_line = [ln for ln in large_prompt.splitlines() if diff_marker in ln][0]
        temp_diff_path = Path(diff_path_line.split(diff_marker, 1)[1].strip())
        assert not temp_diff_path.exists(), f"temp diff {temp_diff_path} leaked after sync dispatch"

        # Missing git diff ref fails loud instead of silently omitting tracked changes.
        bad_diff = subprocess.run(
            [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Bad ref", "--diff", "nonexistent-ref-xyz"],
            capture_output=True, text=True, env=env_short,
        )
        assert bad_diff.returncode == 1 and "failed" in json.loads(bad_diff.stdout)["error"], bad_diff.stdout

        # Async review with >60KB diff cleans temp diff file when background runner finishes.
        async_large = subprocess.run(
            [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Async large diff", "--diff", "--async"],
            capture_output=True, text=True, env=env_short, timeout=6,
        )
        assert async_large.returncode == 0, async_large
        async_info = json.loads(async_large.stdout)
        wait_receipt_script = plugin / "scripts" / "wait-receipt.mjs"
        async_wait = subprocess.run(
            [NODE, str(wait_receipt_script), "--spec-hash", async_info["spec_hash"], "--cwd", str(cwd), "--poll-ms", "50", "--timeout-sec", "8"],
            capture_output=True, text=True, env=env_short, timeout=10,
        )
        assert async_wait.returncode == 0, async_wait
        async_prompt = prompt_log.read_text(encoding="utf-8")
        async_diff_line = [ln for ln in async_prompt.splitlines() if diff_marker in ln][0]
        async_temp_diff = Path(async_diff_line.split(diff_marker, 1)[1].strip())
        assert not async_temp_diff.exists(), f"async temp diff {async_temp_diff} leaked"

        # Async failure before runner marker cleans up >60KB temp diff file.
        if (cwd / "big_blob.txt").exists():
            broken_tmp = Path(tmp) / "broken_launch"
            broken_tmp.mkdir()
            broken_plugin = setup_plugin_fixture(broken_tmp, include_scenes=True)
            (broken_plugin / "scripts" / "run-codex.mjs").write_text("process.exit(2);\n", encoding="utf-8")
            isolated_tmpdir = broken_tmp / "tmpdiff"
            isolated_tmpdir.mkdir()
            broken_env = {**env_short, "TMPDIR": str(isolated_tmpdir), "TEMP": str(isolated_tmpdir), "TMP": str(isolated_tmpdir)}
            broken_launch = subprocess.run(
                [NODE, str(broken_plugin / "scripts" / "dispatch.mjs"), "--scene", "review", "--cwd", str(cwd), "--objective", "Broken async spawn", "--diff", "--async"],
                capture_output=True, text=True, env=broken_env, timeout=6,
            )
            assert broken_launch.returncode == 1, broken_launch
            assert list(isolated_tmpdir.glob("gemini-advisor-diff-*.diff")) == [], list(isolated_tmpdir.iterdir())

            # Multiline titles fail before creating a >60KB temp diff file.
            bad_title_res = subprocess.run(
                [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Invalid title diff leak check", "--title", "Review\n3", "--diff", "--async"],
                capture_output=True, text=True, env=broken_env, timeout=6,
            )
            assert bad_title_res.returncode == 1 and "one line" in bad_title_res.stdout, bad_title_res
            assert list(isolated_tmpdir.glob("gemini-advisor-diff-*.diff")) == [], list(isolated_tmpdir.iterdir())

        # Verification failure prints [Next] hint to stderr and exits 1.
        big_file.unlink()
        fail_res = subprocess.run(
            [
                NODE, str(dispatch),
                "--scene", "work",
                "--cwd", str(cwd),
                "--objective", "Check failed verify",
                "--verification", "false",
            ],
            capture_output=True, text=True, env=env_short,
        )
        assert fail_res.returncode == 1
        fail_json = json.loads(fail_res.stdout)
        assert fail_json["ok"] is False and fail_json["error_class"] == "verification_failed"
        assert fail_json["verification_summary"]["failed"] == 1
        assert "[Next] " in fail_res.stderr, fail_res.stderr
    print("ASSERT dispatch sync: review diff + >60KB cleanup + --images + 8000-char safe truncate + [Next] verified")


def case_review_rounds():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin_fixture(tmp)
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        cwd = Path(tmp) / "repo"
        cwd.mkdir()
        calls, prompt = Path(tmp) / "calls", Path(tmp) / "prompt"
        env = make_env(tmp, bin_dir, {"CALL_LOG": str(calls), "PROMPT_LOG": str(prompt)})
        cmd = [NODE, str(plugin / "scripts/dispatch.mjs"), "--scene", "review", "--cwd", str(cwd)]
        first = subprocess.run(cmd + ["--objective", "Inspect", "--title", "Review 3", "--no-diff"],
                               capture_output=True, text=True, env=env)
        assert first.returncode == 0 and prompt.read_text().startswith("[车道] Review 3\n"), first
        receipts = cwd / ".gemini-advisor/receipts"
        (receipts / "corrupt.json").write_text("{")
        for status in ("spec_invalid", "codex_failed"):
            (receipts / f"{status}.json").write_text(json.dumps({
                "scene": "review", "error_class": status, "codex_session_id": "dispatch-sess-1",
            }))
        resume = cmd + ["--resume", "dispatch-sess-1", "--objective", "- [x] 复查  API #3"]
        second = subprocess.run(resume + ["--no-diff"], capture_output=True, text=True, env=env)
        assert second.returncode == 0, second
        assert prompt.read_text().startswith("[车道] 复查 API #3\n")
        assert "## Task Objective\n=== Round 2 ===\n- [x] 复查" in prompt.read_text()
        latest = receipts / (json.loads(second.stdout)["spec_hash"] + ".json")
        latest.write_text(json.dumps({**json.loads(latest.read_text()), "codex_session_id": "new-session"}))
        before = {p: p.read_bytes() for p in receipts.iterdir()}
        log = calls.read_bytes()
        for flags in (["--no-diff"], ["--diff", "invalid-ref"]):
            third = subprocess.run(resume + flags, capture_output=True, text=True, env=env)
            assert third.returncode == 1 and "2-round" in third.stdout and "user" in third.stdout, third
            assert before == {p: p.read_bytes() for p in receipts.iterdir()}
            assert not list((receipts.parent / "pending").glob("*.json")) and calls.read_bytes() == log
    print("ASSERT review rounds: only completed reviews count, cap precedes diff and dispatch")


def case_async_and_wait_receipt_lifecycle():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin_fixture(tmp, include_scenes=True)
        dispatch = plugin / "scripts" / "dispatch.mjs"
        wait_receipt = plugin / "scripts" / "wait-receipt.mjs"
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        cwd = Path(tmp) / "repo"
        cwd.mkdir()
        init_git_repo(cwd)

        call_log = Path(tmp) / "calls.jsonl"
        prompt_log = Path(tmp) / "prompt.txt"
        env = make_env(tmp, bin_dir, {
            "CALL_LOG": str(call_log),
            "PROMPT_LOG": str(prompt_log),
            "CODEX_DELAY_SEC": "0.6",
            "CODEX_REPORT": "ACCEPT\nAsync report delivered.",
        })

        t0 = time.monotonic()
        res = subprocess.run(
            [
                NODE, str(dispatch),
                "--scene", "check",
                "--cwd", str(cwd),
                "--objective", "Run async inspection",
                "--async",
            ],
            capture_output=True, text=True, env=env, timeout=6,
        )
        launch_elapsed = time.monotonic() - t0
        assert res.returncode == 0, (res.stdout, res.stderr)
        assert launch_elapsed < 2.5, launch_elapsed
        launched = json.loads(res.stdout)
        assert launched["ok"] is True and launched["mode"] == "async", launched
        spec_hash = launched["spec_hash"]
        assert str(wait_receipt) in launched["await_command"]
        assert spec_hash in launched["await_command"]

        wait_res = subprocess.run(
            [NODE, str(wait_receipt), "--spec-hash", spec_hash, "--cwd", str(cwd), "--poll-ms", "50", "--timeout-sec", "8"],
            capture_output=True, text=True, env=env, timeout=10,
        )
        assert wait_res.returncode == 0, (wait_res.stdout, wait_res.stderr)
        waited = json.loads(wait_res.stdout)
        assert waited["spec_hash"] == spec_hash
        assert waited["error_class"] == "complete"
        assert waited["codex_session_id"] == "dispatch-sess-1"
        assert waited["model_used"] == "gpt-6.3-astra"
        assert waited["effort"] == "medium"
        assert waited["scene"] == "check"
        assert waited["report_excerpt"] == "ACCEPT\nAsync report delivered."
        assert waited["truncated"] is False
        assert waited["receipt_path"] == launched["receipt_path"]
        assert not Path(launched["running_marker"]).exists()
        assert not Path(launched["pending_path"]).exists()

        # Re-dispatching identical spec unlinks prior receipt so wait-receipt waits for the fresh run.
        replay = subprocess.run(
            [
                NODE, str(dispatch),
                "--scene", "check",
                "--cwd", str(cwd),
                "--objective", "Run async inspection",
                "--async",
            ],
            capture_output=True, text=True, env={**env, "CODEX_REPORT": "ACCEPT\nFresh second report."}, timeout=6,
        )
        assert replay.returncode == 0, replay
        replay_info = json.loads(replay.stdout)
        assert replay_info["spec_hash"] == spec_hash
        replay_wait = subprocess.run(
            [NODE, str(wait_receipt), "--spec-hash", spec_hash, "--cwd", str(cwd), "--poll-ms", "50", "--timeout-sec", "8"],
            capture_output=True, text=True, env=env, timeout=10,
        )
        assert replay_wait.returncode == 0
        assert "Fresh second report." in json.loads(replay_wait.stdout)["report_excerpt"]

        # If stale receipt cannot be unlinked, dispatch must abort instead of reusing the old receipt.
        receipts_dir = Path(launched["receipt_path"]).parent
        if os.name == "posix" and hasattr(os, "geteuid") and os.geteuid() != 0:
            os.chmod(receipts_dir, 0o555)
            try:
                blocked = subprocess.run(
                    [
                        NODE, str(dispatch),
                        "--scene", "check",
                        "--cwd", str(cwd),
                        "--objective", "Run async inspection",
                        "--async",
                    ],
                    capture_output=True, text=True, env=env, timeout=6,
                )
                assert blocked.returncode == 1 and "failed to clear stale receipt" in blocked.stdout, blocked
            finally:
                os.chmod(receipts_dir, 0o755)

        # wait-receipt cleans up any leftover running marker when receipt exists.
        Path(launched["running_marker"]).parent.mkdir(parents=True, exist_ok=True)
        Path(launched["running_marker"]).write_text('{"runner":"codex"}\n', encoding="utf-8")
        res2 = subprocess.run(
            [NODE, str(wait_receipt), "--spec-hash", spec_hash, "--cwd", str(cwd)],
            capture_output=True, text=True, env=env, timeout=5,
        )
        assert res2.returncode == 0
        assert not Path(launched["running_marker"]).exists()
        assert not (Path(env["HOME"]) / ".gemini-advisor" / "telemetry.jsonl").exists()
    print("ASSERT async + wait-receipt: detached start <2.5s; compact summary + lock cleanup")


def case_wait_receipt_error_exit_codes():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin_fixture(tmp, include_scenes=True)
        wait_receipt = plugin / "scripts" / "wait-receipt.mjs"
        cwd = Path(tmp) / "repo"
        cwd.mkdir()
        running_dir = cwd / ".gemini-advisor" / "running"
        running_dir.mkdir(parents=True)
        env = make_env(tmp, Path(tmp))

        # 1. Missing/invalid flags (including traversal spec-hash) or missing hash/marker -> exit 1.
        bad = subprocess.run([NODE, str(wait_receipt), "--cwd", str(cwd)], capture_output=True, text=True, env=env)
        assert bad.returncode == 1
        traversal_root_target = Path(tmp) / "outside.json"
        traversal_root_target.write_text('{"error_class":"complete"}', encoding="utf-8")
        traversal_cwd_target = cwd / "outside.json"
        traversal_cwd_target.write_text('{"error_class":"complete"}', encoding="utf-8")
        for bad_hash in ("../../../outside", "../../outside"):
            trav = subprocess.run(
                [NODE, str(wait_receipt), "--spec-hash", bad_hash, "--cwd", str(cwd)],
                capture_output=True, text=True, env=env,
            )
            assert trav.returncode == 1 and "must match" in trav.stderr, (bad_hash, trav)
        assert traversal_root_target.exists() and traversal_cwd_target.exists()
        missing = subprocess.run(
            [NODE, str(wait_receipt), "--spec-hash", "deadbeef", "--cwd", str(cwd), "--poll-ms", "20", "--start-grace-ms", "60"],
            capture_output=True, text=True, env=env, timeout=5,
        )
        assert missing.returncode == 1, missing

        # 2. Stale marker (>= 180s mtime) -> exit 2.
        stale_hash = "stale1234"
        stale_marker = running_dir / f"{stale_hash}.json"
        stale_marker.write_text('{"phase":"cli","events":1}\n', encoding="utf-8")
        old_ts = time.time() - 200
        os.utime(stale_marker, (old_ts, old_ts))
        stale = subprocess.run(
            [NODE, str(wait_receipt), "--spec-hash", stale_hash, "--cwd", str(cwd), "--poll-ms", "50"],
            capture_output=True, text=True, env=env, timeout=5,
        )
        assert stale.returncode == 2, (stale.returncode, stale.stderr)

        # 3. Vanished marker without receipt -> exit 2.
        vanish_hash = "vanish5678"
        vanish_marker = running_dir / f"{vanish_hash}.json"
        vanish_marker.write_text('{"phase":"cli","events":2}\n', encoding="utf-8")

        def delete_soon():
            time.sleep(0.12)
            vanish_marker.unlink(missing_ok=True)

        t = threading.Thread(target=delete_soon)
        t.start()
        vanished = subprocess.run(
            [NODE, str(wait_receipt), "--spec-hash", vanish_hash, "--cwd", str(cwd), "--poll-ms", "40"],
            capture_output=True, text=True, env=env, timeout=5,
        )
        t.join()
        assert vanished.returncode == 2, (vanished.returncode, vanished.stderr)

        # 4. Fresh marker + --timeout-sec expiry -> exit 124.
        live_hash = "live9999"
        live_marker = running_dir / f"{live_hash}.json"
        live_marker.write_text('{"phase":"cli","events":3}\n', encoding="utf-8")
        timed_out = subprocess.run(
            [NODE, str(wait_receipt), "--spec-hash", live_hash, "--cwd", str(cwd), "--poll-ms", "40", "--timeout-sec", "0.2"],
            capture_output=True, text=True, env=env, timeout=5,
        )
        assert timed_out.returncode == 124, (timed_out.returncode, timed_out.stderr)
    print("ASSERT wait-receipt exit codes: missing=1; stale=2; vanished=2; timeout=124")


def case_routing():
    with tempfile.TemporaryDirectory() as tmp:
        cwd, bin_dir, extra = routing_fixture(tmp)
        dispatch = setup_plugin_fixture(tmp) / "scripts" / "dispatch.mjs"
        env = make_env(tmp, bin_dir, extra)

        def invoke(overrides):
            if all(isinstance(value, str) for value in overrides.values()):
                cmd = [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Review"]
                for key, value in overrides.items():
                    cmd.extend(["--" + key.replace("_", "-"), value])
            else:
                # argv carries strings only. Exercise typed inputs at the dispatch API.
                cmd = [NODE, "--input-type=module", "-e",
                       f"import {{prepareDispatch}} from {json.dumps(dispatch.as_uri())};"
                       "try { await prepareDispatch(JSON.parse(process.argv[1])); }"
                       "catch (e) { console.log(JSON.stringify({error:e.message})); process.exitCode=1; }",
                       json.dumps(dict(scene="review", cwd=str(cwd), objective="Review", **overrides))]
            result = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=8)
            payload = json.loads(result.stdout)
            if result.returncode:
                return payload["error"]
            return json.loads(Path(payload["receipt_path"]).read_text())

        check_routing(invoke, env)


def case_session_snapshots():
    with tempfile.TemporaryDirectory() as tmp:
        scripts = setup_plugin_fixture(tmp) / "scripts"
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        env = make_env(tmp, bin_dir, {"CALL_LOG": str(bin_dir / "calls"), "PROMPT_LOG": str(bin_dir / "prompt")})
        cwd = Path(tmp) / "repo"
        nested = cwd / "packages" / "child"
        nested.mkdir(parents=True)
        init_git_repo(cwd)
        subprocess.run([GIT, "init", "-q", str(nested)], check=True)

        def git(*args, repo=cwd):
            return subprocess.check_output([GIT, "-C", str(repo), *args], text=True).strip()

        def prepare(**overrides):
            data = {"cwd": str(cwd), "scene": "review", "objective": "Inspect changes", **overrides}
            script = ("import {prepareDispatch} from './dispatch.mjs';"
                      "console.log(JSON.stringify(await prepareDispatch(JSON.parse(process.argv[1]))));")
            output = subprocess.check_output([NODE, "--input-type=module", "-e", script, json.dumps(data)],
                                             cwd=scripts, env=env, text=True)
            pending = Path(json.loads(output)["pendingPath"])
            return pending, json.loads(pending.read_text())

        def execute(pending):
            result = subprocess.run([NODE, str(scripts / "run-codex.mjs"), "--cwd", str(cwd), "--spec", str(pending)],
                                    env=env, capture_output=True, text=True)
            assert result.returncode == 0, (result.stdout, result.stderr)
            return json.loads(result.stdout)

        root, child = (os.path.normcase(str(p.resolve())).replace("\\", "/") for p in (cwd, nested))
        head = git("rev-parse", "HEAD")
        (cwd / "tracked.py").write_text("pre-existing\n")
        (cwd / "old.txt").write_text("already here\n")
        dirty = {name: git("hash-object", name) for name in ("old.txt", "tracked.py")}
        state = cwd / ".gemini-advisor" / "state"
        session = state / "sessions" / "test.json"
        session.parent.mkdir(parents=True)

        def baseline(oid, initial):
            session.write_text(json.dumps({"schema_version": 1, "repos": {
                root: {"head_oid": oid, "dirty": initial}, child: {"head_oid": None, "dirty": {}},
            }}))

        baseline(head, dirty)
        (state / "current-baseline.json").write_text(json.dumps({
            "conversation_id": "test", "state_file": str(session), "updated_at": "2026-12-15T00:00:00Z",
        }))
        (cwd / "AGENTS.md").write_text("coordination\n")
        (nested / "new file.txt").write_text("nested edit\n")
        (cwd / "partial.txt").write_text("staged edit\n")
        git("update-index", "--add", "partial.txt")
        staged = git("rev-parse", ":partial.txt")
        (cwd / "partial.txt").write_text("collected edit\n")
        frozen = git("hash-object", "partial.txt")
        pending, spec = prepare()
        snapshot = spec["coverage_snapshot"]
        assert snapshot["collected_at"].endswith("Z")
        assert snapshot["repos"] == {
            root: {"base": head, "files": {"partial.txt": {"worktree": frozen, "index": staged}}},
            child: {"base": None, "files": {"new file.txt": {
                "worktree": git("hash-object", "new file.txt", repo=nested), "index": None}}},
        }, snapshot
        prompt = spec["objective"]
        assert all(s in prompt for s in (root, child, "nested edit", "staged edit", "collected edit")), prompt
        assert all(s not in prompt for s in ("old.txt", "tracked.py", "AGENTS.md", "current-baseline.json")), prompt
        (cwd / "partial.txt").write_text("later edit\n")
        receipt = execute(pending)
        assert receipt["receipt_version"] == 1 and receipt["coverage_snapshot"] == snapshot, receipt
        assert git("hash-object", "partial.txt") != frozen
        _, explicit = prepare(diff_ref="HEAD")
        assert "pre-existing" in explicit["objective"] and child not in explicit["coverage_snapshot"]["repos"]
        _, skipped = prepare(no_diff=True)
        assert "coverage_snapshot" not in skipped
        (cwd / "tracked.py").write_text("index only\n")
        git("update-index", "tracked.py")
        (cwd / "tracked.py").write_text("pre-existing\n")
        _, staged_only = prepare()
        assert "index only" in staged_only["objective"]
        assert staged_only["coverage_snapshot"]["repos"][root]["files"]["tracked.py"] == {
            "worktree": dirty["tracked.py"], "index": git("rev-parse", ":tracked.py"),
        }
        # The first commit can land after a session starts on an unborn branch.
        git("read-tree", "HEAD")
        (cwd / "tracked.py").write_text(git("show", "HEAD:tracked.py") + "\n")
        baseline(None, {})
        _, first_commit = prepare()
        assert "def greet()" in first_commit["objective"]
        assert first_commit["coverage_snapshot"]["repos"][root]["base"] is None
        baseline(head, {})
        (cwd / "tracked.py").unlink()
        _, deletion = prepare()
        assert deletion["coverage_snapshot"]["repos"][root]["files"]["tracked.py"]["worktree"] == "<deleted>"
        pending, _ = prepare(scene="work", files=["partial.txt"], verification=["echo verified > partial.txt"])
        work = execute(pending)
        assert work["error_class"] == "complete" and work["receipt_version"] == 1, work
        repos = work["work_snapshot"]["repos"]
        assert repos[root]["files"]["partial.txt"] == git("hash-object", "partial.txt")
        assert repos[root]["files"]["tracked.py"] == "<deleted>"
        assert repos[child]["files"]["new file.txt"] == git("hash-object", "new file.txt", repo=nested)
        assert "packages/child/new file.txt" in work["changed_files"]


CASES = [
    ("session baseline and frozen review and work snapshots", case_session_snapshots),
    ("review rounds", case_review_rounds),
    ("routing contract", case_routing),
    ("dispatch validation and missing scene", case_validation_and_missing_scene),
    ("dispatch sync report truncation images and diff", case_sync_report_truncation_images_and_diff),
    ("dispatch async and wait-receipt lifecycle", case_async_and_wait_receipt_lifecycle),
    ("wait-receipt error exit codes", case_wait_receipt_error_exit_codes),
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
