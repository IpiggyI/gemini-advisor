#!/usr/bin/env python3
"""Offline process-boundary tests for the Codex runner."""
import hashlib
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from datetime import datetime, timezone


REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gemini-advisor"
NODE = shutil.which("node")


def base_spec(**overrides):
    scene = overrides.get("scene") or ("plan" if overrides.get("mode") == "report" else "work")
    spec = {
        "scene": scene,
        "objective": "exercise the runner contract",
        "files": [],
        "interfaces": "none",
        "constraints": "none",
        "verification": [] if scene != "work" else ["true"],
    }
    spec.update(overrides)
    return spec


REMOVED = {"plan_id", "unit_names", "review_sha256", "review_files", "review_frozen_at",
           "allow_stale_reuse_reason", "escalate_reason", "escalated"}


def runner_env():
    env = os.environ.copy()
    env.pop("GEMINI_ADVISOR_LANE_ACTIVE", None)
    return env


def copy_runner(tmp, name="run-codex.mjs", *, preamble=True, report_preamble=True):
    plugin = Path(tmp) / "plugin"
    scripts = plugin / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PLUGIN_ROOT / "plugin.json", plugin / "plugin.json")
    for script_name in {name, "runner-common.mjs", "codex-models.mjs"}:
        shutil.copy2(PLUGIN_ROOT / "scripts" / script_name, scripts / script_name)
    orch = plugin / "skills" / "orchestration"
    orch.mkdir(parents=True, exist_ok=True)
    source = PLUGIN_ROOT / "skills" / "orchestration"
    shutil.copytree(source / "scenes", orch / "scenes", dirs_exist_ok=True)
    shutil.copy2(source / "routing-profile.md", orch / "routing-profile.md")
    if preamble:
        (orch / "lane-preamble.md").write_text("STUB LANE PREAMBLE", encoding="utf-8")
    if report_preamble:
        (orch / "lane-preamble-report.md").write_text("STUB REPORT PREAMBLE", encoding="utf-8")
    return scripts / name


def seed_prior_receipt(cwd, session_id="resume-123", age_sec=60, *, name=None, **fields):
    receipts_dir = Path(cwd) / ".gemini-advisor" / "receipts"
    receipts_dir.mkdir(parents=True, exist_ok=True)
    finished_at = datetime.fromtimestamp(time.time() - age_sec, tz=timezone.utc).isoformat()
    (receipts_dir / ("prior-%s.json" % (name or session_id))).write_text(
        json.dumps({
            "receipt_version": 1,
            "codex_session_id": session_id,
            "lane_finished_at": finished_at,
            "finished_at": finished_at,
            "error_class": "complete",
            "model": "gpt-6.3-astra",
            "effort": "medium",
            **fields,
        }),
        encoding="utf-8",
    )


def catalog(*models):
    """The JSON of `codex debug models` for (slug, visibility, efforts) rows."""
    return json.dumps({"models": [
        {"slug": slug, "visibility": visibility, "supported_reasoning_levels": [{"effort": effort} for effort in efforts]}
        for slug, visibility, efforts in models
    ]})


DEFAULT_CATALOG = catalog(*((f"gpt-6.3-{series}", "list", ("low", "medium", "high", "xhigh"))
                            for series in ("luna", "sol", "astra")))
CATALOG_REPLY = """
import json as _json, os as _os, sys as _sys, time as _time
if _sys.argv[1:] == ["debug", "models"]:
    if _os.environ.get("CATALOG_LOG"):
        with open(_os.environ["CATALOG_LOG"], "a") as _log:
            _log.write(_json.dumps([_os.getcwd(), _os.environ.get("GEMINI_ADVISOR_LANE_ACTIVE")]) + "\\n")
    _time.sleep(float(_os.environ.get("CATALOG_SLEEP", "0")))
    print(_os.environ.get("CATALOG", %r))
    print("catalog stderr", file=_sys.stderr)
    raise SystemExit(int(_os.environ.get("CATALOG_EXIT", "0")))
""" % DEFAULT_CATALOG


def write_executable(directory, name, contents):
    path = Path(directory) / name
    if name == "codex" and "python3" in contents.split("\n", 1)[0]:
        contents = contents.replace("\n", "\n" + CATALOG_REPLY, 1)
    path.write_text(contents, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def run_runner(runner, cwd, spec, path_dir, env_extra=None, *, pending=False, timeout=None, extra_args=None):
    spec_path = (
        Path(cwd) / ".gemini-advisor" / "pending" / "job.json"
        if pending
        else Path(cwd) / "job.json"
    )
    spec_path.parent.mkdir(parents=True, exist_ok=True)
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    home_dir = Path(cwd).parent / "home"
    home_dir.mkdir(parents=True, exist_ok=True)
    env = runner_env()
    env["PATH"] = os.pathsep.join((str(path_dir), str(Path(sys.executable).parent)))
    env["HOME"] = str(home_dir)
    env["USERPROFILE"] = str(home_dir)
    if env_extra:
        env.update(env_extra)
    cmd = [NODE, str(runner), "--spec", str(spec_path), "--cwd", str(cwd)]
    if extra_args:
        cmd.extend(extra_args)
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
    )
    receipt = None
    if result.stdout.strip():
        receipt = json.loads(result.stdout)
    return result, receipt


def fake_git(directory, exit_code=0):
    write_executable(
        directory,
        "git",
        "#!/bin/sh\nexit %d\n" % exit_code,
    )


def fake_codex(directory):
    write_executable(
        directory,
        "codex",
        """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["CALL_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(args) + "\\n")
if args == ["--version"]:
    raise SystemExit(0)
mode = os.environ.get("CODEX_MODE", "success")
if mode == "fail_before_session":
    raise SystemExit(1)
if mode == "no_events":
    raise SystemExit(0)
prompt = sys.stdin.read()
if prompt:
    with open(os.environ["PROMPT_LOG"], "w", encoding="utf-8") as handle:
        handle.write(prompt)
print(json.dumps({"type": "thread.started", "thread_id": "fresh-session"}))
if mode == "fail_after_session":
    raise SystemExit(1)
if mode == "multi_terminal":
    import time
    print(json.dumps({"type": "turn.completed"}), flush=True)
    time.sleep(0.12)
    print(json.dumps({"type": "turn.completed"}), flush=True)
    time.sleep(0.02)
else:
    print(json.dumps({"type": "turn.completed"}))
""",
    )


def fake_report_cli(directory):
    write_executable(
        directory, "codex",
        """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ["CALL_LOG"], "a") as handle:
    handle.write(json.dumps(args) + "\\n")
if args == ["--version"]:
    raise SystemExit(0)
assert os.environ.get("GEMINI_ADVISOR_LANE_ACTIVE") == "1"
if os.environ.get("REPORT_PRE_SESSION_FAILURE"):
    raise SystemExit(1)
prompt = sys.stdin.read()
Path(os.environ["PROMPT_LOG"]).write_text(prompt)
if os.environ.get("WRITE_FILE"):
    Path(os.environ["WRITE_FILE"]).write_text("modified")
print(json.dumps({"type": "thread.started", "thread_id": "report-session"}))
for text in json.loads(os.environ.get("REPORT_CHUNKS", '["intermediate message", "Report findings."]')):
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": text}}))
print(json.dumps({"type": "turn.completed"}))
""",
    )


def routing_fixture(tmp):
    root = Path(tmp)
    cwd, bin_dir = root / "repo", root / "bin"
    cwd.mkdir()
    bin_dir.mkdir()
    fake_report_cli(bin_dir)
    fake_git(bin_dir)
    probe = root / "spawn.cjs"
    probe.write_text(
        'require("node:diagnostics_channel").subscribe("child_process", () => '
        'require("node:fs").appendFileSync(process.env.SPAWN_LOG, "spawn\\n"));'
    )
    return cwd, bin_dir, {
        "CALL_LOG": str(root / "calls"), "PROMPT_LOG": str(root / "prompt"),
        "SPAWN_LOG": str(root / "spawns"), "NODE_OPTIONS": f'--require="{probe}"',
        "TMPDIR": tmp, "TEMP": tmp, "TMP": tmp,
        "REPORT_CHUNKS": json.dumps(["ACCEPT\nReport findings."]),
    }


def check_disabled_advisor(args):
    """`codex-advisor` is off, as a -c pair that leaves the tail of the command line in place."""
    at = args.index("plugins.codex-advisor@codex-advisor.enabled=false")
    assert args[at - 1] == "-c", args
    assert args[at + 1:] == (args[-2:] if "resume" in args else []), args


def check_routing(invoke, env):
    model = "gpt-6.3-astra"
    other = "provider/v2:new_model-1.0"
    calls = Path(env["CALL_LOG"])
    spawns = Path(env["SPAWN_LOG"])
    for overrides, expected_model, effort in (
        ({}, model, "medium"), ({"model": model}, model, "medium"),
        ({"model": "astra"}, model, "medium"), ({"model": "sol"}, "gpt-6.3-sol", "high"),
        ({"model": "luna"}, "gpt-6.3-luna", "xhigh"), ({"model": "gpt-9.1-sol"}, "gpt-9.1-sol", "high"),
        ({"model": "gpt-9.1-astra"}, "gpt-9.1-astra", "medium"),
        ({"model": other}, other, None), ({"model": other, "effort": "low"}, other, "low"),
        ({"effort": "high"}, model, "high"), ({"model": model, "effort": "new_tier-2"}, model, "new_tier-2"),
        ({"service_tier": "future"}, model, "medium"),
    ):
        receipt = invoke(overrides)
        assert isinstance(receipt, dict) and receipt["error_class"] == "complete", receipt
        assert receipt["receipt_version"] == 1 and not REMOVED.intersection(receipt)
        assert (receipt["model_requested"], receipt["model_used"], receipt["effort"]) == (
            overrides.get("model", "astra"), expected_model, effort), receipt
        args = json.loads(calls.read_text().splitlines()[-1])
        assert args[args.index("--model") + 1] == expected_model, args
        assert not any(a.startswith("model_reasoning_effort=") for a in args), args
        if effort is None:
            assert "--effort" not in args, args
        else:
            assert args[args.index("--effort") + 1] == effort, args
        check_disabled_advisor(args)
        if "service_tier" in overrides:
            assert "service_tier=future" in args
        calls.unlink()
        spawns.unlink()

    for key in REMOVED:
        error = invoke({key: "old"})
        assert "unknown" in error.lower() and "Remove unsupported" in error and key.replace("_", "-") in error.replace("_", "-"), error
    for key in ("model", "effort", "service_tier"):
        for value in ("", " ", "abc\ndef", "abc\rdef", None, 7):
            error = invoke({key: value})
            assert key in error, (key, value, error)
    assert not spawns.exists() and not calls.exists()
    assert not list(Path(env["TMPDIR"]).glob("gemini-advisor-diff-*.diff"))


def case_runner_routing():
    with tempfile.TemporaryDirectory() as tmp:
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd, bin_dir, env = routing_fixture(tmp)

        def invoke(overrides):
            result, receipt = run_runner(runner, cwd, base_spec(scene="review", **overrides), bin_dir, env)
            if result.returncode:
                assert receipt["error_class"] == "spec_invalid", receipt
                return receipt["reason"]
            return receipt

        check_routing(invoke, env)


