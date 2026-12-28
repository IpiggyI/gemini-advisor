#!/usr/bin/env python3
"""Offline process-boundary tests for dispatch.mjs and wait-receipt.mjs."""
import json
import os
import shutil
import signal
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
        "codex-models.mjs",
    ):
        shutil.copy2(PLUGIN_ROOT / "scripts" / name, scripts / name)

    shutil.copy2(orch_src := (PLUGIN_ROOT / "skills" / "orchestration" / "routing-profile.md"), orch / "routing-profile.md")
    shutil.copy2(PLUGIN_ROOT / "skills" / "orchestration" / "lane-preamble.md", orch / "lane-preamble.md")
    shutil.copy2(PLUGIN_ROOT / "skills" / "orchestration" / "lane-preamble-report.md", orch / "lane-preamble-report.md")
    assert orch_src.is_file()

    if include_scenes:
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
    env = runner_env()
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


def case_plugin_cwd():
    with tempfile.TemporaryDirectory() as tmp:
        plugin = setup_plugin_fixture(tmp)
        fake_codex(tmp)
        calls = Path(tmp) / "calls.jsonl"
        env = make_env(tmp, tmp, {"CALL_LOG": str(calls), "PROMPT_LOG": str(Path(tmp) / "prompt")})
        cmd = [NODE, str(plugin / "scripts/dispatch.mjs"), "--scene", "plan", "--objective", "Inspect"]
        alias = Path(tmp) / "alias"
        alias.symlink_to(plugin / "scripts", target_is_directory=True)
        for target in (plugin, plugin / "scripts", alias, None):
            args = ["--cwd", str(target)] if target else []
            result = subprocess.run(cmd + args, cwd=plugin, capture_output=True, text=True, env=env, timeout=6)
            assert result.returncode == 1 and "plugin directory" in result.stderr, result
            assert not calls.exists() and not list(plugin.rglob(".gemini-advisor"))
        sibling = Path(tmp) / "plugin-work"
        sibling.mkdir()
        for target in (plugin.parent, sibling):
            result = subprocess.run(cmd + ["--cwd", str(target)], cwd=plugin, capture_output=True, text=True, env=env, timeout=6)
            assert result.returncode == 0 and json.loads(result.stdout)["ok"], result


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
            [NODE, str(dispatch), "--scene", "plan", "--cwd", str(cwd), "--objective", "Check", "--main-session-id", "old"],
            capture_output=True, text=True, env=env,
        )
        assert res.returncode == 1 and "unknown argument: --main-session-id" in json.loads(res.stdout)["error"], res
        assert not call_log.exists()

        shutil.copy2(PLUGIN_ROOT / "skills/orchestration/scenes/plan.md", plugin / "skills/orchestration/scenes/plan.md")
        # Missing objective fails loud.
        res = subprocess.run(
            [NODE, str(dispatch), "--scene", "plan", "--cwd", str(cwd)],
            capture_output=True, text=True, env=env,
        )
        assert res.returncode == 1
        assert json.loads(res.stdout)["ok"] is False

        for name in ("run-codex.mjs", "dispatch.mjs"):
            help_result = subprocess.run([NODE, str(dispatch.with_name(name)), "--help"], cwd=cwd, env=env,
                                         capture_output=True, text=True)
            assert help_result.returncode == 0 and "Usage" in help_result.stdout
            assert not (cwd / ".gemini-advisor").exists()
        cmd = [NODE, str(dispatch), "--scene", "work", "--cwd", str(cwd), "--objective", "Implement"]
        for flags in (["--scene", "work"], ["--title", "a", "--title", "b"], ["--force", "--force"],
                      ["--async", "--async"], ["--diff", "--no-diff"], ["--no-diff", "--no-diff"]):
            bad = subprocess.run(cmd + flags, capture_output=True, text=True, env=env)
            assert bad.returncode and ("once" in bad.stderr or "mutually exclusive" in bad.stderr), bad
        bad = subprocess.run(cmd[:3] + ["check"] + cmd[4:], capture_output=True, text=True, env=env)
        assert bad.returncode and "plan, work, review" in bad.stderr, bad
        blocked = subprocess.run(cmd + ["--force"], capture_output=True, text=True,
                                 env={**env, "GEMINI_ADVISOR_LANE_ACTIVE": "1"})
        assert blocked.returncode and "GEMINI_ADVISOR_LANE_ACTIVE" in blocked.stderr and not call_log.exists()
        result = subprocess.run(cmd, capture_output=True, text=True, env=env, check=True)
        summary = json.loads(result.stdout)
        assert summary["verification_summary"]["status"] == "none_unverified" and summary["verdict"] is None
        assert summary["verification_summary"]["all_passed"] is None
        for scene in ("plan", "review", "work"):
            result = subprocess.run(cmd[:3] + [scene] + cmd[4:] + ["--verification", "echo ran > sentinel"],
                                    capture_output=True, text=True, env={**env, "CODEX_REPORT": "REJECT"}, check=True)
            summary = json.loads(result.stdout)
            assert summary["run_status"] == "complete" and summary["verdict"] == ("REJECT" if scene == "review" else None)
            assert (cwd / "sentinel").exists() == (scene == "work")
            assert ("# Verification" in prompt_log.read_text()) == (scene == "work")
            assert all(label in result.stderr for label in ("run:", "verification:", "[Next]"))
            if scene != "work":
                assert "verdict:" in result.stderr and "did not run 1" in result.stderr
                assert "files, objective or constraints" in summary["verification_summary"]["message"]
                assert summary["verification_summary"]["status"] == "not_run_report"
                assert "sentinel" not in prompt_log.read_text()

        # --objective-file loads objective cleanly and handles leading --- in text.
        obj_file = Path(tmp) / "objective.md"
        obj_file.write_text("---\nInspect module boundaries.\n", encoding="utf-8")
        res = subprocess.run(
            [NODE, str(dispatch), "--scene", "plan", "--cwd", str(cwd), "--objective-file", str(obj_file)],
            capture_output=True, text=True, env=env,
        )
        assert res.returncode == 0, (res.stdout, res.stderr)
        summary = json.loads(res.stdout)
        assert summary["ok"] is True and summary["mode"] == "sync" and summary["scene"] == "plan"
        assert "Inspect module boundaries." in prompt_log.read_text(encoding="utf-8")
    print("ASSERT dispatch validation: invalid and nested calls blocked, report commands ignored; --objective-file works")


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
                "--files", "tracked.py,new_helper.py", "--diff", "HEAD",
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
        assert not REMOVED.intersection(full_receipt)

        prompt_text = prompt_log.read_text(encoding="utf-8")
        assert "## Scene: `review`" in prompt_text and "default_dial:" not in prompt_text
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
            [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Review large diff", "--files", "big_blob.txt", "--diff"],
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
            [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Bad ref", "--files", "tracked.py", "--diff", "nonexistent-ref-xyz"],
            capture_output=True, text=True, env=env_short,
        )
        assert bad_diff.returncode == 1 and "failed" in json.loads(bad_diff.stdout)["error"], bad_diff.stdout

        # Async review with >60KB diff cleans temp diff file when background runner finishes.
        async_large = subprocess.run(
            [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Async large diff", "--files", "big_blob.txt", "--diff", "--async"],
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
            broken_runner = broken_plugin / "scripts/run-codex.mjs"
            broken_runner.write_text(broken_runner.read_text().replace(
                "async function main() {", 'async function main() { console.error("startup diagnostic"); return 2;'))
            isolated_tmpdir = broken_tmp / "tmpdiff"
            isolated_tmpdir.mkdir()
            broken_env = {**env_short, "TMPDIR": str(isolated_tmpdir), "TEMP": str(isolated_tmpdir), "TMP": str(isolated_tmpdir)}
            broken_launch = subprocess.run(
                [NODE, str(broken_plugin / "scripts" / "dispatch.mjs"), "--scene", "review", "--cwd", str(cwd), "--objective", "Broken async spawn", "--files", "big_blob.txt", "--diff", "--async"],
                capture_output=True, text=True, env=broken_env, timeout=6,
            )
            assert broken_launch.returncode == 1 and "exited early" in broken_launch.stderr, broken_launch
            broken_log, = (cwd / ".gemini-advisor/running").glob("*.log")
            assert len(broken_log.stem) == 64 and "startup diagnostic" in broken_log.read_text()
            assert str(broken_log) in broken_launch.stderr and "startup diagnostic" in broken_launch.stderr
            assert not list((cwd / ".gemini-advisor/pending").glob("*.json"))
            assert list(isolated_tmpdir.glob("gemini-advisor-diff-*.diff")) == [], list(isolated_tmpdir.iterdir())

            # Title normalization also works with a temporary diff.
            bad_title_res = subprocess.run(
                [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Review", "--title", "Review\n3", "--diff"],
                capture_output=True, text=True, env=broken_env, timeout=6,
            )
            assert bad_title_res.returncode == 0 and "Normalized title" in bad_title_res.stderr, bad_title_res
            assert list(isolated_tmpdir.glob("gemini-advisor-diff-*.diff")) == [], list(isolated_tmpdir.iterdir())

        # A detached runner owns the whole-tree attachment even on interruption.
        prompt_log.unlink()
        interrupted = subprocess.run(
            [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Stop", "--async"],
            capture_output=True, text=True, env={**env_short, "CODEX_DELAY_SEC": "10", "TMPDIR": tmp}, check=True,
        )
        started = json.loads(interrupted.stdout)
        deadline = time.monotonic() + 6
        while not prompt_log.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        marker = json.loads(Path(started["running_marker"]).read_text())
        os.kill(marker["pid"], signal.SIGTERM)
        while time.monotonic() < deadline and (not Path(started["receipt_path"]).exists() or list(Path(tmp).glob("*.diff"))):
            time.sleep(0.03)
        assert json.loads(Path(started["receipt_path"]).read_text())["error_class"] == "interrupted"
        assert diff_marker in prompt_log.read_text() and not list(Path(tmp).glob("*.diff"))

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
        assert fail_json["verification_summary"]["failed"] == 1 and fail_json["verification_summary"]["status"] == "failed"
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
        third = subprocess.run(resume + ["--no-diff"], capture_output=True, text=True, env=env)
        assert third.returncode == 0 and prompt.read_text().count("=== Round 3 ===") == 1, third
        assert json.loads(third.stdout)["spec_hash"] != json.loads(second.stdout)["spec_hash"]
    print("ASSERT review rounds: resumed reviews retain the prefix without a session cap")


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
                "--scene", "plan",
                "--cwd", str(cwd),
                "--objective", "Run async inspection",
                "--verification", "echo unsafe > sentinel", "--async",
            ],
            capture_output=True, text=True, env=env, timeout=6,
        )
        launch_elapsed = time.monotonic() - t0
        assert res.returncode == 0, (res.stdout, res.stderr)
        assert launch_elapsed < 2.5, launch_elapsed
        launched = json.loads(res.stdout)
        assert launched["ok"] is True and launched["mode"] == "async", launched
        assert any("did not run 1" in warning for warning in launched["warnings"])
        pending = json.loads(Path(launched["pending_path"]).read_text())
        assert pending["ignored_verification_count"] == 1 and pending["verification"] == []
        spec_hash = launched["spec_hash"]
        running_log = Path(launched["running_log"])
        assert running_log == cwd / ".gemini-advisor/running" / f"{spec_hash}.log" and running_log.is_file()
        assert str(wait_receipt) in launched["await_command"]
        assert f"--spec-hash {spec_hash[:12]} " in launched["await_command"]

        wait_res = subprocess.run(
            [NODE, str(wait_receipt), "--spec-hash", spec_hash[:12].upper(), "--cwd", str(cwd), "--poll-ms", "50", "--timeout-sec", "8"],
            capture_output=True, text=True, env=env, timeout=10,
        )
        assert wait_res.returncode == 0, (wait_res.stdout, wait_res.stderr)
        waited = json.loads(wait_res.stdout)
        assert waited["spec_hash"] == spec_hash
        assert waited["error_class"] == "complete"
        assert waited["codex_session_id"] == "dispatch-sess-1"
        assert waited["model_used"] == "gpt-6.3-astra"
        assert waited["effort"] == "medium"
        assert waited["scene"] == "plan" and waited["verdict"] is None
        assert waited["run_status"] == "complete" and waited["verification_summary"]["status"] == "not_run_report"
        assert not (cwd / "sentinel").exists()
        assert waited["report_excerpt"] == "ACCEPT\nAsync report delivered."
        assert waited["truncated"] is False
        assert waited["receipt_path"] == launched["receipt_path"]
        assert not Path(launched["running_marker"]).exists()
        assert not running_log.exists()
        assert not Path(launched["pending_path"]).exists()

        # Identical requests get separate receipts.
        replay = subprocess.run(
            [
                NODE, str(dispatch),
                "--scene", "plan",
                "--cwd", str(cwd),
                "--objective", "Run async inspection",
                "--async",
            ],
            capture_output=True, text=True, env={**env, "CODEX_REPORT": "ACCEPT\nFresh second report."}, timeout=6,
        )
        assert replay.returncode == 0, replay
        replay_info = json.loads(replay.stdout)
        assert replay_info["spec_hash"] != spec_hash
        replay_wait = subprocess.run(
            [NODE, str(wait_receipt), "--spec-hash", replay_info["spec_hash"], "--cwd", str(cwd), "--poll-ms", "50", "--timeout-sec", "8"],
            capture_output=True, text=True, env=env, timeout=10,
        )
        assert replay_wait.returncode == 0
        assert "Fresh second report." in json.loads(replay_wait.stdout)["report_excerpt"]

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
        for bad_hash in ("../../../outside", "../../outside", "z" * 8, "a" * 7, "a" * 13, "a" * 63):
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

        receipts = running_dir.parent / "receipts"
        receipts.mkdir()
        orphan_hash = "f" * 64
        orphan_log = running_dir / f"{orphan_hash}.log"
        orphan_log.write_text("orphan diagnostic\n")
        orphan_cmd = [NODE, str(wait_receipt), "--cwd", str(cwd), "--spec-hash", orphan_hash[:12],
                      "--poll-ms", "20", "--start-grace-ms", "60"]
        orphan = subprocess.run(orphan_cmd, capture_output=True, text=True, env=env, timeout=5)
        assert orphan.returncode == 1 and orphan_log.exists(), orphan
        assert str(orphan_log) in orphan.stderr and "orphan diagnostic" in orphan.stderr, orphan
        for error_class in ("codex_failed", "complete"):
            (receipts / f"{orphan_hash}.json").write_text(json.dumps({"error_class": error_class}))
            result = subprocess.run(orphan_cmd, capture_output=True, text=True, env=env, timeout=5)
            assert result.returncode == 0 and json.loads(result.stdout)["error_class"] == error_class, result
            assert orphan_log.exists() == (error_class == "codex_failed")
        orphan_log.mkdir()
        unremovable = subprocess.run(orphan_cmd, capture_output=True, text=True, env=env, timeout=5)
        assert unremovable.returncode == 0 and json.loads(unremovable.stdout)["error_class"] == "complete", unremovable
        assert "Could not remove" in unremovable.stderr and str(orphan_log) in unremovable.stderr, unremovable
        orphan_log.rmdir()
        first, other = "d" * 64, "d" * 12 + "e" * 52
        cmd = [NODE, str(wait_receipt), "--cwd", str(cwd), "--spec-hash", first[:8], "--poll-ms", "15",
               "--start-grace-ms", "3000", "--timeout-sec", "4"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as waiter:
            time.sleep(0.2)
            (running_dir / f"{first}.json").write_text("{}")
            time.sleep(0.3)
            (running_dir / f"{other}.json").write_text("{}")
            time.sleep(0.1)
            (receipts / f"{first}.json").write_text(json.dumps({"spec_hash": first, "error_class": "complete"}))
            out, err = waiter.communicate(timeout=5)
            assert waiter.returncode == 0 and json.loads(out)["spec_hash"] == first, err
        clash = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
        assert clash.returncode == 1 and first in clash.stderr and other in clash.stderr, clash
        historical = {"scene": "work", "error_class": "timeout", "verdict": "old", **dict.fromkeys(REMOVED, "old")}
        (receipts / f"{first}.json").write_text(json.dumps(historical))
        summary = json.loads(subprocess.check_output([NODE, str(wait_receipt), "--cwd", str(cwd), "--spec-hash", first], env=env))
        assert summary["run_status"] == "timeout" and summary["verdict"] is None
        assert summary["verification_summary"]["status"] == "not_run_aborted"
        assert summary["verification_summary"]["all_passed"] is None and not REMOVED.intersection(summary)

        # 2. Stale marker (>= 180s mtime) -> exit 2.
        stale_hash = "a" * 64
        stale_marker = running_dir / f"{stale_hash}.json"
        stale_marker.write_text('{"phase":"cli","events":1}\n', encoding="utf-8")
        old_ts = time.time() - 200
        os.utime(stale_marker, (old_ts, old_ts))
        stale_log = stale_marker.with_suffix(".log")
        for content, expected in (("x" * 5000 + "\nstale diagnostic\n", "stale diagnostic"), ("", "(empty)")):
            stale_log.write_text(content)
            stale = subprocess.run(
                [NODE, str(wait_receipt), "--spec-hash", stale_hash, "--cwd", str(cwd), "--poll-ms", "50"],
                capture_output=True, text=True, env=env, timeout=5,
            )
            assert stale.returncode == 2 and stale_log.read_text() == content, stale
            assert str(stale_log) in stale.stderr and expected in stale.stderr and "xxxx" not in stale.stderr, stale

        # 3. Vanished marker without receipt -> exit 2.
        vanish_hash = "b" * 64
        vanish_marker = running_dir / f"{vanish_hash}.json"
        vanish_log = vanish_marker.with_suffix(".log")
        vanish_log.write_text("vanished diagnostic\n")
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
        assert vanish_log.exists() and str(vanish_log) in vanished.stderr and "vanished diagnostic" in vanished.stderr

        # 4. Fresh marker + --timeout-sec expiry -> exit 124.
        live_hash = "c" * 64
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
                cmd = [NODE, str(dispatch), "--scene", "review", "--cwd", str(cwd), "--objective", "Review", "--no-diff"]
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


def case_scoped_review():
    with tempfile.TemporaryDirectory() as tmp:
        scripts = setup_plugin_fixture(tmp) / "scripts"
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        env = make_env(tmp, bin_dir, {"CALL_LOG": str(bin_dir / "calls"), "PROMPT_LOG": str(bin_dir / "prompt")})
        cwd = Path(tmp) / "workspace"
        repo = cwd / "repo"
        repo.mkdir(parents=True)
        init_git_repo(repo)
        nested = repo / "child"
        nested.mkdir()
        subprocess.run([GIT, "init", "-q", str(nested)], check=True)
        linked = cwd / "linked"
        subprocess.run([GIT, "-C", str(repo), "worktree", "add", "-q", "--detach", str(linked)], check=True)
        (repo / "tracked.py").unlink()
        (linked / "tracked.py").write_text("linked edit")
        (nested / "new file.txt").write_text("unborn file")
        (repo / "new").write_text("untracked content")
        (cwd / "outside").write_text("outside content")
        (cwd / "gbk").write_bytes("中文".encode("gbk"))
        (cwd / "unrelated").symlink_to(bin_dir)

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

        files = ["repo/tracked.py", "linked/tracked.py", "repo/new", "repo/child", "outside", "gbk", "./gbk"]
        pending, spec = prepare(files=files)
        prompt = spec["objective"]
        for text in ("deleted file mode", "+linked edit", "unborn file", "untracked content", "outside content", "gbk: invalid UTF-8"):
            assert text in prompt, prompt
        assert "�" not in prompt and "unrelated" not in prompt
        assert not REMOVED.intersection(spec) and spec["dispatch_id"]
        (cwd / "gbk").write_text("later")
        receipt = execute(pending)
        assert not REMOVED.intersection(receipt)
        for key in ("dispatch_id", "no_diff"):
            assert receipt[key] == spec[key]
        assert not {"coverage_snapshot", "work_snapshot"}.intersection(spec)
        assert not {"coverage_snapshot", "work_snapshot"}.intersection(receipt)
        _, outside = prepare()
        assert "Outside a Git work tree" in outside["objective"] and "--files" in outside["objective"]
        for options, reason in (({"files": ["../other"], "no_diff": True}, "escapes workspace"),
                                ({"files": files, "diff_ref": "HEAD"}, "failed")):
            result = subprocess.run([NODE, "--input-type=module", "-e",
                "import {prepareDispatch} from './dispatch.mjs'; await prepareDispatch(JSON.parse(process.argv[1]));",
                json.dumps(dict(cwd=str(cwd), scene="review", objective="Inspect", **options))],
                cwd=scripts, env=env, capture_output=True, text=True)
            assert result.returncode and reason in result.stderr, result
        _, inline = prepare(files=["outside"], objective="diff --git a/file b/file")
        assert "outside content" not in inline["objective"]
        env["CODEX_REPORT"] = "REJECT\nBlocking: 1"
        rejected = execute(prepare(files=["outside"], no_diff=True)[0])
        env["CODEX_REPORT"] = "ACCEPT"
        accepted = execute(prepare(files=["outside"], no_diff=True)[0])
        assert rejected["dispatch_id"] != accepted["dispatch_id"]
        old = cwd / ".gemini-advisor/receipts" / (rejected["spec_hash"] + ".json")
        assert json.loads(old.read_text())["verdict"] == "REJECT"


def case_tree_diff():
    with tempfile.TemporaryDirectory() as tmp:
        scripts = setup_plugin_fixture(tmp) / "scripts"
        root = Path(tmp) / "repo"
        root.mkdir()
        init_git_repo(root)
        env = make_env(tmp, Path(tmp), {"TMPDIR": tmp})

        def git(*args):
            subprocess.run([GIT, *args], cwd=root, check=True, capture_output=True)

        def prepare(cwd=root, failure=None, **options):
            args = {"scene": "review", "cwd": str(cwd), "objective": "Review", **options}
            script = ("import {prepareDispatch} from './dispatch.mjs';"
                      "console.log(JSON.stringify(await prepareDispatch(JSON.parse(process.argv[1]))));")
            result = subprocess.run([NODE, "--input-type=module", "-e", script, json.dumps(args)],
                                    cwd=scripts, capture_output=True, text=True, env=env)
            if failure:
                assert result.returncode and failure in result.stderr, result
                return
            assert result.returncode == 0, result.stderr
            pending = Path(json.loads(result.stdout)["pendingPath"])
            return json.loads(pending.read_text())["objective"]

        assert "No Git changes" in prepare()
        # Force the same slug twice, while allowing distinct dispatch IDs.
        collide = """
import crypto from 'node:crypto';
import {syncBuiltinESMExports} from 'node:module';
import {prepareDispatch} from './dispatch.mjs';
import {readFile} from 'node:fs/promises';
Date.now = () => 123;
crypto.randomBytes = n => Buffer.alloc(n);
syncBuiltinESMExports();
const args = {cwd: process.argv[1], scene: 'plan', objective: 'collision'};
const {pendingPath} = await prepareDispatch(args);
const saved = await readFile(pendingPath, 'utf8');
try {
  await prepareDispatch(args);
  throw Error('collision accepted');
} catch (err) {
  if (err.code !== 'EEXIST') throw err;
}
if (saved !== await readFile(pendingPath, 'utf8')) throw Error('existing spec damaged');
"""
        subprocess.run([NODE, "--input-type=module", "-e", collide, str(root)], cwd=scripts, env=env, check=True)
        sub = root / "sub"
        sub.mkdir()
        for name in ("source", "delete", "edit"):
            (sub / name).write_text(name + "\n")
        (root / ".gitignore").write_text("ignored\n")
        git("add", "sub", ".gitignore")
        git("commit", "-m", "paths")
        git("mv", "sub/source", "sub/renamed")
        (sub / "delete").unlink()
        (sub / "edit").write_text("unstaged edit\n")
        (sub / "staged").write_text("index content\n")
        git("add", "sub/staged")
        (sub / "空 格.txt").write_text("untracked file")
        (sub / "ignored").write_text("secret")
        (sub / "binary").write_bytes(b"a\0b")
        (sub / "invalid").write_bytes(b"\xff")
        (root / "tracked.py").write_text("outside only")
        text = prepare(sub)
        for token in ("rename from", "deleted file mode", "+unstaged edit", "+index content", "空 格.txt",
                      "+untracked file", "Binary files", "invalid UTF-8"):
            assert token in text, (token, text)
        assert "outside only" not in text and "secret" not in text
        assert "outside only" in prepare()
        assert "outside only" not in prepare(objective="diff --git a/x b/x")
        assert "outside only" in prepare(objective="diff --git a/x b/x", diff_ref="HEAD")
        prepare(failure="Invalid Git base", diff_ref="missing-ref")
        unborn = Path(tmp) / "unborn"
        git("init", str(unborn))
        (unborn / "first").write_text("initial staged")
        git("-C", str(unborn), "add", "first")
        text = prepare(unborn)
        assert "unborn HEAD" in text and "+initial staged" in text, text
        git("-C", str(unborn), "config", "core.repositoryformatversion", "999")
        prepare(unborn, failure="git rev-parse failed")



class DispatchFixture:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.plugin = setup_plugin_fixture(tmp)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        fake_codex(self.bin)
        self.cwd = self.tmp / "repo"
        self.cwd.mkdir()
        self.calls = self.tmp / "calls"
        self.env = make_env(tmp, self.bin, {"CALL_LOG": str(self.calls), "PROMPT_LOG": str(self.tmp / "prompt")})

    def script(self, name, *args, **env):
        return subprocess.run([NODE, str(self.plugin / "scripts" / name), *args, "--cwd", str(self.cwd)],
                              capture_output=True, text=True, env={**self.env, **env}, timeout=20)

    def dispatch(self, scene, *args, **env):
        result = self.script("dispatch.mjs", "--scene", scene, "--objective", "Inspect", *args, **env)
        return result, json.loads(result.stdout)

    def wait(self, spec_hash, **env):
        return self.script("wait-receipt.mjs", "--spec-hash", spec_hash, "--poll-ms", "50", "--timeout-sec", "8", **env)


def case_one_plugin_two_catalogs():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = DispatchFixture(tmp)
        for version in ("6.3", "7.1"):
            result, summary = fixture.dispatch("plan", CATALOG=catalog((f"gpt-{version}-astra", "list", ("medium",))))
            assert result.returncode == 0 and summary["model_used"] == f"gpt-{version}-astra", summary
        result, summary = fixture.dispatch("plan", CATALOG=catalog(("gpt-7.1-sol", "list", ("medium",))))
        assert result.returncode == 1 and summary["ok"] is False and summary["error_class"] == "model_unresolved", summary
        assert "gpt-7.1-sol" in summary["reason"] and "[Next] Delete the pending spec" in result.stderr, result.stderr
        assert len(list((fixture.cwd / ".gemini-advisor/pending").glob("*.json"))) == 1
        assert summary["verification_summary"]["status"] == "not_run_report", summary
        waited = fixture.wait(summary["spec_hash"])
        waited_summary = json.loads(waited.stdout)
        assert waited_summary["ok"] is False and waited_summary["next_action"] == summary["next_action"]
        assert waited_summary["pending_path"] == summary["pending_path"] and waited_summary["pending_path"] is not None
        assert waited_summary["after"] == "Discuss the plan and open decisions."


def case_resume_dial():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = DispatchFixture(tmp)
        seed_prior_receipt(fixture.cwd, "s1", model="gpt-6.2-sol", effort="xhigh")
        seed_prior_receipt(fixture.cwd, "plain", model="provider/model", effort=None)
        for args, model, effort in (
            (["s1"], "gpt-6.2-sol", "xhigh"), (["s1", "--effort", "low"], "gpt-6.2-sol", "low"),
            (["s1", "--model", "gpt-6.3-astra", "--effort", "high"], "gpt-6.3-astra", "high"),
            (["plain"], "provider/model", None),
        ):
            result, launched = fixture.dispatch("plan", "--async", "--resume", *args, CODEX_DELAY_SEC="0.6")
            assert result.returncode == 0, launched
            pending = json.loads(Path(launched["pending_path"]).read_text())
            assert (pending["model"], pending.get("effort")) == (model, effort), pending
            summary = json.loads(fixture.wait(launched["spec_hash"]).stdout)
            assert (summary["model_used"], summary["effort"]) == (model, effort), summary
            Path(summary["receipt_path"]).unlink()
        fixture.calls.unlink()
        for args, word in ((["s1", "--model", "astra"], "another series"), (["absent"], "No receipt")):
            result, payload = fixture.dispatch("plan", "--resume", *args)
            assert result.returncode == 1 and word in payload["error"], payload
        assert not fixture.calls.exists() and not list((fixture.cwd / ".gemini-advisor/pending").glob("*.json"))


def case_review_next_reaches_every_reader():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = DispatchFixture(tmp)
        after = "Assess the findings and decide on fixes."
        resume = []
        for number in (1, 2, 3):
            result, summary = fixture.dispatch("review", "--no-diff", *resume)
            assert result.returncode == 0, summary
            word = "--resume dispatch-sess-1" if number < 3 else "Start no further round"
            assert word in summary["next_action"], summary
            assert f"[Next] {after} {summary['next_action']}\n" in result.stderr, result.stderr
            assert json.loads(fixture.wait(summary["spec_hash"]).stdout)["next_action"] == summary["next_action"]
            resume = ["--resume", "dispatch-sess-1"]
        result, summary = fixture.dispatch("plan")
        assert summary["next_action"] is None and summary["after"] == "Discuss the plan and open decisions."
        assert "[Next] Discuss the plan and open decisions.\n" in result.stderr, result.stderr
        assert json.loads(fixture.wait(summary["spec_hash"]).stdout)["after"] == summary["after"]


def case_work_report_reaches_summary():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = DispatchFixture(tmp)
        (fixture.cwd / "a.txt").write_text("x")
        report = "WORKER REPORT\n\n## GAPS\nThe table named in the contract does not exist.\n\n## OBJECTIVE\nNothing done."
        result, summary = fixture.dispatch("work", "--files", "a.txt", CODEX_REPORT=report)
        assert result.returncode == 1 and summary["error_class"] == "no_diff" and summary["changed_files"] == [], summary
        assert summary["next_action"].startswith("Read GAPS in the report first. If the run stopped on a wrong fact, "), summary
        assert summary["report_excerpt"] == report and summary["report_note"] is None, summary
        assert json.loads(fixture.wait(summary["spec_hash"]).stdout)["report_excerpt"] == report
        result, summary = fixture.dispatch("work", CODEX_REPORT="All done.")
        assert result.returncode == 0 and summary["report_excerpt"] == "All done.", summary
        assert summary["after"] == "Check changes and gaps; settle wrong facts first."
        assert summary["lane_finished_at"], summary
        waited_work = json.loads(fixture.wait(summary["spec_hash"]).stdout)
        assert waited_work["after"] == summary["after"] and waited_work["lane_finished_at"] == summary["lane_finished_at"]
        assert "no GAPS section" in summary["report_note"] and "unknown" in summary["report_note"], summary
        assert f"report: {summary['report_note']}" in result.stderr, result.stderr


def case_report_excerpt():
    summaries = lambda *receipts: json.loads(subprocess.check_output(
        [NODE, "--input-type=module", "-e",
         f"import {{formatReceiptSummary}} from {json.dumps((PLUGIN_ROOT / 'scripts/dispatch.mjs').as_uri())};"
         "let raw = ''; for await (const chunk of process.stdin) raw += chunk;"
         "console.log(JSON.stringify(JSON.parse(raw).map((receipt) => formatReceiptSummary(receipt, 'r'))));"],
        input=json.dumps(receipts), text=True))
    work = lambda message, **fields: {"scene": "work", "error_class": "complete", "codex_final_message": message, **fields}
    long = "word " * 4_000
    gap = "- the migration was not run"
    late = f"## OBJECTIVE\n{long}\n## CHANGES\nnone\n## GAPS\n{gap}\n## VERIFIED\nok"
    table = f"| Field | Result |\n| --- | --- |\n| CHANGES | {long} |\n| GAPS | migration not run |\n| VERIFIED | ok |"
    huge = "\n".join(f"- gap {number}: " + "x" * 80 for number in range(200))
    full, only = f"WORKER REPORT\n\n**GAPS**\n{huge}", f"GAPS\n{huge}"
    cut, whole, sole, none, blank, no_gaps, rows, plan, review, failed_deleted = summaries(
        work(late), work(f"{full}\n\n**CHANGES**\n{long}"), work(only), work(None), work("  \n"),
        work(long), work(table), {"scene": "plan", "error_class": "complete", "report": long, "codex_final_message": long},
        {"scene": "review", "error_class": "complete", "report": long, "codex_final_message": long,
         "lane_finished_at": "2026-12-28T00:00:00Z", "after": "Assess the findings and decide on fixes.",
         "pending_path": "/nonexistent/pending/old.json"},
        {"scene": "work", "error_class": "no_diff", "codex_final_message": "WORKER REPORT\n\n## GAPS\nnone",
         "pending_path": "/nonexistent/pending/deleted.json"})
    assert cut["report_excerpt"].startswith(f"## GAPS\n{gap}\n\n## OBJECTIVE\nword") and cut["truncated"], cut
    assert cut["report_excerpt"].endswith("...[truncated]") and 7_000 < len(cut["report_excerpt"]) <= 8_000
    assert rows["report_excerpt"].startswith("| GAPS | migration not run |\n\n| Field") and rows["report_note"] is None, rows
    assert len(huge) > 8_000 and huge in whole["report_excerpt"] and whole["truncated"] is True, whole
    assert whole["report_note"] is None and long[:20] not in whole["report_excerpt"], whole
    assert sole["report_excerpt"] == only and sole["truncated"] is False, sole
    for summary in (none, blank):
        assert summary["report_excerpt"] == "" and "no report" in summary["report_note"], summary
        assert "unknown" in summary["report_note"], summary
    assert "no GAPS section" in no_gaps["report_note"] and no_gaps["truncated"] and len(no_gaps["report_excerpt"]) <= 8_000
    assert plan["report_note"] is None and plan["truncated"] and plan["report_excerpt"].startswith("word"), plan
    assert plan["after"] is None and plan["lane_finished_at"] is None and plan["pending_path"] is None, plan
    assert review["truncated"] and "Rare" in review["report_note"] and "receipt_path" in review["report_note"], review
    assert review["after"] == "Assess the findings and decide on fixes."
    assert review["lane_finished_at"] == "2026-12-28T00:00:00Z" and review["pending_path"] is None, review
    assert failed_deleted["error_class"] == "no_diff" and failed_deleted["pending_path"] is None, failed_deleted


def case_waits_survive_clock_jump():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = DispatchFixture(tmp)
        jump = clock_jump(tmp)
        _, launched = fixture.dispatch("plan", "--async", CODEX_DELAY_SEC="1", NODE_OPTIONS=jump)
        assert Path(launched["running_marker"]).exists() or Path(launched["receipt_path"]).exists(), launched
        assert fixture.wait(launched["spec_hash"]).returncode == 0
        for spec_hash in ("abcdef01", "a" * 64):
            started = time.monotonic()
            missing = fixture.script("wait-receipt.mjs", "--spec-hash", spec_hash, "--start-grace-ms", "900",
                                     "--poll-ms", "50", NODE_OPTIONS=jump)
            assert missing.returncode == 1 and time.monotonic() - started >= 0.9, missing


CASES = [
    ("plugin cwd guard", case_plugin_cwd),
    ("whole tree review", case_tree_diff),
    ("scoped review and raw-byte digests", case_scoped_review),
    ("review rounds", case_review_rounds),
    ("routing contract", case_routing),
    ("dispatch validation and missing scene", case_validation_and_missing_scene),
    ("dispatch sync report truncation images and diff", case_sync_report_truncation_images_and_diff),
    ("dispatch async and wait-receipt lifecycle", case_async_and_wait_receipt_lifecycle),
    ("wait-receipt error exit codes", case_wait_receipt_error_exit_codes),
]


def test_help_mentions_force_and_windows_sync():
    dispatch = PLUGIN_ROOT / "scripts" / "dispatch.mjs"
    res = subprocess.run([NODE, str(dispatch), "--help"], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
    for needle in ("--force", "300s failure cooldown only", "Windows CLI", "omit --async", "run sync in background",
                   "--async returns await_command", "never poll or kill active runners", "luna, sol, astra", "--no-diff skips review"):
        assert needle in res.stdout, (needle, res.stdout)


CASES += [
    ("one plugin copy resolves two catalogs", case_one_plugin_two_catalogs),
    ("resume keeps model and effort", case_resume_dial),
    ("review next_action reaches every reader", case_review_next_reaches_every_reader),
    ("work report reaches the summary", case_work_report_reaches_summary),
    ("report excerpt", case_report_excerpt),
    ("waits survive a clock jump", case_waits_survive_clock_jump),
]
CASES.append(("dispatch --help documents --force and Windows sync", test_help_mentions_force_and_windows_sync))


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