def case_route_validation():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_report_cli(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        call_log = Path(tmp) / "calls"
        env = {
            "CALL_LOG": str(call_log),
            "PROMPT_LOG": str(Path(tmp) / "prompt"),
            "REPORT_CHUNKS": json.dumps(["ACCEPT\nReport findings."]),
        }
        spec = base_spec()
        missing_scene = dict(spec)
        del missing_scene["scene"]
        invalid = [
            ("removed scene", dict(spec, scene="check"), "plan, work, review"),
            ("missing scene", missing_scene, "scene"),
            ("unknown scene", dict(spec, scene="unknown"), "scene"),
            ("work with report mode", dict(spec, scene="work", mode="report"), "requires mode implement"),
            ("review with implement mode", dict(spec, scene="review", mode="implement", verification=["true"]), "requires mode report"),
        ]
        profile = runner.parent.parent / "skills" / "orchestration" / "routing-profile.md"
        for label, candidate, message in invalid:
            result, receipt = run_runner(runner, cwd, candidate, bin_dir, env)
            assert result.returncode != 0 and receipt["error_class"] == "spec_invalid", (label, receipt)
            assert message in result.stderr, (label, result.stderr)
            assert receipt["lane_finished_at"] is None, (label, receipt)
            assert not call_log.exists(), label + " spawned CLI"

        for scene_name, mode_name in (("plan", "report"), ("work", "implement"), ("review", "report")):
            legal = base_spec(
                scene=scene_name,
                mode=mode_name,
                verification=["sleep 2"] if scene_name == "work" else [],
            )
            result, receipt = run_runner(runner, cwd, legal, bin_dir, env)
            assert result.returncode == 0 and receipt["error_class"] == "complete", (scene_name, result.stderr, receipt)
            assert (receipt["scene"], receipt["mode"]) == (scene_name, mode_name)
            assert (receipt["model_used"], receipt["effort"]) == ("gpt-6.3-astra", "medium")
            if scene_name == "work":
                lane = datetime.fromisoformat(receipt["lane_finished_at"])
                finished = datetime.fromisoformat(receipt["finished_at"])
                assert (finished - lane).total_seconds() >= 2, receipt

        profile.unlink()
        result, receipt = run_runner(runner, cwd, base_spec(effort="xhigh"), bin_dir, env)
        assert result.returncode == 0 and receipt["effort"] == "xhigh", receipt
        call_log.unlink()
        result, receipt = run_runner(runner, cwd, base_spec(force=True), bin_dir,
                                     {**env, "GEMINI_ADVISOR_LANE_ACTIVE": "1"}, extra_args=["--force"])
        assert result.returncode and "GEMINI_ADVISOR_LANE_ACTIVE" in receipt["reason"] and not call_log.exists()
        print("ASSERT routes: three scenes, independent defaults, recursion rejected before spawn")


def case_mode_validation():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_report_cli(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        call_log = Path(tmp) / "calls"
        invalid_specs = [
            base_spec(mode=mode) for mode in ("", "REPORT", "other", None, 7, True, [], {})
        ] + [
            base_spec(mode="report", **fields)
            for fields in ({"files": None}, {"verification": None}, {"verification": [""]},
                           {"interfaces": [" "]}, {"constraints": [1]}, {"effort": "bad\0value"})
        ]
        for spec in invalid_specs:
            result, receipt = run_runner(
                runner, cwd, spec, bin_dir, {"CALL_LOG": str(call_log)},
            )
            assert result.returncode != 0 and receipt["error_class"] == "spec_invalid", receipt
            assert not call_log.exists(), "invalid mode/spec spawned CLI"
            assert receipt["scene"] == spec["scene"]
            assert receipt["mode"] == (spec["mode"] if isinstance(spec.get("mode"), str) else None), receipt
            assert all(receipt[key] is None for key in ("model", "model_requested", "model_used", "effort")), receipt
    print("ASSERT mode validation: invalid=spawn-free")


def case_report_and_implement_modes():
    scenarios = [
        ("report", [], 0, False, False, "complete"),
        ("report", ["scope.txt"], 0, False, False, "complete"),
        ("report", [], 0, True, False, "complete"),
        ("report", [], 0, False, True, "complete"),
        ("report", ["scope.txt"], 0, False, False, "unexpected_diff"),
        ("report", [], 1, False, False, "complete"),
        ("report", [], 0, False, False, "verification_failed"),
        ("report", ["changed"], 0, False, False, "verification_diff"),
        ("implement", [], 0, False, False, "complete"),
        (None, [], 0, False, False, "complete"),
        ("implement", ["owned.txt"], 0, False, False, "no_diff"),
        (None, ["owned.txt"], 0, False, False, "no_diff"),
    ]
    for mode, files, git_exit, resume, pre_session_failure, expected in scenarios:
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            fake_report_cli(bin_dir)
            fake_git(bin_dir, git_exit)
            runner = copy_runner(tmp, "run-codex.mjs")
            cwd = Path(tmp) / "work"
            cwd.mkdir()
            call_log, prompt_log = Path(tmp) / "calls", Path(tmp) / "prompt"
            spec = base_spec(files=files)
            if mode is not None:
                spec["mode"] = mode
                spec["scene"] = "plan" if mode == "report" else "work"
            if mode == "report":
                spec["verification"] = []
            if expected == "verification_failed":
                spec["verification"] = ["false"]
                expected = "complete"
            elif expected == "verification_diff":
                spec["verification"] = ["echo changed > changed"]
                expected = "complete"
            if resume:
                spec["resume_session_id"] = "resume-123"
                seed_prior_receipt(cwd, "resume-123")
            if pre_session_failure:
                expected = "codex_failed"
            result, receipt = run_runner(
                runner, cwd, spec, bin_dir,
                {"CALL_LOG": str(call_log), "PROMPT_LOG": str(prompt_log),
                 "WRITE_FILE": "scope.txt" if files == ["scope.txt"] and expected == "unexpected_diff" else "",
                 "REPORT_PRE_SESSION_FAILURE": "1" if pre_session_failure else ""},
                pending=True,
            )
            assert receipt["error_class"] == expected, receipt
            assert (result.returncode == 0) == (expected == "complete"), result.stderr
            assert receipt["mode"] == (mode or "implement")
            assert receipt["report"] == (
                "" if pre_session_failure else
                "Report findings." if mode == "report" else None
            )
            assert receipt["codex_final_message"] == (
                None if pre_session_failure else "Report findings."
            )
            assert (cwd / ".gemini-advisor" / "pending" / "job.json").exists() == (expected != "complete")
            receipt_path = cwd / ".gemini-advisor" / "receipts" / (receipt["spec_hash"] + ".json")
            assert json.loads(receipt_path.read_text()) == receipt
            calls = [json.loads(line) for line in call_log.read_text().splitlines()]
            attempts = calls[1:]
            assert len(attempts) == 1, calls
            if pre_session_failure:
                assert receipt["model_requested"] == "astra"
                assert receipt["model_used"] == "gpt-6.3-astra"
                assert receipt["fallback_reason"] is None
                assert not prompt_log.exists()
                continue
            prompt = prompt_log.read_text()
            assert "Files defines the read scope" not in prompt
            assert "WORKER REPORT" not in prompt
            if mode == "report":
                assert prompt.startswith("[车道] exercise the runner con…\n\nSTUB REPORT PREAMBLE\n\n")
                assert "STUB LANE PREAMBLE" not in prompt
            else:
                assert prompt.startswith("[车道] exercise the runner con…\n\nSTUB LANE PREAMBLE\n\n")
                assert "STUB REPORT PREAMBLE" not in prompt
            for args in attempts:
                if mode == "report":
                    assert args.count("--sandbox") == 1
                    assert args[args.index("--sandbox") + 1] == "read-only"
                    assert "--dangerously-bypass-approvals-and-sandbox" not in args
                    if resume:
                        assert args.index("--sandbox") < args.index("resume")
                else:
                    assert args[args.index("--sandbox") + 1] == (
                        "danger-full-access" if os.name == "nt" else "workspace-write"
                    )
    print("ASSERT report & implement: readonly argv, text, clean/dirty, empty scope/checks, resume, pre-session failure, pending")


def case_runner_owns_verification_list():
    new_sentence = (
        "The runner runs these commands itself after you exit and records their "
        "exit codes and output in the receipt; that run is the receipt's evidence, "
        "and a non-zero exit is your failure. Before you exit, run once each listed "
        "command you have not seen pass since your last relevant edit; fix a failure "
        "inside your scope, and report under GAPS a failure that a reserved operation "
        "or the environment blocks."
    )
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_report_cli(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        prompt_log = Path(tmp) / "prompt"
        counter = Path(tmp) / "verify-count"
        spec = base_spec(verification=["echo ran >> %s" % counter])
        result, receipt = run_runner(
            runner, cwd, spec, bin_dir,
            {"CALL_LOG": str(Path(tmp) / "calls"), "PROMPT_LOG": str(prompt_log)},
        )
        assert result.returncode == 0, result.stderr
        assert receipt["error_class"] == "complete", receipt
        prompt = prompt_log.read_text()
        assert f"# Verification\n\n```bash\necho ran >> {counter}\n```" in prompt
        assert new_sentence in prompt
        assert counter.read_text().splitlines() == ["ran"]

    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_report_cli(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        prompt_log = Path(tmp) / "prompt"
        spec = base_spec(mode="report", verification=[])
        result, receipt = run_runner(
            runner, cwd, spec, bin_dir,
            {"CALL_LOG": str(Path(tmp) / "calls"), "PROMPT_LOG": str(prompt_log)},
        )
        assert result.returncode == 0, result.stderr
        assert receipt["error_class"] == "complete", receipt
        prompt = prompt_log.read_text()
        assert "# Verification" not in prompt
        assert "```bash\n\n```" not in prompt
        assert new_sentence not in prompt
        for scene in ("plan", "review", "work"):
            spec = base_spec(scene=scene, verification="echo ran > sentinel", interfaces=["a", "b"], constraints=["c"])
            result, receipt = run_runner(runner, cwd, spec, bin_dir,
                                         {"CALL_LOG": str(Path(tmp) / "calls"), "PROMPT_LOG": str(prompt_log)})
            assert result.returncode == 0 and (cwd / "sentinel").exists() == (scene == "work"), receipt
            assert receipt["ignored_verification_count"] == int(scene != "work")
            assert ("# Verification" in prompt_log.read_text()) == (scene == "work")
            assert ("sentinel" in prompt_log.read_text()) == (scene == "work")
            if scene != "work":
                assert "did not run 1" in result.stderr and not receipt["verification"]
    print("ASSERT runner owns verification: section and sentence iff non-empty; list runs once")


def case_verification_output_log():
    marker = "FULL-OUTPUT-MARKER"
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_report_cli(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        receipts = cwd / ".gemini-advisor" / "receipts"
        receipts.mkdir(parents=True)
        env = {"CALL_LOG": str(Path(tmp) / "calls"), "PROMPT_LOG": str(Path(tmp) / "prompt")}

        spec = base_spec(verification=[
            "echo %s; printf '%%03000d\\n' 0; exit 3" % marker,
            "echo second",
        ])
        spec_hash = hashlib.sha256(json.dumps(spec).encode("utf-8")).hexdigest()
        logs = [".gemini-advisor/receipts/%s.verification-%d.log" % (spec_hash, n) for n in (1, 2)]
        (cwd / logs[1]).write_text("STALE\n", encoding="utf-8")
        result, receipt = run_runner(runner, cwd, spec, bin_dir, env)
        assert receipt["error_class"] == "verification_failed", (receipt, result.stderr)
        assert ".verification-1.log" in receipt["next_action"] and "<hash>" not in receipt["next_action"], receipt
        assert "rework ticket" not in receipt["next_action"], receipt
        first, second = receipt["verification"]
        assert first["exit_code"] == 3, first
        assert marker not in first["output_tail"], first
        assert [first["output_log"], second["output_log"]] == logs, receipt
        full = (cwd / logs[0]).read_text(encoding="utf-8")
        assert full.startswith(marker + "\n") and full.endswith(first["output_tail"]), full[:80]
        assert (cwd / logs[1]).read_text(encoding="utf-8") == "second\n"

        spec = base_spec(verification=["echo kept"])
        spec_hash = hashlib.sha256(json.dumps(spec).encode("utf-8")).hexdigest()
        (receipts / ("%s.verification-1.log" % spec_hash)).mkdir()
        result, receipt = run_runner(runner, cwd, spec, bin_dir, env)
        assert receipt["error_class"] == "complete", (receipt, result.stderr)
        assert receipt["verification"] == [
            {"command": "echo kept", "exit_code": 0, "output_tail": "kept\n", "output_log": None},
        ], receipt
        assert "could not write verification log" in result.stderr, result.stderr
    print("ASSERT verification output log: streams full output to numbered logs; unwritable log is null")


def case_empty_report():
    for chunks in ([], [""], [" \t\n"], [" Findings. \n"]):
        for mode in ("report", "implement", None):
            for dirty in (False, True):
                with tempfile.TemporaryDirectory() as tmp:
                    bin_dir = Path(tmp) / "bin"
                    bin_dir.mkdir()
                    fake_report_cli(bin_dir)
                    fake_git(bin_dir)
                    runner = copy_runner(tmp, "run-codex.mjs")
                    cwd = Path(tmp) / "work"
                    cwd.mkdir()
                    if dirty:
                        (cwd / "scope.txt").write_text("existing")
                    spec = base_spec()
                    if mode is not None:
                        spec["mode"] = mode
                        spec["scene"] = "plan" if mode == "report" else "work"
                    result, receipt = run_runner(
                        runner, cwd, spec, bin_dir,
                        {"CALL_LOG": str(Path(tmp) / "calls"),
                         "PROMPT_LOG": str(Path(tmp) / "prompt"),
                         "REPORT_CHUNKS": json.dumps(chunks)},
                        pending=True,
                    )
                    text = "".join(chunks)
                    expected = "complete"
                    if mode == "report":
                        expected = "complete" if text.strip() else "empty_report"
                    assert receipt["error_class"] == expected, receipt
                    assert receipt["dirty_baseline"] is None
                    assert receipt["report"] == (text if mode == "report" else None), receipt
                    assert (result.returncode == 0) == (expected == "complete"), result.stderr
                    pending_path = cwd / ".gemini-advisor" / "pending" / "job.json"
                    assert pending_path.exists() == (expected != "complete")
                    receipt_path = cwd / ".gemini-advisor" / "receipts" / (receipt["spec_hash"] + ".json")
                    assert json.loads(receipt_path.read_text()) == receipt
    print("ASSERT empty_report: absent/empty/whitespace rejected; unrelated files ignored")


def case_schema_defaults_and_validation():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        codex = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        cooldown_file = Path(tmp) / "home" / ".gemini-advisor" / "cooldown.json"

        _, astra = run_runner(codex, cwd, base_spec(), bin_dir)
        assert astra["error_class"] == "codex_unavailable"
        assert (astra["model_requested"], astra["model"], astra["model_used"], astra["effort"]) == (
            "astra", None, None, "medium",
        )

        for model, effort in (("gpt-6.2-astra", "medium"), ("gpt-9-astra", "medium"), ("gpt-6.1-sol", "high"),
                              ("gpt-9.1-luna", "xhigh"), ("gpt-6.1-terra", "high")):
            cooldown_file.unlink(missing_ok=True)
            result, receipt = run_runner(codex, cwd, base_spec(model=model), bin_dir)
            assert receipt["error_class"] == "codex_unavailable" and receipt["effort"] == effort, receipt
            assert receipt["model_used"] == model and "Unknown model" not in result.stderr
        cooldown_file.unlink(missing_ok=True)
        fake_codex(bin_dir)
        call_log = Path(tmp) / "calls"
        cli_env = {"CALL_LOG": str(call_log), "PROMPT_LOG": str(Path(tmp) / "prompt")}
        _, unknown = run_runner(codex, cwd, base_spec(surprise=True, files=["scope/"]), bin_dir)
        assert unknown["error_class"] == "spec_invalid"
        assert unknown["spec_files"] == ["scope/"]
        _, receipt = run_runner(codex, cwd, {"scene": "work", "objective": "Do work"}, bin_dir, cli_env)
        assert receipt["error_class"] == "complete" and receipt["verification"] == [], receipt
        call_log.unlink()

        for spec, args, reason in (
            (base_spec(), ["--main-session-id", "old"], "unknown argument: --main-session-id"),
            (base_spec(main_session_id="old"), [], "unknown top-level key(s): main_session_id"),
        ):
            result, receipt = run_runner(codex, cwd, spec, bin_dir, cli_env, extra_args=args)
            assert result.returncode == 1 and receipt["error_class"] == "spec_invalid", receipt
            assert reason in receipt["reason"], receipt
            assert not call_log.exists()

        for bad_resume in ("", 7, []):
            _, res = run_runner(codex, cwd, base_spec(resume_session_id=bad_resume), bin_dir)
            assert res["error_class"] == "spec_invalid"

        for bad_spec in (
            base_spec(idle_timeout_sec=0),
            base_spec(idle_timeout_sec=-1),
            base_spec(timeout_sec=0),
        ):
            _, res = run_runner(codex, cwd, bad_spec, bin_dir)
            assert res["error_class"] == "spec_invalid"
        print("ASSERT schema: independent scene defaults; optional verification and known model defaults")


def case_preamble_missing_is_spawn_free():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        marker = Path(tmp) / "spawned"
        write_executable(bin_dir, "codex", "#!/bin/sh\ntouch '%s'\n" % marker)
        runner = copy_runner(tmp, "run-codex.mjs", preamble=False)
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        result, receipt = run_runner(runner, cwd, base_spec(), bin_dir)
        assert result.returncode != 0 and receipt is None
        assert "lane-preamble.md" in result.stderr
        assert not marker.exists()
        assert not (cwd / ".gemini-advisor" / "receipts").exists()

    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        marker = Path(tmp) / "spawned"
        write_executable(bin_dir, "codex", "#!/bin/sh\ntouch '%s'\n" % marker)
        runner = copy_runner(tmp, "run-codex.mjs", report_preamble=False)
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        result, receipt = run_runner(
            runner, cwd, base_spec(mode="report", verification=[]), bin_dir,
        )
        assert result.returncode != 0 and receipt is None
        assert "lane-preamble-report.md" in result.stderr
        assert not marker.exists()
        assert not (cwd / ".gemini-advisor" / "receipts").exists()

    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_report_cli(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs", report_preamble=False)
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        result, receipt = run_runner(
            runner, cwd, base_spec(), bin_dir,
            {"CALL_LOG": str(Path(tmp) / "calls"),
             "PROMPT_LOG": str(Path(tmp) / "prompt")},
        )
        assert result.returncode == 0, result.stderr
        assert receipt["error_class"] == "complete"
        assert (Path(tmp) / "prompt").read_text().startswith(
            "[车道] exercise the runner con…\n\nSTUB LANE PREAMBLE\n\n"
        )


def case_unavailable_receipt_fields():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        _, receipt = run_runner(runner, cwd, base_spec(), bin_dir)
        assert receipt["error_class"] == "codex_unavailable"
        assert receipt["model_requested"] == "astra"
        assert receipt["model_used"] is None
        assert receipt["fallback_reason"] is None
        assert receipt["resumed_from"] is None
        assert receipt["end_to_close_ms"] is None
        assert receipt["max_idle_ms"] is None


def case_no_diff_and_git_status_failed():
    for expected in ("no_diff", "git_status_failed"):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            fake_codex(bin_dir)
            runner = copy_runner(tmp, "run-codex.mjs")
            cwd = Path(tmp) / "work"
            cwd.mkdir()
            env = {
                "CALL_LOG": str(Path(tmp) / "calls"),
                "PROMPT_LOG": str(Path(tmp) / "prompt"),
            }
            if expected == "git_status_failed":
                (cwd / "owned.txt").write_text("locked")
                (cwd / "owned.txt").chmod(0)
            _, receipt = run_runner(
                runner,
                cwd,
                base_spec(files=["owned.txt"]),
                bin_dir,
                env,
                pending=True,
            )
            assert receipt["error_class"] == expected
            assert (cwd / ".gemini-advisor/pending/job.json").exists()
            assert "delete" not in receipt["next_action"]
            if expected == "no_diff":
                assert isinstance(receipt["end_to_close_ms"], int)
                assert (cwd / ".gemini-advisor" / "pending" / "job.json").is_file()
                print("ASSERT no_diff: pending_spec=preserved")


def case_resume_invocations_and_preamble():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        call_log = Path(tmp) / "calls"
        prompt_log = Path(tmp) / "prompt"
        env = {"CALL_LOG": str(call_log), "PROMPT_LOG": str(prompt_log)}
        seed_prior_receipt(cwd, "resume-123")
        _, receipt = run_runner(
            runner,
            cwd,
            base_spec(resume_session_id="resume-123"),
            bin_dir,
            env,
        )
        calls = [json.loads(line) for line in call_log.read_text().splitlines()]
        execution = calls[-1]
        assert receipt["error_class"] == "complete"
        assert receipt["codex_session_id"] == "resume-123"
        assert receipt["resumed_from"] == "resume-123"
        assert execution[:2] == ["exec", "resume"]
        assert "resume-123" in execution
        assert "--sandbox" not in execution and "--cd" not in execution
        assert execution[-2:] == ["resume-123", "-"]
        check_disabled_advisor(execution)
        assert prompt_log.read_text().startswith("[车道] exercise the runner con…\n\nSTUB LANE PREAMBLE\n\n")
        print("ASSERT resume: argv_id=resume-123 receipt_id=resume-123")


def case_codex_profile():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_report_cli(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        call_log = Path(tmp) / "calls"
        env = {"CALL_LOG": str(call_log), "PROMPT_LOG": str(Path(tmp) / "prompt")}
        for mode in ("implement", "report"):
            for resume in (False, True):
                for profile in (None, "official"):
                    spec = base_spec(mode=mode, model="gpt-6.3-astra")
                    if mode == "report":
                        spec["verification"] = []
                    if resume:
                        spec["resume_session_id"] = "resume-123"
                        seed_prior_receipt(cwd, "resume-123")
                    if profile is not None:
                        spec["profile"] = profile
                    call_log.unlink(missing_ok=True)
                    _, receipt = run_runner(runner, cwd, spec, bin_dir, env)
                    assert receipt["error_class"] == "complete", receipt
                    assert receipt["profile"] == profile
                    args = [json.loads(line) for line in call_log.read_text().splitlines()][-1]
                    if profile is None:
                        assert "--profile" not in args, args
                        continue
                    assert args[:3] == ["exec", "--profile", "official"], args
                    if resume:
                        assert args.index("--profile") < args.index("resume")
        for invalid in ("", 7, []):
            call_log.unlink(missing_ok=True)
            _, receipt = run_runner(runner, cwd, base_spec(profile=invalid), bin_dir, env)
            assert receipt["error_class"] == "spec_invalid", receipt
            assert not call_log.exists(), "profile=%r spawned codex" % (invalid,)
    print("ASSERT profile: omitted=no_flag set=exec_--profile_before_resume invalid=spec_invalid")


def case_codex_no_model_switch():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        call_log = Path(tmp) / "calls"
        _, receipt = run_runner(
            runner,
            cwd,
            base_spec(),
            bin_dir,
            {
                "CALL_LOG": str(call_log),
                "PROMPT_LOG": str(Path(tmp) / "prompt"),
                "CODEX_MODE": "fail_before_session",
            },
        )
        calls = [json.loads(line) for line in call_log.read_text().splitlines()]
        attempts = [args for args in calls if args != ["--version"]]
        assert len(attempts) == 1
        assert receipt["model_requested"] == "astra"
        assert receipt["model_used"] == "gpt-6.3-astra"
        assert receipt["model"] == "gpt-6.3-astra"
        assert receipt["effort"] == "medium"
        assert receipt["fallback_reason"] is None
        assert receipt["error_class"] == "codex_failed"
        assert attempts[0][attempts[0].index("--effort") + 1] == "medium"
        print("ASSERT no fallback: error=codex_failed model_used=gpt-6.3-astra fallback_reason=null")


def run_codex_mode(tmp, spec, mode):
    bin_dir = Path(tmp) / "bin"
    bin_dir.mkdir()
    fake_codex(bin_dir)
    fake_git(bin_dir)
    runner = copy_runner(tmp, "run-codex.mjs")
    cwd = Path(tmp) / "work"
    cwd.mkdir()
    call_log = Path(tmp) / "calls"
    _, receipt = run_runner(
        runner,
        cwd,
        spec,
        bin_dir,
        {
            "CALL_LOG": str(call_log),
            "PROMPT_LOG": str(Path(tmp) / "prompt"),
            "CODEX_MODE": mode,
        },
    )
    calls = [json.loads(line) for line in call_log.read_text().splitlines()]
    attempts = [args for args in calls if args != ["--version"]]
    return receipt, attempts


def case_codex_no_model_switch_boundaries():
    with tempfile.TemporaryDirectory() as tmp:
        receipt, attempts = run_codex_mode(
            tmp, base_spec(model="future-model", effort="ultra"), "fail_before_session",
        )
        assert len(attempts) == 1 and "future-model" in attempts[0] and attempts[0][attempts[0].index("--effort") + 1] == "ultra"
        assert receipt["error_class"] == "codex_failed" and receipt["fallback_reason"] is None, receipt

    with tempfile.TemporaryDirectory() as tmp:
        receipt, attempts = run_codex_mode(tmp, base_spec(model="gpt-6.3-astra"), "fail_before_session")
        assert len(attempts) == 1
        assert receipt["model_requested"] == "gpt-6.3-astra"
        assert receipt["model_used"] == "gpt-6.3-astra"
        assert receipt["effort"] == "medium"
        assert receipt["fallback_reason"] is None
        assert attempts[0][attempts[0].index("--effort") + 1] == "medium"

    with tempfile.TemporaryDirectory() as tmp:
        receipt, attempts = run_codex_mode(
            tmp,
            base_spec(model="gpt-6.3-astra", effort="high"),
            "fail_before_session",
        )
        assert len(attempts) == 1
        assert receipt["model_requested"] == "gpt-6.3-astra"
        assert receipt["model_used"] == "gpt-6.3-astra"
        assert receipt["effort"] == "high"
        assert "escalated" not in receipt
        assert receipt["fallback_reason"] is None
        assert attempts[0][attempts[0].index("--effort") + 1] == "high"

    with tempfile.TemporaryDirectory() as tmp:
        receipt, attempts = run_codex_mode(tmp, base_spec(), "fail_after_session")
        assert len(attempts) == 1
        assert receipt["codex_session_id"] == "fresh-session"
        assert receipt["fallback_reason"] is None

    with tempfile.TemporaryDirectory() as tmp:
        receipt, attempts = run_codex_mode(tmp, base_spec(), "no_events")
        assert len(attempts) == 1
        assert receipt["model_requested"] == "astra"
        assert receipt["model_used"] == "gpt-6.3-astra"
        assert receipt["fallback_reason"] is None
        assert receipt["error_class"] == "preparation_stalled"
        print("ASSERT no fallback boundaries: default=1 escalated=1 session_established=1 preparation_stalled=1")


def fake_stream(directory):
    write_executable(
        directory,
        "codex",
        """#!/usr/bin/env python3
import json, os, subprocess, sys, time
from pathlib import Path
args = sys.argv[1:]
if args == ["--version"]:
    raise SystemExit(0)
sys.stdin.read()
mode = os.environ["STREAM_MODE"]
session = {"type": "thread.started", "thread_id": "stream-session"}
terminal = {"type": "turn.completed"}
if mode == "no_events":
    print("not json", flush=True)
    time.sleep(0.1)
    raise SystemExit(1)
if mode.startswith("interrupt"):
    descendant = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    if mode != "interrupt_no_events":
        print(json.dumps(session), flush=True)
    Path(os.environ["READY"]).write_text(json.dumps([os.getpid(), descendant.pid]))
    time.sleep(60)
    raise SystemExit(0)
time.sleep(0.5 if mode == "initial_gap" else 0.1)
print(json.dumps(session), flush=True)
for delay in ([0.02, 0.02] if mode == "initial_gap" else [0.2, 0.5]):
    time.sleep(delay)
    print(json.dumps({"type": "progress"}), flush=True)
time.sleep(0.2)
print(json.dumps(terminal), flush=True)
time.sleep(0.9)
""",
    )


def case_idle_diagnostic():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_stream(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        for mode in ("initial_gap", "event_gap", "no_events"):
            result, receipt = run_runner(
                runner, cwd,
                base_spec(model="gpt-6.3-astra", effort="high"),
                bin_dir, {"STREAM_MODE": mode},
            )
            assert receipt["receipt_version"] == 1
            if mode == "no_events":
                assert receipt["max_idle_ms"] is None
                assert result.returncode != 0
            else:
                assert result.returncode == 0
                assert receipt["error_class"] == "complete"
                assert type(receipt["max_idle_ms"]) is int
                assert 450 <= receipt["max_idle_ms"] < 800, receipt
                assert receipt["end_to_close_ms"] >= 850, receipt
            print("ASSERT idle: mode=%s max_idle_ms=%s" % (mode, receipt["max_idle_ms"]))


def process_is_running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    status = Path("/proc/%d/stat" % pid)
    if status.exists():
        try:
            return status.read_text().rsplit(")", 1)[1].split()[0] != "Z"
        except FileNotFoundError:
            return False
    return True


def case_interrupted_receipt_and_process_tree():
    for signum in (signal.SIGTERM, signal.SIGINT):
        for mode in ("interrupt", "interrupt_no_events", "interrupt_resume"):
            with tempfile.TemporaryDirectory() as tmp:
                bin_dir = Path(tmp) / "bin"
                bin_dir.mkdir()
                fake_stream(bin_dir)
                fake_git(bin_dir)
                runner = copy_runner(tmp, "run-codex.mjs")
                cwd = Path(tmp) / "work"
                cwd.mkdir()
                ready = Path(tmp) / "ready"
                marker = cwd / "verified"
                spec = base_spec(verification=["echo ran > verified"])
                if mode == "interrupt_resume":
                    spec["resume_session_id"] = "resume-123"
                    seed_prior_receipt(cwd, "resume-123")
                spec_path = cwd / ".gemini-advisor" / "pending" / "job.json"
                spec_path.parent.mkdir(parents=True)
                raw = json.dumps(spec).encode()
                spec_path.write_bytes(raw)
                home_dir = Path(tmp) / "home"
                home_dir.mkdir(parents=True, exist_ok=True)
                env = runner_env()
                env.update({
                    "PATH": os.pathsep.join((str(bin_dir), str(Path(sys.executable).parent))),
                    "HOME": str(home_dir),
                    "USERPROFILE": str(home_dir),
                    "STREAM_MODE": mode,
                    "READY": str(ready),
                })
                process = subprocess.Popen(
                    [NODE, str(runner), "--spec", str(spec_path), "--cwd", str(cwd)],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                    env=env, start_new_session=True,
                )
                pids = []
                try:
                    deadline = time.monotonic() + 5
                    while not ready.exists() and time.monotonic() < deadline:
                        assert process.poll() is None, "runner exited before ready"
                        time.sleep(0.01)
                    assert ready.exists(), "CLI did not become ready"
                    time.sleep(0.15)
                    pids = json.loads(ready.read_text())
                    os.killpg(process.pid, signum)
                    stdout, stderr = process.communicate(timeout=5)
                    assert process.returncode != 0, stderr
                    receipt = json.loads(stdout)
                    receipt_path = cwd / ".gemini-advisor" / "receipts" / (
                        hashlib.sha256(raw).hexdigest() + ".json"
                    )
                    assert json.loads(receipt_path.read_text()) == receipt
                    assert receipt["error_class"] == "interrupted", receipt
                    assert receipt["verification"] == []
                    assert not marker.exists()
                    assert spec_path.read_bytes() == raw
                    assert receipt["fallback_reason"] is None
                    session = receipt["codex_session_id"]
                    if mode == "interrupt_resume":
                        assert session == "resume-123"
                    elif mode == "interrupt":
                        assert session == "stream-session"
                    else:
                        assert session is None
                    if mode == "interrupt_no_events":
                        assert receipt["max_idle_ms"] is None
                    else:
                        assert type(receipt["max_idle_ms"]) is int
                    deadline = time.monotonic() + 2
                    while any(process_is_running(pid) for pid in pids) and time.monotonic() < deadline:
                        time.sleep(0.01)
                    assert not any(process_is_running(pid) for pid in pids), pids
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.communicate(timeout=5)
                    for pid in pids:
                        if process_is_running(pid):
                            os.kill(pid, signal.SIGKILL)
                print("ASSERT interrupted: signal=%s mode=%s tree=dead receipt=disk" % (
                    signum.name, mode,
                ))


def fake_deadline(directory):
    write_executable(
        directory,
        "codex",
        """#!/usr/bin/env python3
import json, os, sys, time
args = sys.argv[1:]
if args == ["--version"]:
    raise SystemExit(0)
sys.stdin.read()
first = {"type": "thread.started", "thread_id": "stream-session"}
progress = {"type": "progress"}
terminal = {"type": "turn.completed"}
mode = os.environ["DEADLINE_MODE"]
interval = float(os.environ.get("DEADLINE_INTERVAL", "0.08"))
count = int(os.environ.get("DEADLINE_COUNT", "12"))
hang = float(os.environ.get("DEADLINE_HANG", "60"))

def emit(payload):
    print(json.dumps(payload), flush=True)

if mode == "no_events":
    time.sleep(hang)
    raise SystemExit(0)
emit(first)
if mode == "silence_after":
    emit(progress)
    time.sleep(hang)
    raise SystemExit(0)
if mode == "forever":
    while True:
        time.sleep(interval)
        emit(progress)
for _ in range(count):
    time.sleep(interval)
    emit(progress)
emit(terminal)
""",
    )


def run_deadline(spec, env_extra, *, pending=True, timeout=8, dirty=False):
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_deadline(bin_dir)
        if dirty:
            write_executable(bin_dir, "git", "#!/bin/sh\necho '?? owned.txt'\nexit 0\n")
        else:
            fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        if spec.get("resume_session_id"):
            seed_prior_receipt(cwd, spec["resume_session_id"])
        started = time.monotonic()
        result, receipt = run_runner(
            runner, cwd, spec, bin_dir, env_extra, pending=pending, timeout=timeout,
        )
        elapsed = time.monotonic() - started
        pending_kept = (cwd / ".gemini-advisor" / "pending" / "job.json").is_file()
        verified = (cwd / "verified").exists()
        return result, receipt, elapsed, pending_kept, verified


def case_idle_and_wall_deadlines():
    idle = 0.5
    spec_model = {"model": "gpt-6.3-astra", "effort": "high"}
    live_env = {
        "DEADLINE_MODE": "live",
        "DEADLINE_INTERVAL": "0.08",
        "DEADLINE_COUNT": "12",
    }

    result, receipt, elapsed, pending_kept, _ = run_deadline(
        base_spec(idle_timeout_sec=idle, **spec_model),
        live_env,
    )
    assert result.returncode == 0, result.stderr
    assert receipt["error_class"] == "complete", receipt
    assert receipt["idle_timeout_sec"] == idle
    assert receipt["timeout_sec"] is None
    assert elapsed > idle
    assert not pending_kept
    print("ASSERT live-past-idle: elapsed=%.2f complete" % elapsed)

    result, receipt, elapsed, pending_kept, verified = run_deadline(
        base_spec(idle_timeout_sec=idle, verification=["echo ran > verified"], **spec_model),
        {"DEADLINE_MODE": "silence_after", "DEADLINE_HANG": "60"},
    )
    assert result.returncode != 0, result.stderr
    assert receipt["error_class"] == "idle_timeout", receipt
    assert receipt["verification"] == []
    assert receipt["idle_timeout_sec"] == idle
    assert receipt["timeout_sec"] is None
    assert pending_kept
    assert not verified
    assert elapsed < 4, elapsed
    print("ASSERT idle-kill: elapsed=%.2f idle_timeout pending=kept" % elapsed)

    result, receipt, elapsed, pending_kept, verified = run_deadline(
        base_spec(idle_timeout_sec=5, timeout_sec=idle, verification=["echo ran > verified"], **spec_model),
        {"DEADLINE_MODE": "forever", "DEADLINE_INTERVAL": "0.08"},
    )
    assert result.returncode != 0, result.stderr
    assert receipt["error_class"] == "timeout", receipt
    assert receipt["verification"] == []
    assert receipt["timeout_sec"] == idle
    assert receipt["idle_timeout_sec"] == 5
    assert pending_kept
    assert not verified
    assert elapsed < 4, elapsed
    print("ASSERT wall-timeout: elapsed=%.2f timeout pending=kept" % elapsed)

    result, receipt, elapsed, pending_kept, _ = run_deadline(
        base_spec(idle_timeout_sec=idle, **spec_model),
        live_env,
    )
    assert result.returncode == 0, result.stderr
    assert receipt["error_class"] == "complete", receipt
    assert "timeout_sec" in receipt and receipt["timeout_sec"] is None
    assert elapsed > idle
    assert not pending_kept
    print("ASSERT no-wall-default: elapsed=%.2f timeout_sec=null" % elapsed)

    result, receipt, elapsed, pending_kept, verified = run_deadline(
        base_spec(idle_timeout_sec=idle, resume_session_id="resume-123", verification=["echo ran > verified"], **spec_model),
        {"DEADLINE_MODE": "no_events", "DEADLINE_HANG": "60"},
    )
    assert result.returncode != 0, result.stderr
    assert receipt["error_class"] == "idle_timeout", receipt
    assert receipt["error_class"] != "preparation_stalled"
    assert receipt["verification"] == []
    assert pending_kept
    assert not verified
    assert elapsed < 4, elapsed
    print("ASSERT resume-first-event: elapsed=%.2f idle_timeout" % elapsed)

    result, receipt, elapsed, pending_kept, verified = run_deadline(
        base_spec(idle_timeout_sec=idle, verification=["echo ran > verified"], **spec_model),
        {"DEADLINE_MODE": "no_events", "DEADLINE_HANG": "1.2"},
    )
    assert result.returncode != 0, result.stderr
    assert receipt["error_class"] == "preparation_stalled", receipt
    assert receipt["verification"] == []
    assert pending_kept
    assert not verified
    assert elapsed < 5, elapsed
    print("ASSERT non-resume-silent: elapsed=%.2f preparation_stalled" % elapsed)

    result, receipt, elapsed, pending_kept, verified = run_deadline(
        base_spec(idle_timeout_sec=5, resume_session_id="resume-123", files=["owned.txt"], verification=["echo ran > verified"], **spec_model),
        {"DEADLINE_MODE": "no_events", "DEADLINE_HANG": "0.05"},
        dirty=True,
    )
    assert result.returncode != 0, result.stderr
    assert receipt["error_class"] == "preparation_stalled", receipt
    assert receipt["verification"] == []
    assert pending_kept
    assert not verified
    assert elapsed < 2, elapsed
    print("ASSERT resume-silent-exit: elapsed=%.2f preparation_stalled" % elapsed)


def case_scoped_digests():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_report_cli(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        env = {"CALL_LOG": str(Path(tmp) / "calls"), "PROMPT_LOG": str(Path(tmp) / "prompt")}
        (cwd / "owned").write_text("existing")
        (cwd / "deleted").write_text("old")
        pending = cwd / ".gemini-advisor/pending/job.json"
        spec = base_spec(files=["owned", "new", "deleted"], verification=["echo new > new && rm deleted"])
        result, receipt = run_runner(runner, cwd, spec, bin_dir, {**env, "WRITE_FILE": "owned"}, pending=True)
        assert result.returncode == 0 and receipt["error_class"] == "complete", receipt
        assert not pending.exists() and receipt["changed_files"] == ["deleted", "new", "owned"]
        assert receipt["dirty_baseline"] is None and not REMOVED.intersection(receipt)
        assert "work_snapshot" not in receipt and "coverage_snapshot" not in receipt
        report = base_spec(mode="report", files=["owned"], verification=["echo again > owned"])
        _, receipt = run_runner(runner, cwd, report, bin_dir, env)
        assert receipt["error_class"] == "complete" and receipt["changed_files"] == []
        assert (cwd / "owned").read_text() == "modified" and receipt["ignored_verification_count"] == 1
        (cwd / "owned").write_text("before report")
        _, receipt = run_runner(runner, cwd, report, bin_dir, {**env, "WRITE_FILE": "owned"})
        assert receipt["error_class"] == "unexpected_diff" and receipt["changed_files"] == ["owned"]
        assert "preserve unrelated or user edits" in receipt["next_action"], receipt
        spec = base_spec(files=["owned"], verification=["chmod 000 owned"])
        result, receipt = run_runner(runner, cwd, spec, bin_dir, env, pending=True)
        assert result.returncode and receipt["error_class"] == "git_status_failed" and pending.exists(), receipt
        spec = base_spec(mode="report")
        target = cwd / ".gemini-advisor/receipts" / (hashlib.sha256(json.dumps(spec).encode()).hexdigest() + ".json")
        target.mkdir()
        result, _ = run_runner(runner, cwd, spec, bin_dir, env, pending=True)
        assert result.returncode and "could not write receipt" in result.stderr and pending.exists(), result
    print("ASSERT scoped digests: non-Git changes, report writes, read and receipt failures")


def case_title():
    invalid_titles = (None, 7, True, [], {})
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_report_cli(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        call_log = Path(tmp) / "calls"
        prompt_log = Path(tmp) / "prompt"
        env = {"CALL_LOG": str(call_log), "PROMPT_LOG": str(prompt_log)}

        result, receipt = run_runner(runner, cwd, base_spec(title="Scout the dirty tree"), bin_dir, env)
        assert result.returncode == 0, result.stderr
        assert receipt["error_class"] == "complete", receipt
        prompt = prompt_log.read_text()
        assert prompt.startswith("[车道] Scout the dirty tree\n\nSTUB LANE PREAMBLE\n\n")
        assert prompt.splitlines()[0] == "[车道] Scout the dirty tree"
        assert prompt.splitlines()[1] == ""
        prompt_log.unlink()
        call_log.unlink()

        for title in ("检查 v1.2 — Review #3!", "😀" * 80):
            result, receipt = run_runner(runner, cwd, base_spec(title=title), bin_dir, env)
            assert result.returncode == 0, result.stderr
            assert prompt_log.read_text().splitlines()[0] == "[车道] " + title

        wrapped = "# Scene\r\n## Task Objective\r\n\r\n=== ROUND 2 ===\r\n> ### 1) [x] 修复\t  API #3\r\n## Diff"
        for objective, expected in ((wrapped, "修复 API #3"), ("😀" * 25, "😀" * 23 + "…"),
                                    ("😀" * 24, "😀" * 24),
                                    ("Independently review docs/manuals/1.2.0.html against spec", "docs/manuals/1.2.0.html…"),
                                    ("Please review login flow", "login flow"),
                                    ("Re-verify all blockers", "blockers"),
                                    ("## Task Objective\n\n## 修复登录 1.1", "修复登录 1.1"),
                                    ("## Task Objective\n\n## Collected Git Diff\npatch", "job")):
            result, receipt = run_runner(runner, cwd, base_spec(objective=objective), bin_dir, env)
            assert result.returncode == 0, result.stderr
            assert prompt_log.read_text().splitlines()[0] == "[车道] " + expected

        result, receipt = run_runner(runner, cwd, base_spec(), bin_dir, env)
        assert result.returncode == 0, result.stderr
        prompt = prompt_log.read_text()
        assert prompt.startswith("[车道] exercise the runner con…\n\nSTUB LANE PREAMBLE\n\n")
        assert "# Objective" in prompt
        assert prompt.index("STUB LANE PREAMBLE") < prompt.index("# Objective")
        prompt_log.unlink()
        if call_log.exists():
            call_log.unlink()

        for title, expected in (("  ", "exercise the runner con…"), ("  a \r\n b  ", "a b"),
                                ("a\u2028b", "a b"), ("😀" * 81, "😀" * 79 + "…")):
            result, receipt = run_runner(runner, cwd, base_spec(title=title), bin_dir, env)
            assert result.returncode == 0 and "Normalized title" in result.stderr, result
            assert prompt_log.read_text().splitlines()[0] == "[车道] " + expected
        call_log.unlink()
        for title in invalid_titles:
            result, receipt = run_runner(runner, cwd, base_spec(title=title), bin_dir, env)
            assert result.returncode != 0, title
            assert receipt["error_class"] == "spec_invalid", (title, receipt)
            assert not call_log.exists(), "invalid title spawned CLI: %r" % (title,)
    print("ASSERT title: explicit and derived Unicode titles, single-line and length limits")


def case_real_preamble_files():
    orchestration = PLUGIN_ROOT / "skills" / "orchestration"
    worker = orchestration / "lane-preamble.md"
    report = orchestration / "lane-preamble-report.md"
    worker_text = worker.read_text(encoding="utf-8")
    report_text = report.read_text(encoding="utf-8")
    assert worker.is_file() and worker_text.strip(), worker
    assert report.is_file() and report_text.strip(), report
    assert "WORKER REPORT" in worker_text
    assert "WORKER REPORT" not in report_text
    assert worker_text.startswith("**Scope.**")
    assert report_text.startswith("**Scope.**")
    assert "Posture" not in worker_text and "Posture" not in report_text
    print("ASSERT real preambles: worker has WORKER REPORT; report does not; both start **Scope.**")


def case_last_terminal_event_drives_timing():
    with tempfile.TemporaryDirectory() as tmp:
        receipt, attempts = run_codex_mode(tmp, base_spec(), "multi_terminal")
        assert len(attempts) == 1
        assert receipt["error_class"] == "complete"
        assert 0 <= receipt["end_to_close_ms"] < 80
        print("ASSERT terminal timing: last turn.completed used; end_to_close_ms=%d" % receipt["end_to_close_ms"])


def fake_marker_cli(directory):
    write_executable(
        directory,
        "codex",
        """#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
if args == ["--version"]:
    raise SystemExit(0)
with open(os.environ["CALL_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(args) + "\\n")
sys.stdin.read()
print(json.dumps({"type": "thread.started", "thread_id": "marker-session"}), flush=True)
time.sleep(0.5)
markers = {path.name: json.loads(path.read_text())
           for path in Path(os.environ["RUNNING_DIR"]).glob("*.json")}
Path(os.environ["SEEN"]).write_text(json.dumps({"ppid": os.getppid(), "markers": markers}))
print(json.dumps({"type": "turn.completed"}), flush=True)
""",
    )


def case_running_marker():
    for scenario in ("fresh_run", "duplicate", "stale_marker"):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            fake_marker_cli(bin_dir)
            fake_git(bin_dir)
            runner = copy_runner(tmp, "run-codex.mjs")
            common = runner.parent / "runner-common.mjs"
            common.write_text(common.read_text().replace(
                "export const HEARTBEAT_MS = 60_000;", "export const HEARTBEAT_MS = 100;",
            ))
            cwd = Path(tmp) / "work"
            cwd.mkdir()
            spec = base_spec()
            spec_hash = hashlib.sha256(json.dumps(spec).encode("utf-8")).hexdigest()
            running_dir = cwd / ".gemini-advisor" / "running"
            marker = running_dir / ("%s.json" % spec_hash)
            if scenario != "fresh_run":
                running_dir.mkdir(parents=True)
                marker.write_text('{"runner": "other"}', encoding="utf-8")
                if scenario == "stale_marker":
                    stamp = time.time() - 200
                    os.utime(marker, (stamp, stamp))
            call_log = Path(tmp) / "calls.jsonl"
            seen_path = Path(tmp) / "seen.json"
            result, receipt = run_runner(
                runner, cwd, spec, bin_dir,
                {"CALL_LOG": str(call_log), "RUNNING_DIR": str(running_dir), "SEEN": str(seen_path)},
                pending=True, timeout=8,
            )
            if scenario == "duplicate":
                assert result.returncode == 1, (result.returncode, result.stderr)
                assert receipt is None, receipt
                assert "another runner is running this spec" in result.stderr, result.stderr
                assert not call_log.exists(), call_log.read_text()
                assert not (cwd / ".gemini-advisor" / "receipts").exists()
                assert (cwd / ".gemini-advisor" / "pending" / "job.json").exists()
                assert marker.read_text(encoding="utf-8") == '{"runner": "other"}'
            else:
                assert receipt["error_class"] == "complete", (receipt, result.stderr)
                seen = json.loads(seen_path.read_text())
                in_flight = seen["markers"]["%s.json" % spec_hash]
                assert in_flight["runner"] == "codex", in_flight
                assert in_flight["pid"] == seen["ppid"], (in_flight, seen)
                assert in_flight["phase"] == "cli", in_flight
                assert in_flight["events"] >= 1, in_flight
                assert "phase cli; " in result.stderr, result.stderr
                assert list(running_dir.glob("*")) == [], list(running_dir.glob("*"))
            print("ASSERT running marker: scenario=%s" % scenario)


def fake_session_marker_cli(directory):
    write_executable(
        directory,
        "codex",
        """#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
log = Path(os.environ["SEEN"])
def read_markers():
    for _ in range(100):
        try:
            return [json.loads(path.read_text())
                    for path in Path(os.environ["RUNNING_DIR"]).glob("*.json")]
        except json.JSONDecodeError:
            time.sleep(0.01)
    raise SystemExit("marker never parsed")
def snapshot(label):
    markers = read_markers()
    assert len(markers) == 1, markers
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"label": label, "args": args,
                                 "session_id": markers[0]["session_id"]}) + "\\n")
if args == ["--version"]:
    snapshot("probe")
    raise SystemExit(0)
sys.stdin.read()
snapshot("start")
print(json.dumps({"type": "thread.started", "thread_id": "stream-session"}), flush=True)
expected = os.environ["EXPECT_AFTER"]
deadline = time.monotonic() + 3
while time.monotonic() < deadline:
    markers = read_markers()
    if markers and markers[0]["session_id"] == expected:
        break
    time.sleep(0.05)
snapshot("after")
print(json.dumps({"type": "turn.completed"}), flush=True)
""",
    )


def case_running_marker_session_id():
    for resume in (None, "resume-123"):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            fake_session_marker_cli(bin_dir)
            fake_git(bin_dir)
            runner = copy_runner(tmp, "run-codex.mjs")
            if resume is None:
                common = runner.parent / "runner-common.mjs"
                common.write_text(common.read_text().replace(
                    "export const HEARTBEAT_MS = 60_000;", "export const HEARTBEAT_MS = 100;",
                ))
            cwd = Path(tmp) / "work"
            cwd.mkdir()
            if resume is not None:
                seed_prior_receipt(cwd, resume)
            spec = base_spec() if resume is None else base_spec(resume_session_id=resume)
            running_dir = cwd / ".gemini-advisor" / "running"
            seen_path = Path(tmp) / "seen.jsonl"
            expect_after = resume if resume is not None else "stream-session"
            result, receipt = run_runner(
                runner, cwd, spec, bin_dir,
                {"RUNNING_DIR": str(running_dir), "SEEN": str(seen_path), "EXPECT_AFTER": expect_after},
                pending=True, timeout=8,
            )
            assert receipt["error_class"] == "complete", (receipt, result.stderr)
            seen = {entry["label"]: entry for entry in
                    (json.loads(line) for line in seen_path.read_text().splitlines())}
            if resume is None:
                assert seen["probe"]["session_id"] is None, seen
                assert seen["start"]["session_id"] is None, seen
                assert seen["after"]["session_id"] == "stream-session", seen
            else:
                assert seen["probe"]["session_id"] == resume, seen
                assert seen["start"]["session_id"] == resume, seen
                assert seen["after"]["session_id"] == resume, seen
            print("ASSERT marker session_id: resume=%s %s" % (
                resume, {label: entry["session_id"] for label, entry in seen.items()}))


def case_images_and_zh_findings():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_report_cli(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        (cwd / "assets").mkdir(parents=True)
        img = cwd / "assets" / "screen.png"
        img.write_bytes(b"\x89PNG\r\n\x1a\n")
        call_log = Path(tmp) / "calls"
        prompt_log = Path(tmp) / "prompt"
        env = {"CALL_LOG": str(call_log), "PROMPT_LOG": str(prompt_log)}

        for bad_images in ([["missing.png"]], [["assets"]]):
            res, rec = run_runner(runner, cwd, base_spec(scene="review", images=bad_images[0]), bin_dir, env)
            assert res.returncode != 0 and rec["error_class"] == "spec_invalid", (bad_images, rec)
            assert not call_log.exists(), "invalid image spawned CLI"

        en_report = "\n".join([
            "ACCEPT-WITH-REWORK",
            "Blocking: missing null check",
            "- Blocking: stale cache read",
            "Suggestion: rename helper",
        ])
        res, rec = run_runner(
            runner, cwd,
            base_spec(scene="review", files=["docs/a b.md"], images=["assets/screen.png"]),
            bin_dir, {**env, "REPORT_CHUNKS": json.dumps([en_report])},
        )
        assert res.returncode == 0 and rec["error_class"] == "complete", (res.stderr, rec)
        assert rec["images"] == [str(img.resolve())], rec
        assert rec["receipt_version"] == 1 and rec["spec_files"] == ["docs/a b.md"], rec
        assert (rec["verdict"], rec["blocking_count"], rec["suggestion_count"]) == ("ACCEPT-WITH-REWORK", 2, 1), rec
        calls = [json.loads(line) for line in call_log.read_text().splitlines()]
        exec_args = calls[-1]
        assert ("--image=%s" % img.resolve()) in exec_args, exec_args
        assert "-i" not in exec_args, exec_args

        zh_report = "\n".join([
            "REJECT",
            "",
            "**阻断（blocking）**",
            "1. 权限检查缺失",
            "   - 子项说明不应重复计数",
            "- 边界未处理",
            "",
            "**建议（suggestion）**",
            "- 无",
        ])
        res, rec = run_runner(
            runner, cwd,
            base_spec(scene="review"),
            bin_dir, {**env, "REPORT_CHUNKS": json.dumps([zh_report])},
        )
        assert res.returncode == 0 and rec["error_class"] == "complete", rec
        assert (rec["verdict"], rec["blocking_count"], rec["suggestion_count"]) == ("REJECT", 2, 0), rec

        zh_both = "ACCEPT-WITH-REWORK\n\n**阻断（blocking）**\n- 缺校验\n\n**建议（suggestion）**\n- 可选微调\n"
        _, rec = run_runner(
            runner, cwd,
            base_spec(scene="review"),
            bin_dir, {**env, "REPORT_CHUNKS": json.dumps([zh_both])},
        )
        assert (rec["verdict"], rec["blocking_count"], rec["suggestion_count"]) == ("ACCEPT-WITH-REWORK", 1, 1), rec

        for body, counts in (
            ("Blocking\n- None\nSuggestion:\n- None", (0, 0)),
            ("**Blocking**\nFirst issue\nwrapped line\n\nSecond issue\n**Suggestion**\n- tweak", (2, 1)),
            ("**Blocking**\nNone.\n\n- issue\n  details\n\n  more details\n\nAnother issue", (2, 0)),
            ("**阻断**\n无。\n\n**建议**\n- 建议改名", (0, 1)),
            ("Blocking:\n- first\n- second\nSuggestion (optional)\n- one\n- two\nRare\n- edge", (2, 2)),
            ("阻断（必修）：\n- 甲\n- 乙\n建议\n- 丙\n- 丁\n罕见（不阻断）：\n- 戊", (2, 2)),
            ("Blocking: reason\n- details\nSuggestion: tweak\n- details", (1, 1)),
        ):
            result, rec = run_runner(runner, cwd, base_spec(scene="review"), bin_dir,
                                     {**env, "REPORT_CHUNKS": json.dumps(["REJECT\n" + body])})
            assert result.returncode == 0 and rec["verdict"] == "REJECT", rec
            assert (rec["blocking_count"], rec["suggestion_count"]) == counts, rec

        for opening in ("ACCEPT", "**ACCEPT**", "**REJECT**", "**ACCEPT-WITH-REWORK**"):
            report = (f" \n\n{opening}\n## Blocking\n- defect\n- [Rare] edge\n"
                      "## Rare (non-blocking)\n- edge\n## Suggestion\n- tweak\n- 罕见：边界\n"
                      "**罕见（不阻断）**\n- 边界")
            result, rec = run_runner(runner, cwd, base_spec(scene="review"), bin_dir,
                                     {**env, "REPORT_CHUNKS": json.dumps([report])})
            assert result.returncode == 0 and rec["verdict"] == opening.strip("*"), rec
            assert (rec["blocking_count"], rec["suggestion_count"]) == (1, 1) and "rare_count" not in rec, rec

        for bad_opening in (
            "Unable to review. Do not ACCEPT.",
            "ACCEPT is not justified.\n\n**Blocking**\n- Missing check",
            "**ACCEPT** extra words",
            "**ACCEPT",
            "## ACCEPT",
            "ACCEPT:",
            "REJECT**",
        ):
            neg_res, neg_rec = run_runner(
                runner, cwd,
                base_spec(scene="review"),
                bin_dir, {**env, "REPORT_CHUNKS": json.dumps([bad_opening])},
            )
            assert neg_res.returncode == 0 and neg_rec["error_class"] == "complete", neg_rec
            assert neg_rec["verdict"] == bad_opening.splitlines()[0], neg_rec
    print("ASSERT images & review findings: image validation, bilingual counts and first non-empty verdict")


def case_session_reuse_window():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_codex(bin_dir)
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        call_log = Path(tmp) / "calls"
        env = {"CALL_LOG": str(call_log), "PROMPT_LOG": str(Path(tmp) / "prompt")}

        for age in (None, 3700, 60):
            dial = {}
            if age is None:
                dial = {"model": "gpt-6.3-astra", "effort": "medium"}
            else:
                seed_prior_receipt(cwd, "sess-1", age_sec=age)
            res, rec = run_runner(runner, cwd, base_spec(resume_session_id="sess-1", **dial), bin_dir, env)
            assert res.returncode == 0 and rec["resumed_from"] == "sess-1", (res.stderr, rec)
    print("ASSERT resume: stale and fresh receipts allowed; a missing one with model and effort")


def case_cooldown_force_and_diagnostics():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_git(bin_dir)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        home_dir = Path(tmp) / "home"
        call_log = Path(tmp) / "calls"
        env = {
            "CALL_LOG": str(call_log),
            "PROMPT_LOG": str(Path(tmp) / "prompt"),
        }

        res1, rec1 = run_runner(runner, cwd, base_spec(), bin_dir, env)
        assert res1.returncode != 0 and rec1["error_class"] == "codex_unavailable", rec1
        assert "--force" not in (rec1.get("next_action") or ""), rec1
        cooldown_file = home_dir / ".gemini-advisor" / "cooldown.json"
        assert cooldown_file.is_file(), cooldown_file

        # Even once codex is placed on PATH, active cooldown short-circuits without spawning codex unless --force is passed.
        fake_codex(bin_dir)
        res2, rec2 = run_runner(runner, cwd, base_spec(), bin_dir, env)
        assert res2.returncode != 0 and rec2["error_class"] == "codex_unavailable", rec2
        assert "cooldown" in (rec2.get("reason") or "") and "codex lane" not in (rec2.get("reason") or ""), rec2
        assert "force: true" in (rec2.get("next_action") or "") and "--force" in (rec2.get("next_action") or ""), rec2
        assert not call_log.exists(), "cooldown still probed codex on PATH"

        res3, rec3 = run_runner(
            runner, cwd, base_spec(), bin_dir, env,
            extra_args=["--force"],
        )
        assert res3.returncode == 0 and rec3["error_class"] == "complete", (res3.stderr, rec3)
        assert rec3["reason"] is None and rec3["next_action"] is None, rec3

        assert not (home_dir / ".gemini-advisor" / "telemetry.jsonl").exists()
        forced, receipt = run_runner(runner, cwd, base_spec(force=True), bin_dir, env)
        assert forced.returncode == 0 and receipt["error_class"] == "complete", receipt

        # Verify idle_timeout records max_idle_ms inside reason and receipt.
        fake_deadline(bin_dir)
        idle_res, idle_rec = run_runner(
            runner, cwd, base_spec(idle_timeout_sec=0.3), bin_dir,
            {**env, "DEADLINE_MODE": "silence_after", "DEADLINE_HANG": "60"},
            extra_args=["--force"],
        )
        assert idle_res.returncode != 0 and idle_rec["error_class"] == "idle_timeout", idle_rec
        assert type(idle_rec["max_idle_ms"]) is int and idle_rec["max_idle_ms"] >= 200, idle_rec
        assert ("max_idle_ms=%d" % idle_rec["max_idle_ms"]) in (idle_rec.get("reason") or ""), idle_rec

        # Verify truncateMarkdown (fence closure + UTF-16 surrogate pair safety + tiny limits).
        common_mod = PLUGIN_ROOT / "scripts" / "runner-common.mjs"
        util_res = subprocess.run(
            [NODE, "--input-type=module", "-e",
             "import { truncateMarkdown } from %r;"
             "const fenced = 'intro\\n\\n```js\\n' + 'a'.repeat(80) + '\\n```';"
             "const out = truncateMarkdown(fenced, 45);"
             "const emoji = '😀'.repeat(30);"
             "const sur = truncateMarkdown(emoji, 35);"
             "const tiny8 = truncateMarkdown('0123456789abcdef', 8);"
             "const tiny0 = truncateMarkdown('hello', 0);"
             "const tiny18 = truncateMarkdown('0123456789abcdef0123456789', 18);"
             "console.log(JSON.stringify({"
             "  out,"
             "  surText: sur.text,"
             "  wellFormed: sur.text.isWellFormed(),"
             "  tiny8,"
             "  tiny0,"
             "  tiny18,"
             "}));" % str(common_mod)],
            capture_output=True, text=True,
        )
        assert util_res.returncode == 0, util_res.stderr
        util = json.loads(util_res.stdout)
        assert util["out"]["truncated"] is True
        assert util["out"]["text"].count("```") % 2 == 0, util["out"]
        assert util["wellFormed"] is True, util
        assert util["tiny8"]["truncated"] is True and len(util["tiny8"]["text"]) <= 8, util["tiny8"]
        assert util["tiny0"] == {"text": "", "truncated": True}, util["tiny0"]
        assert util["tiny18"]["truncated"] is True and len(util["tiny18"]["text"]) <= 18, util["tiny18"]

        # Verify run-codex --cleanup-file refuses arbitrary files when spec is missing or does not own them.
        victim = Path(tmp) / "unrelated-victim.txt"
        victim.write_text("must stay", encoding="utf-8")
        bad_cleanup = subprocess.run(
            [NODE, str(runner), "--cleanup-file", str(victim)],
            capture_output=True, text=True, env={**runner_env(), "HOME": tmp},
        )
        assert bad_cleanup.returncode != 0 and victim.exists(), "missing --spec deleted --cleanup-file target"

        valid_spec_path = Path(tmp) / "unowned-spec.json"
        valid_spec_path.write_text(json.dumps(base_spec(scene="plan")), encoding="utf-8")
        unowned_cleanup = subprocess.run(
            [NODE, str(runner), "--spec", str(valid_spec_path), "--cwd", str(cwd), "--cleanup-file", str(victim)],
            capture_output=True, text=True, env={**runner_env(), "HOME": tmp, "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"},
        )
        assert victim.exists(), f"unowned --cleanup-file target was deleted (rc={unowned_cleanup.returncode})"

        # Owned temp diff in TMPDIR IS cleaned up even when spec fails normalizeSpec (e.g. invalid title).
        owned_tmp = Path(tempfile.gettempdir())
        owned_diff = owned_tmp / f"gemini-advisor-diff-{os.getpid()}-0123456789abcdef.diff"
        owned_diff.write_text("diff content", encoding="utf-8")
        try:
            bad_title_spec_path = Path(tmp) / "bad-title-spec.json"
            bad_title_spec_path.write_text(json.dumps(base_spec(
                scene="review",
                title=42,
                objective=f"Inspect diff at: {owned_diff}",
            )), encoding="utf-8")
            owned_res = subprocess.run(
                [NODE, str(runner), "--spec", str(bad_title_spec_path), "--cwd", str(cwd), "--cleanup-file", str(owned_diff)],
                capture_output=True, text=True, env={**runner_env(), "HOME": tmp, "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"},
            )
            assert owned_res.returncode != 0 and not owned_diff.exists(), "owned temp diff leaked on spec_invalid"
        finally:
            owned_diff.unlink(missing_ok=True)

        diff_repo = Path(tmp) / "diffrepo"
        diff_repo.mkdir()
        (diff_repo / "escape").symlink_to(Path(tmp))
        (diff_repo / "locked").write_text("data")
        (diff_repo / "locked").chmod(0)
        for file, reason in (("escape/missing", "escapes workspace"), ("../outside", "escapes workspace"),
                             ("locked", "Cannot read")):
            result = subprocess.run(
                [NODE, "--input-type=module", "-e", "import { collectReviewDiff } from %r;"
                 "await collectReviewDiff({ diagnostic() {} }, %r, null, [%r]);" % (str(common_mod), str(diff_repo), file)],
                capture_output=True, text=True,
            )
            assert result.returncode != 0 and reason in result.stderr, result
    print("ASSERT cooldown/force/diagnostics: cooldown short-circuit + --force + max_idle_ms + truncateMarkdown")


CLOCK_JUMP = """
// Every wall-clock reading is an hour later than the one before.
const real = Date.now;
let calls = 0;
Date.now = () => real() + 3_600_000 * calls++;
"""


def clock_jump(tmp):
    """NODE_OPTIONS under which any elapsed time taken from Date.now is at least an hour."""
    preload = Path(tmp) / "clock-jump.cjs"
    preload.write_text(CLOCK_JUMP, encoding="utf-8")
    return '--require="%s"' % preload


SERIES_CATALOG = catalog(
    ("gpt-6.9-sol", "list", ("medium", "high")),
    ("gpt-6.10-sol", "list", ("medium", "high")),
    ("gpt-7-sol", "hide", ("medium", "high")),
    ("gpt-9-astra", "list", ("medium", "high")),
)


class CatalogFixture:
    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        fake_report_cli(self.bin)
        fake_git(self.bin)
        self.runner = copy_runner(tmp, "run-codex.mjs")
        self.cwd = self.tmp / "work"
        self.cwd.mkdir()
        self.calls = self.tmp / "calls"
        self.catalog_log = self.tmp / "catalog-calls"
        self.env = {"CALL_LOG": str(self.calls), "PROMPT_LOG": str(self.tmp / "prompt"),
                    "CATALOG_LOG": str(self.catalog_log), "CATALOG": SERIES_CATALOG}

    def run(self, spec, **env):
        for log in (self.calls, self.catalog_log):
            log.unlink(missing_ok=True)
        result, receipt = run_runner(self.runner, self.cwd, spec, self.bin, {**self.env, **env}, pending=True, timeout=20)
        read = lambda log: [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        return result, receipt, [args for args in read(self.calls) if args != ["--version"]], read(self.catalog_log)


def case_series_resolution():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = CatalogFixture(tmp)
        newer = catalog(("gpt-9.2-astra", "list", ("medium",)), ("gpt-10-sol", "list", ("high",)))
        for fields, env, model, effort in (
            ({}, {}, "gpt-9-astra", "medium"),
            (dict(model="sol"), {}, "gpt-6.10-sol", "high"),
            (dict(model="sol", effort="medium"), {}, "gpt-6.10-sol", "medium"),
            ({}, dict(CATALOG=newer), "gpt-9.2-astra", "medium"),
            (dict(model="sol"), dict(CATALOG=newer), "gpt-10-sol", "high"),
        ):
            result, receipt, calls, reads = fixture.run(base_spec(**fields), **env)
            assert receipt["error_class"] == "complete", (receipt, result.stderr)
            assert (receipt["model_requested"], receipt["model"], receipt["model_used"], receipt["effort"]) == (
                fields.get("model", "astra"), model, model, effort), receipt
            assert reads == [[str(fixture.cwd), "1"]] and len(calls) == 1, (reads, calls)
            assert calls[0][calls[0].index("--model") + 1] == model, calls
            assert calls[0][calls[0].index("--effort") + 1] == effort, calls
        _, receipt, _, reads = fixture.run(base_spec(model="gpt-6.3-sol"), CATALOG="not read")
        assert receipt["error_class"] == "complete" and receipt["model_used"] == "gpt-6.3-sol" and not reads, receipt


def case_model_unresolved():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = CatalogFixture(tmp)
        limit = "const CATALOG_TIMEOUT_MS = 30_000;"
        source = fixture.runner.read_text(encoding="utf-8")
        assert limit in source
        fixture.runner.write_text(source.replace(limit, "const CATALOG_TIMEOUT_MS = 1_000;"), encoding="utf-8")
        for fields, env, words, action_words in (
            (dict(model="luna"), {}, ("luna", "Available models: gpt-6.9-sol, gpt-6.10-sol, gpt-9-astra"),
             ("Delete the pending spec.", "available model listed in reason", "full model id", "`--model`", "stop and ask")),
            (dict(model="sol", effort="xhigh"), {}, ("gpt-6.10-sol", "xhigh", "Supported efforts: medium, high."),
             ("Delete the pending spec.", "supported effort listed in reason", "`--effort`", "stop and ask")),
            (dict(model="sol"), dict(CATALOG="{"), ("did not print JSON", "available models are unknown"),
             ("Delete the pending spec.", "If the user named this model, stop and ask.", "codex debug models", "instead of guessing a model id")),
            (dict(model="sol"), dict(CATALOG="null"), ("no models list",),
             ("Delete the pending spec.", "If the user named this model, stop and ask.", "codex debug models", "instead of guessing a model id")),
            (dict(model="sol"), dict(CATALOG_EXIT="3"), ("exit code 3: catalog stderr",),
             ("Delete the pending spec.", "If the user named this model, stop and ask.", "codex debug models", "instead of guessing a model id")),
            (dict(model="sol"), dict(CATALOG_SLEEP="8"), ("within 1 seconds",),
             ("Delete the pending spec.", "If the user named this model, stop and ask.", "codex debug models", "instead of guessing a model id")),
            (dict(model="sol", profile="official"), {}, ("profile official", "sol"),
             ("Delete the pending spec.", "profile official", "full model id", "`--model`", "stop and ask")),
        ):
            result, receipt, calls, reads = fixture.run(base_spec(**fields), **env)
            assert result.returncode == 1 and receipt["error_class"] == "model_unresolved", receipt
            assert all(word in receipt["reason"] for word in words), receipt["reason"]
            assert receipt["model_requested"] == fields["model"] and receipt["model"] is receipt["model_used"] is None, receipt
            assert receipt["next_action"].startswith("Delete the pending spec."), receipt["next_action"]
            assert all(word in receipt["next_action"] for word in action_words), receipt["next_action"]
            assert receipt["after"] == "Check changes and gaps; settle wrong facts first.", receipt
            assert receipt["pending_path"] == str((fixture.cwd / ".gemini-advisor/pending/job.json").resolve()), receipt
            assert not calls and bool(reads) == ("profile" not in fields), (calls, reads)
            assert receipt["lane_finished_at"] is None and receipt["verification"] == [], receipt
            assert (fixture.cwd / ".gemini-advisor/pending/job.json").is_file()
            assert not (fixture.tmp / "home/.gemini-advisor/cooldown.json").exists()


def case_interrupt_while_reading_catalog():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = CatalogFixture(tmp)
        spec = fixture.cwd / "job.json"
        spec.write_text(json.dumps(base_spec()), encoding="utf-8")
        env = {**runner_env(), **fixture.env, "HOME": tmp, "CATALOG_SLEEP": "15",
               "PATH": os.pathsep.join((str(fixture.bin), str(Path(sys.executable).parent)))}
        with subprocess.Popen([NODE, str(fixture.runner), "--spec", str(spec), "--cwd", str(fixture.cwd)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env) as process:
            deadline = time.monotonic() + 5
            while not fixture.catalog_log.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            started = time.monotonic()
            process.send_signal(signal.SIGTERM)
            stdout, stderr = process.communicate(timeout=20)
        receipt = json.loads(stdout)
        assert receipt["error_class"] == "interrupted" and time.monotonic() - started < 5, (receipt, stderr)
        assert "signal" in receipt["reason"], receipt


def case_resume_keeps_model_and_effort():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = CatalogFixture(tmp)
        seed_prior_receipt(fixture.cwd, "s1", 900, name="old", model="gpt-6.1-astra", effort="low")
        seed_prior_receipt(fixture.cwd, "s1", 300, name="newer", model="gpt-6.2-sol", effort="xhigh", error_class="interrupted")
        seed_prior_receipt(fixture.cwd, "other", 100, name="unnamed", resumed_from="s1", model=None, effort="max")
        seed_prior_receipt(fixture.cwd, "unrated", 60, model="gpt-6.2-sol", effort=None)
        for session, fields, model, effort in (
            ("s1", {}, "gpt-6.2-sol", "xhigh"),
            ("s1", dict(model="sol"), "gpt-6.2-sol", "xhigh"),
            ("s1", dict(effort="low"), "gpt-6.2-sol", "low"),
            ("s1", dict(model="gpt-6.3-astra"), "gpt-6.3-astra", "xhigh"),
            ("unrated", {}, "gpt-6.2-sol", "high"),
            ("absent", dict(model="gpt-6.3-luna", effort="high"), "gpt-6.3-luna", "high"),
        ):
            saved = {path: path.read_text() for path in (fixture.cwd / ".gemini-advisor/receipts").glob("*.json")}
            _, receipt, calls, reads = fixture.run(base_spec(resume_session_id=session, **fields))
            assert receipt["error_class"] == "complete" and not reads, receipt
            assert (receipt["model_used"], receipt["effort"]) == (model, effort), receipt
            assert calls[0][calls[0].index("--model") + 1] == model and calls[0][-2:] == [session, "-"], calls
            assert calls[0][calls[0].index("--effort") + 1] == effort, calls
            for path in (fixture.cwd / ".gemini-advisor/receipts").glob("*.json"):
                if path not in saved:
                    path.unlink()
        for session, fields, words in (
            ("s1", dict(model="astra"), ("ran gpt-6.2-sol", "another series", "full model id")),
            ("absent", {}, ("No receipt", "absent", "`--resume`", "`resume_session_id`")),
            ("absent", dict(model="gpt-6.3-luna"), ("No receipt", "effort")),
            ("absent", dict(model="luna", effort="high"), ("No receipt", "full model id")),
        ):
            _, receipt, calls, reads = fixture.run(base_spec(resume_session_id=session, **fields))
            assert receipt["error_class"] == "spec_invalid" and not calls and not reads, receipt
            assert all(word in receipt["reason"] for word in words), receipt["reason"]


def case_review_next_action():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = CatalogFixture(tmp)
        env = {"REPORT_CHUNKS": '["ACCEPT\\nFine."]'}
        first = fixture.run(base_spec(scene="review"), **env)[1]
        for words in ("If fixes need another review", '`resume_session_id: "report-session"`', "`--resume report-session`", "over an hour", "fresh"):
            assert words in first["next_action"], first
        assert first["after"] == "Assess the findings and decide on fixes.", first
        assert first["pending_path"] is None, first
        # The same spec run twice is one round.
        resumed = base_spec(scene="review", resume_session_id="report-session")
        for _ in range(2):
            assert "--resume report-session" in fixture.run(resumed, **env)[1]["next_action"]
        failed = fixture.run(base_spec(scene="review", resume_session_id="report-session", constraints="x"),
                             REPORT_PRE_SESSION_FAILURE="1")[1]
        assert failed["error_class"] == "codex_failed" and "round" not in failed["next_action"], failed
        for number, note in ((3, "third"), (4, "fourth")):
            last = fixture.run(base_spec(scene="review", resume_session_id="report-session", constraints=note), **env)[1]
            assert f"review round {number}" in last["next_action"] and "Start no further round" in last["next_action"], last
            assert "--resume" not in last["next_action"] and "options" in last["next_action"], last
        for scene, expected_after in (
            ("plan", "Discuss the plan and open decisions."),
            ("work", "Check changes and gaps; settle wrong facts first."),
        ):
            rec = fixture.run(base_spec(scene=scene))[1]
            assert rec["next_action"] is None and rec["after"] == expected_after and rec["pending_path"] is None, rec


def case_durations_survive_clock_jump():
    with tempfile.TemporaryDirectory() as tmp:
        fixture = CatalogFixture(tmp)
        fake_stream(fixture.bin)
        common = fixture.runner.parent / "runner-common.mjs"
        common.write_text(common.read_text().replace(
            "export const HEARTBEAT_MS = 60_000;", "export const HEARTBEAT_MS = 100;"))
        result, receipt, _, _ = fixture.run(base_spec(), STREAM_MODE="event_gap", NODE_OPTIONS=clock_jump(tmp))
        assert receipt["error_class"] == "complete", (receipt, result.stderr)
        assert type(receipt["end_to_close_ms"]) is int and 850 <= receipt["end_to_close_ms"] < 60_000, receipt
        beats = [line for line in result.stderr.splitlines() if "; phase " in line]
        assert any("last event 0m" in line for line in beats), result.stderr
        assert all("running 0m" in line for line in beats) and "last event 60m" not in result.stderr, beats


CASES = [
    ("series resolve to the newest visible model", case_series_resolution),
    ("an unresolved model stops the run", case_model_unresolved),
    ("interrupt while reading the catalog", case_interrupt_while_reading_catalog),
    ("resume keeps model and effort", case_resume_keeps_model_and_effort),
    ("review next_action", case_review_next_action),
    ("durations survive a clock jump", case_durations_survive_clock_jump),
    ("runner routing", case_runner_routing),
    ("route validation", case_route_validation),
    ("mode validation", case_mode_validation),
    ("report and implement modes", case_report_and_implement_modes),
    ("runner owns verification list", case_runner_owns_verification_list),
    ("verification output log", case_verification_output_log),
    ("empty report", case_empty_report),
    ("scoped digests", case_scoped_digests),
    ("spec title", case_title),
    ("real preamble files", case_real_preamble_files),
    ("schema defaults and validation", case_schema_defaults_and_validation),
    ("missing preamble is spawn-free", case_preamble_missing_is_spawn_free),
    ("unavailable receipt fields", case_unavailable_receipt_fields),
    ("no_diff and git_status_failed", case_no_diff_and_git_status_failed),
    ("resume invocations and preamble", case_resume_invocations_and_preamble),
    ("codex profile", case_codex_profile),
    ("codex no model switch", case_codex_no_model_switch),
    ("codex no model switch boundaries", case_codex_no_model_switch_boundaries),
    ("last terminal event drives timing", case_last_terminal_event_drives_timing),
    ("idle diagnostic", case_idle_diagnostic),
    ("interrupted receipt and process tree", case_interrupted_receipt_and_process_tree),
    ("idle and wall deadlines", case_idle_and_wall_deadlines),
    ("running marker", case_running_marker),
    ("running marker session_id", case_running_marker_session_id),
    ("images and zh findings", case_images_and_zh_findings),
    ("session reuse window", case_session_reuse_window),
    ("cooldown force and diagnostics", case_cooldown_force_and_diagnostics),
]


def main():
    failed = 0
    for description, case in CASES:
        try:
            case()
            print("PASS  %s" % description)
        except Exception as error:
            failed += 1
            print("FAIL  %s — %s: %s" % (description, type(error).__name__, error))
    print("%d/%d passed, %d failed" % (len(CASES) - failed, len(CASES), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
