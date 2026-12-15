#!/usr/bin/env python3
"""Offline process-boundary tests for the Codex runner and routing-profile.mjs."""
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
    scene = overrides.get("scene") or ("check" if overrides.get("mode") == "report" else "work")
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


def fixture_profile():
    return """# Fixture routing profile

Declared on 2026-12-12, anchored to `gpt-6.3-astra` and `gemini-4-hydrogen`.

## Codex scenes

| Scene | Mode | Default | Escalation |
|---|---|---|---|
| plan | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| check | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| work | implement | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| review | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |

## Session reuse windows

- codex lane: 1 hour
"""


def copy_runner(tmp, name="run-codex.mjs", *, preamble=True, report_preamble=True):
    plugin = Path(tmp) / "plugin"
    scripts = plugin / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PLUGIN_ROOT / "plugin.json", plugin / "plugin.json")
    for script_name in {name, "routing-profile.mjs", "runner-common.mjs"}:
        shutil.copy2(PLUGIN_ROOT / "scripts" / script_name, scripts / script_name)
    orch = plugin / "skills" / "orchestration"
    orch.mkdir(parents=True, exist_ok=True)
    (orch / "routing-profile.md").write_text(fixture_profile(), encoding="utf-8")
    if preamble:
        (orch / "lane-preamble.md").write_text("STUB LANE PREAMBLE", encoding="utf-8")
    if report_preamble:
        (orch / "lane-preamble-report.md").write_text("STUB REPORT PREAMBLE", encoding="utf-8")
    return scripts / name


def seed_prior_receipt(cwd, session_id="resume-123", age_sec=60):
    receipts_dir = Path(cwd) / ".gemini-advisor" / "receipts"
    receipts_dir.mkdir(parents=True, exist_ok=True)
    finished_at = datetime.fromtimestamp(time.time() - age_sec, tz=timezone.utc).isoformat()
    (receipts_dir / ("prior-%s.json" % session_id)).write_text(
        json.dumps({
            "receipt_version": 1,
            "codex_session_id": session_id,
            "lane_finished_at": finished_at,
            "error_class": "complete",
        }),
        encoding="utf-8",
    )


def write_executable(directory, name, contents):
    path = Path(directory) / name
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
    env = os.environ.copy()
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


def fake_git_sequence(directory, calls):
    """Successive `git status --porcelain` results as (exit_code, stdout) pairs."""
    write_executable(
        directory,
        "git",
        """#!/usr/bin/env python3
import sys
from pathlib import Path
calls = %s
if "rev-parse" in sys.argv:
    print(sys.argv[2])
    raise SystemExit(0)
counter = Path(__file__).with_name(".git-status-count")
n = int(counter.read_text()) if counter.exists() else 0
counter.write_text(str(n + 1))
code, stdout = calls[n] if n < len(calls) else calls[-1]
if stdout:
    sys.stdout.write(stdout if stdout.endswith("\\n") else stdout + "\\n")
raise SystemExit(code)
""" % json.dumps(list(calls)),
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
if os.environ.get("REPORT_PRE_SESSION_FAILURE"):
    raise SystemExit(1)
prompt = sys.stdin.read()
Path(os.environ["PROMPT_LOG"]).write_text(prompt)
print(json.dumps({"type": "thread.started", "thread_id": "report-session"}))
for text in json.loads(os.environ.get("REPORT_CHUNKS", '["intermediate message", "Report findings."]')):
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": text}}))
print(json.dumps({"type": "turn.completed"}))
""",
    )


def case_routing_profile_parser():
    module = PLUGIN_ROOT / "scripts" / "routing-profile.mjs"
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp) / "profile.md"
        text = fixture_profile().replace(
            "gpt-6.3-astra[high*, xhigh]",
            "bare-model › gpt-6.3-astra[xhigh, high*, xhigh]",
        )
        profile.write_text(text, encoding="utf-8")
        result = subprocess.run([NODE, str(module), "--dump", str(profile)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        parsed = json.loads(result.stdout)
        assert set(parsed) == {"scenes", "codexReuseWindowMs"}, parsed
        assert parsed["codexReuseWindowMs"] == 3_600_000, parsed
        scenes = parsed["scenes"]
        assert set(scenes) == {"plan", "check", "work", "review"}, scenes
        for scene_name, entry in scenes.items():
            expected_mode = "implement" if scene_name == "work" else "report"
            assert entry["mode"] == expected_mode, (scene_name, entry)
            assert entry["defaultDials"] == ["gpt-6.3-astra[medium]"], entry
            assert entry["defaultPick"]["dial"] == "gpt-6.3-astra[medium]", entry
            assert entry["escalationDials"] == sorted(set(entry["escalationDials"])), entry
            assert {"bare-model", "gpt-6.3-astra[high]", "gpt-6.3-astra[xhigh]"} == set(entry["escalationDials"])
            assert all("*" not in dial for dial in entry["escalationDials"])

        # Check validateSceneSpec export directly.
        resolve_res = subprocess.run(
            [NODE, "--input-type=module", "-e",
             "import { readFileSync } from 'node:fs'; import { parseRoutingProfile, validateSceneSpec } from %r;"
             "const p = parseRoutingProfile(readFileSync(%r, 'utf8'));"
             "console.log(JSON.stringify({def: validateSceneSpec({scene:'work'}, p),"
             "escBad: validateSceneSpec({scene:'review', effort:'high'}, p),"
             "invalidReasons: [' ', false].map(escalateReason => "
             "validateSceneSpec({scene:'review', effort:'high', escalateReason}, p)),"
             "escOk: validateSceneSpec({scene:'review', effort:'high', escalateReason:'high-risk diff'}, p)}));"
             % (str(module), str(profile))],
            capture_output=True, text=True,
        )
        assert resolve_res.returncode == 0, resolve_res.stderr
        resolved = json.loads(resolve_res.stdout)
        assert resolved["def"]["valid"] and not resolved["def"]["escalated"]
        assert resolved["def"]["effectiveEffort"] == "medium"
        assert not resolved["escBad"]["valid"] and resolved["escBad"]["escalated"]
        assert resolved["escOk"]["valid"] and resolved["escOk"]["escalated"]
        for invalid in resolved["invalidReasons"]:
            assert invalid == {
                "valid": False, "escalated": True, "effectiveMode": None,
                "effectiveModel": None, "effectiveEffort": None,
                "message": "escalate_reason must be a non-empty string when supplied.",
            }, invalid

        # Real EN and ZH shipped routing profiles must parse identically and contain no low dials.
        real_profiles = [
            PLUGIN_ROOT / "skills" / "orchestration" / "routing-profile.md",
            REPO_ROOT / "docs" / "zh" / "skills" / "orchestration" / "routing-profile.md",
        ]
        dumped_real = []
        for real_path in real_profiles:
            res = subprocess.run([NODE, str(module), "--dump", str(real_path)], capture_output=True, text=True)
            assert res.returncode == 0, (real_path, res.stderr)
            obj = json.loads(res.stdout)
            for sc, row in obj["scenes"].items():
                assert "gpt-6.3-astra[low]" not in row["defaultDials"] + row["escalationDials"], (sc, row)
            dumped_real.append(obj)
        assert dumped_real[0] == dumped_real[1], dumped_real

        for malformed in (
            "invalid",
            text.replace("| review |", "| work |"),
            text.replace("xhigh, high*, xhigh", "high,,medium"),
            text.replace("## Codex scenes", "## Other scenes"),
            text.replace("- codex lane: 1 hour", ""),
            text + "\n" + text,
        ):
            profile.write_text(malformed, encoding="utf-8")
            result = subprocess.run([NODE, str(module), "--dump", str(profile)], capture_output=True, text=True)
            assert result.returncode == 1 and str(profile) in result.stderr, (malformed[:40], result)
        profile.unlink()
        result = subprocess.run([NODE, str(module), "--dump", str(profile)], capture_output=True, text=True)
        assert result.returncode == 1 and str(profile) in result.stderr
    print("ASSERT parser: Codex scenes table; validateSceneSpec; sorted dials; EN/ZH real profiles; malformed rejected")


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


def check_routing(invoke, env):
    model = "gpt-6.3-astra"
    other = "provider/v2:new_model-1.0"
    calls = Path(env["CALL_LOG"])
    spawns = Path(env["SPAWN_LOG"])
    for overrides, expected_model, effort, escalated in (
        ({}, model, "medium", False),
        ({"model": model}, model, "medium", False),
        ({"effort": "medium"}, model, "medium", False),
        ({"model": other}, other, "medium", True),
        ({"effort": "low"}, model, "low", True),
        ({"effort": "high"}, model, "high", True),
        ({"effort": "new_tier-2"}, model, "new_tier-2", True),
    ):
        if escalated:
            overrides["escalate_reason"] = "explicit request"
        receipt = invoke(overrides)
        assert isinstance(receipt, dict), (overrides, receipt)
        assert receipt["error_class"] == "complete", receipt
        assert receipt["escalated"] is escalated, receipt
        assert (receipt["model_requested"], receipt["model_used"], receipt["effort"]) == (expected_model, expected_model, effort), receipt
        args = json.loads(calls.read_text().splitlines()[-1])
        assert args[args.index("--model") + 1] == expected_model, args
        assert f"model_reasoning_effort={effort}" in args, args
        calls.unlink()
        spawns.unlink()

    check_invalid_routes(invoke, model, other)
    assert not spawns.exists() and not calls.exists()
    assert not list(Path(env["TMPDIR"]).glob("gemini-advisor-diff-*.diff"))


def check_invalid_routes(invoke, model, other):
    for overrides, dial in (({"model": other}, f"{other}[medium]"), ({"effort": "low"}, f"{model}[low]"),
                            ({"effort": "xhigh"}, f"{model}[xhigh]"), ({"effort": "ultra"}, f"{model}[ultra]")):
        error = invoke(overrides)
        assert error == (f"Non-default dial {dial} for scene review requires a non-empty escalate_reason. "
                         f"Omit overrides to use {model}[medium]."), error
    for key, message, values in (
        ("model", "model must be a non-empty identifier.", ["", " ", "-bad", "x;y", None, 7]),
        ("effort", "effort must be a non-empty identifier.", ["", " ", "x/y", "x&y", None, ["low"]]),
        ("escalate_reason", "escalate_reason must be a non-empty string when supplied.", ["", " ", None, False]),
    ):
        for value in values:
            error = invoke({key: value})
            assert error == message, (key, value, error)
    error = invoke({"effort": "low", "escalate_reason": "  "})
    assert error == "escalate_reason must be a non-empty string when supplied.", error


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

        for scene_name, mode_name in (("plan", "report"), ("check", "report"), ("work", "implement"), ("review", "report")):
            legal = base_spec(
                scene=scene_name,
                mode=mode_name,
                verification=["sleep 2"] if scene_name == "work" else [],
            )
            result, receipt = run_runner(runner, cwd, legal, bin_dir, env)
            assert result.returncode == 0 and receipt["error_class"] == "complete", (scene_name, result.stderr, receipt)
            assert (receipt["scene"], receipt["mode"], receipt["escalated"]) == (scene_name, mode_name, False)
            assert (receipt["model_used"], receipt["effort"]) == ("gpt-6.3-astra", "medium")
            if scene_name == "work":
                lane = datetime.fromisoformat(receipt["lane_finished_at"])
                finished = datetime.fromisoformat(receipt["finished_at"])
                assert (finished - lane).total_seconds() >= 2, receipt

        esc_spec = base_spec(
            scene="review",
            model="gpt-6.3-astra",
            effort="xhigh",
            escalate_reason="critical security boundary change",
        )
        result, receipt = run_runner(runner, cwd, esc_spec, bin_dir, env)
        assert result.returncode == 0 and receipt["error_class"] == "complete", (result.stderr, receipt)
        assert receipt["escalated"] is True
        assert receipt["escalate_reason"] == "critical security boundary change"
        assert receipt["effort"] == "xhigh"

        call_log.unlink()
        profile.unlink()
        result, receipt = run_runner(runner, cwd, spec, bin_dir, env)
        assert receipt["error_class"] == "spec_invalid" and str(profile) in result.stderr
        assert not call_log.exists() and receipt["lane_finished_at"] is None
        profile.write_text("invalid profile", encoding="utf-8")
        result, receipt = run_runner(runner, cwd, spec, bin_dir, env)
        assert receipt["error_class"] == "spec_invalid" and str(profile) in result.stderr
        assert not call_log.exists()
        print("ASSERT route codex: 4 scenes + escalate_reason; invalid routes spawn-free; lane_finished_at precedes verification by >=2s")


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
            base_spec(**mode, verification=[]) for mode in ({}, {"mode": "implement"})
        ] + [
            base_spec(mode="report", **fields)
            for fields in ({"files": None}, {"verification": None}, {"verification": [""]})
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
    print("ASSERT mode validation: invalid=spawn-free implement verification=unchanged")


def case_report_and_implement_modes():
    scenarios = [
        ("report", [], 0, False, False, "complete"),
        ("report", ["scope.txt"], 0, False, False, "complete"),
        ("report", [], 0, True, False, "complete"),
        ("report", [], 0, False, True, "complete"),
        ("report", [], 0, False, False, "unexpected_diff"),
        ("report", [], 1, False, False, "complete"),
        ("report", [], 0, False, False, "verification_failed"),
        ("report", [], 0, False, False, "verification_diff"),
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
            if expected == "unexpected_diff":
                fake_git_sequence(bin_dir, [(0, ""), (0, " M scope.txt")])
            elif expected == "verification_diff":
                write_executable(bin_dir, "git", '#!/bin/sh\nif [ -f "$2/changed" ]; then echo "?? changed"; fi\nexit 0\n')
            runner = copy_runner(tmp, "run-codex.mjs")
            cwd = Path(tmp) / "work"
            cwd.mkdir()
            call_log, prompt_log = Path(tmp) / "calls", Path(tmp) / "prompt"
            spec = base_spec(files=files)
            if mode is not None:
                spec["mode"] = mode
                spec["scene"] = "check" if mode == "report" else "work"
            if mode == "report":
                spec["verification"] = []
            if expected == "verification_failed":
                spec["verification"] = ["false"]
            elif expected == "verification_diff":
                spec["verification"] = ["echo changed > changed"]
                expected = "unexpected_diff"
            if resume:
                spec["resume_session_id"] = "resume-123"
                seed_prior_receipt(cwd, "resume-123")
            if pre_session_failure:
                expected = "codex_failed"
            result, receipt = run_runner(
                runner, cwd, spec, bin_dir,
                {"CALL_LOG": str(call_log), "PROMPT_LOG": str(prompt_log),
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
                assert receipt["model_requested"] == "gpt-6.3-astra"
                assert receipt["model_used"] == "gpt-6.3-astra"
                assert receipt["fallback_reason"] is None
                assert not prompt_log.exists()
                continue
            prompt = prompt_log.read_text()
            assert "Files defines the read scope" not in prompt
            assert "WORKER REPORT" not in prompt
            if mode == "report":
                assert prompt.startswith("[车道] exercise the runner contract\n\nSTUB REPORT PREAMBLE\n\n")
                assert "STUB LANE PREAMBLE" not in prompt
            else:
                assert prompt.startswith("[车道] exercise the runner contract\n\nSTUB LANE PREAMBLE\n\n")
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
    empty_fence = "# Verification\n\n```bash\n\n```"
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
        assert new_sentence not in prompt
        assert empty_fence in prompt
    print("ASSERT runner owns verification: new sentence iff non-empty; list runs once")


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
                    if dirty:
                        write_executable(bin_dir, "git", "#!/bin/sh\necho ' M scope.txt'\n")
                    runner = copy_runner(tmp, "run-codex.mjs")
                    cwd = Path(tmp) / "work"
                    cwd.mkdir()
                    spec = base_spec()
                    if mode is not None:
                        spec["mode"] = mode
                        spec["scene"] = "check" if mode == "report" else "work"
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
                    if dirty:
                        assert receipt["dirty_baseline"] is True
                    assert receipt["report"] == (text if mode == "report" else None), receipt
                    assert (result.returncode == 0) == (expected == "complete"), result.stderr
                    pending_path = cwd / ".gemini-advisor" / "pending" / "job.json"
                    assert pending_path.exists() == (expected != "complete")
                    receipt_path = cwd / ".gemini-advisor" / "receipts" / (receipt["spec_hash"] + ".json")
                    assert json.loads(receipt_path.read_text()) == receipt
    print("ASSERT empty_report: absent/empty/whitespace rejected; dirty_baseline skips unexpected_diff")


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
        assert (astra["model_requested"], astra["model_used"], astra["effort"]) == (
            "gpt-6.3-astra", "gpt-6.3-astra", "medium",
        )

        # Omitted effort follows the scene default even when another model marks high.
        legacy_cell = (
            "gpt-6.2-astra[medium*, high] › gpt-6.2-sol[medium, high*, xhigh] › "
            "gpt-6-astra[medium*, high] › gpt-6.1-sol[medium, high*, xhigh]"
        )
        legacy_table = "| Scene | Mode | Default | Escalation |\n|---|---|---|---|\n" + "".join(
            "| %s | %s | %s | — |\n" % (sc, "implement" if sc == "work" else "report", legacy_cell)
            for sc in ("plan", "check", "work", "review")
        )
        legacy_profile = "## Codex scenes\n\n" + legacy_table + "\n## Session reuse windows\n\n- codex lane: 1 hour\n"
        fixture_profile_path = codex.parent.parent / "skills" / "orchestration" / "routing-profile.md"
        saved_profile = fixture_profile_path.read_text(encoding="utf-8")
        fixture_profile_path.write_text(legacy_profile, encoding="utf-8")
        try:
            for model_name in ("gpt-6.2-astra", "gpt-6.2-sol", "gpt-6-astra", "gpt-6.1-sol"):
                cooldown_file.unlink(missing_ok=True)
                _, legacy_rec = run_runner(codex, cwd, base_spec(model=model_name), bin_dir)
                assert (legacy_rec["error_class"], legacy_rec["model_requested"], legacy_rec["model_used"], legacy_rec["effort"]) == (
                    "codex_unavailable", model_name, model_name, "medium",
                ), legacy_rec
                assert legacy_rec["fallback_reason"] is None and not legacy_rec["escalated"]
            cooldown_file.unlink(missing_ok=True)
            _, effort_only = run_runner(codex, cwd, base_spec(effort="xhigh", escalate_reason="requested"), bin_dir)
            assert (effort_only["model_used"], effort_only["effort"], effort_only["escalated"]) == (
                "gpt-6.2-astra", "xhigh", True,
            ), effort_only
        finally:
            fixture_profile_path.write_text(saved_profile, encoding="utf-8")

        # The shipped profile requires a reason for other models and low effort.
        real_runner = PLUGIN_ROOT / "scripts" / "run-codex.mjs"
        cooldown_file.unlink(missing_ok=True)
        _, real_def = run_runner(real_runner, cwd, base_spec(), bin_dir)
        assert real_def["error_class"] == "codex_unavailable" and real_def["model_used"] == "gpt-6.3-astra" and real_def["effort"] == "medium", real_def
        cooldown_file.unlink(missing_ok=True)
        _, real_esc = run_runner(
            real_runner, cwd,
            base_spec(model="gpt-6.3-astra", effort="high", escalate_reason="complex patch"),
            bin_dir,
        )
        assert real_esc["error_class"] == "codex_unavailable" and real_esc["escalated"] is True, real_esc
        for rejected in (
            base_spec(model="gpt-6.2-sol"),
            base_spec(model="gpt-6.1-sol"),
            base_spec(model="gpt-6.3-astra", effort="low"),
        ):
            _, rej_rec = run_runner(real_runner, cwd, rejected, bin_dir)
            assert rej_rec["error_class"] == "spec_invalid", (rejected, rej_rec)

        fake_codex(bin_dir)
        fake_git(bin_dir)
        call_log = Path(tmp) / "retired-model-calls"
        cli_env = {
            "CALL_LOG": str(call_log),
            "PROMPT_LOG": str(Path(tmp) / "retired-model-prompt"),
        }
        for invalid_model in ("gpt-6-luna", "gpt-5.6-luna", "gpt-5.6-sol", "gpt-6-sol", "gpt-5.6-terra"):
            _, receipt = run_runner(codex, cwd, base_spec(model=invalid_model), bin_dir, cli_env)
            assert receipt["error_class"] == "spec_invalid", receipt
            assert not call_log.exists(), "%s spawned codex" % invalid_model

        for invalid_effort in ("ultra", "persistent"):
            _, res = run_runner(codex, cwd, base_spec(effort=invalid_effort), bin_dir, cli_env)
            assert res["error_class"] == "spec_invalid", (invalid_effort, res)
            assert not call_log.exists()

        _, unknown = run_runner(codex, cwd, base_spec(surprise=True, files=["scope/"]), bin_dir)
        assert unknown["error_class"] == "spec_invalid"
        assert unknown["spec_files"] == ["scope/"]
        missing = base_spec()
        del missing["files"]
        _, receipt = run_runner(codex, cwd, missing, bin_dir)
        assert receipt["error_class"] == "spec_invalid" and receipt["spec_files"] == [], receipt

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
        print("ASSERT schema: independent scene defaults; non-default overrides without a reason rejected before spawn")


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
            "[车道] exercise the runner contract\n\nSTUB LANE PREAMBLE\n\n"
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
        assert receipt["model_requested"] == "gpt-6.3-astra"
        assert receipt["model_used"] == "gpt-6.3-astra"
        assert receipt["fallback_reason"] is None
        assert receipt["resumed_from"] is None
        assert receipt["end_to_close_ms"] is None
        assert receipt["max_idle_ms"] is None


def case_no_diff_and_git_status_failed():
    for git_exit, expected in ((0, "no_diff"), (1, "git_status_failed")):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            fake_codex(bin_dir)
            fake_git(bin_dir, git_exit)
            runner = copy_runner(tmp, "run-codex.mjs")
            cwd = Path(tmp) / "work"
            cwd.mkdir()
            env = {
                "CALL_LOG": str(Path(tmp) / "calls"),
                "PROMPT_LOG": str(Path(tmp) / "prompt"),
            }
            _, receipt = run_runner(
                runner,
                cwd,
                base_spec(files=["owned.txt"]),
                bin_dir,
                env,
                pending=git_exit == 0,
            )
            assert receipt["error_class"] == expected
            assert isinstance(receipt["end_to_close_ms"], int)
            if expected == "no_diff":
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
        assert prompt_log.read_text().startswith("[车道] exercise the runner contract\n\nSTUB LANE PREAMBLE\n\n")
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
                    spec = base_spec(mode=mode)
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
        assert receipt["model_requested"] == "gpt-6.3-astra"
        assert receipt["model_used"] == "gpt-6.3-astra"
        assert receipt["model"] == "gpt-6.3-astra"
        assert receipt["effort"] == "medium"
        assert receipt["fallback_reason"] is None
        assert receipt["error_class"] == "codex_failed"
        assert "model_reasoning_effort=medium" in attempts[0]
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
            tmp, base_spec(model="future-model", effort="ultra", escalate_reason="requested"), "fail_before_session",
        )
        assert len(attempts) == 1 and "future-model" in attempts[0] and "model_reasoning_effort=ultra" in attempts[0]
        assert receipt["error_class"] == "codex_failed" and receipt["fallback_reason"] is None, receipt

    with tempfile.TemporaryDirectory() as tmp:
        receipt, attempts = run_codex_mode(tmp, base_spec(model="gpt-6.3-astra"), "fail_before_session")
        assert len(attempts) == 1
        assert receipt["model_requested"] == "gpt-6.3-astra"
        assert receipt["model_used"] == "gpt-6.3-astra"
        assert receipt["effort"] == "medium"
        assert receipt["fallback_reason"] is None
        assert "model_reasoning_effort=medium" in attempts[0]

    with tempfile.TemporaryDirectory() as tmp:
        receipt, attempts = run_codex_mode(
            tmp,
            base_spec(model="gpt-6.3-astra", effort="high", escalate_reason="boundary test"),
            "fail_before_session",
        )
        assert len(attempts) == 1
        assert receipt["model_requested"] == "gpt-6.3-astra"
        assert receipt["model_used"] == "gpt-6.3-astra"
        assert receipt["effort"] == "high"
        assert receipt["escalated"] is True
        assert receipt["fallback_reason"] is None
        assert "model_reasoning_effort=high" in attempts[0]

    with tempfile.TemporaryDirectory() as tmp:
        receipt, attempts = run_codex_mode(tmp, base_spec(), "fail_after_session")
        assert len(attempts) == 1
        assert receipt["codex_session_id"] == "fresh-session"
        assert receipt["fallback_reason"] is None

    with tempfile.TemporaryDirectory() as tmp:
        receipt, attempts = run_codex_mode(tmp, base_spec(), "no_events")
        assert len(attempts) == 1
        assert receipt["model_requested"] == "gpt-6.3-astra"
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
                base_spec(model="gpt-6.3-astra", effort="high", escalate_reason="idle check"),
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
                env = os.environ.copy()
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
    spec_model = {"model": "gpt-6.3-astra", "effort": "high", "escalate_reason": "deadline check"}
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


def case_dirty_baseline():
    dirty = " M scope.txt"

    def run_case(spec, git_calls, extra_env=None):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            fake_report_cli(bin_dir)
            fake_git_sequence(bin_dir, git_calls)
            runner = copy_runner(tmp, "run-codex.mjs")
            cwd = Path(tmp) / "work"
            cwd.mkdir()
            env = {
                "CALL_LOG": str(Path(tmp) / "calls"),
                "PROMPT_LOG": str(Path(tmp) / "prompt"),
            }
            if extra_env:
                env.update(extra_env)
            return run_runner(runner, cwd, spec, bin_dir, env)

    result, receipt = run_case(base_spec(mode="report", verification=[]), [(0, dirty), (0, dirty)])
    assert result.returncode == 0, result.stderr
    assert receipt["error_class"] == "complete", receipt
    assert receipt["dirty_baseline"] is True
    assert receipt["changed_files"] == ["scope.txt"]

    _, receipt = run_case(base_spec(mode="report", verification=[]), [(0, dirty), (0, "")])
    assert receipt["error_class"] == "complete", receipt
    assert receipt["dirty_baseline"] is True
    assert receipt["changed_files"] == []

    result, receipt = run_case(base_spec(mode="report", verification=[]), [(0, ""), (0, dirty)])
    assert result.returncode != 0
    assert receipt["error_class"] == "unexpected_diff", receipt
    assert receipt["dirty_baseline"] is False
    assert receipt["changed_files"] == ["scope.txt"]

    _, receipt = run_case(base_spec(mode="report", verification=[]), [(1, ""), (0, "")])
    assert receipt["error_class"] == "complete", receipt
    assert receipt["dirty_baseline"] is None

    result, receipt = run_case(base_spec(mode="report", verification=[]), [(1, ""), (0, dirty)])
    assert receipt["error_class"] == "unexpected_diff", receipt
    assert receipt["dirty_baseline"] is None

    result, receipt = run_case(base_spec(mode="report", verification=[]), [(0, ""), (1, "")])
    assert result.returncode == 0, result.stderr
    assert receipt["error_class"] == "complete", receipt
    assert receipt["dirty_baseline"] is False

    _, receipt = run_case(base_spec(mode="report", verification=[]), [(1, ""), (1, "")], {"REPORT_CHUNKS": json.dumps([])})
    assert receipt["error_class"] == "empty_report", receipt
    assert receipt["dirty_baseline"] is None

    _, receipt = run_case(base_spec(mode="report", verification=[]), [(0, dirty), (0, dirty)], {"REPORT_CHUNKS": json.dumps([])})
    assert receipt["error_class"] == "empty_report", receipt
    assert receipt["dirty_baseline"] is True
    assert receipt["changed_files"] == ["scope.txt"]

    files = ["src/", "owned.txt", "src/"]
    _, receipt = run_case(base_spec(mode="implement", files=files), [(0, dirty), (0, dirty)])
    assert receipt["error_class"] == "complete", receipt
    assert receipt["receipt_version"] == 1 and receipt["spec_files"] == files, receipt
    assert receipt["dirty_baseline"] is True
    assert receipt["changed_files"] == ["scope.txt"]

    _, receipt = run_case(base_spec(mode="implement", files=["owned.txt"]), [(0, ""), (0, "")])
    assert receipt["error_class"] == "no_diff", receipt
    assert receipt["dirty_baseline"] is False

    _, receipt = run_case(base_spec(mode="implement", files=["owned.txt"]), [(0, ""), (1, "")])
    assert receipt["error_class"] == "git_status_failed", receipt
    assert receipt["dirty_baseline"] is False

    _, receipt = run_case(base_spec(mode="implement"), [(0, ""), (0, "")])
    assert receipt["error_class"] == "complete", receipt
    assert receipt["dirty_baseline"] is False
    print("ASSERT dirty_baseline: report and implement scenarios verified")


def case_title():
    invalid_titles = ("", " \t", None, 7, True, [], {}, "a\rb", "a\nb", "a\u2028b", "a\u2029b", "😀" * 81)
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
        for objective, expected in ((wrapped, "修复 API #3"), ("😀" * 41, "😀" * 39 + "…"),
                                    ("😀" * 40, "😀" * 40),
                                    ("## Task Objective\n\n## 修复登录 1.1", "修复登录 1.1"),
                                    ("## Task Objective\n\n## Collected Git Diff\npatch", "job")):
            result, receipt = run_runner(runner, cwd, base_spec(objective=objective), bin_dir, env)
            assert result.returncode == 0, result.stderr
            assert prompt_log.read_text().splitlines()[0] == "[车道] " + expected

        result, receipt = run_runner(runner, cwd, base_spec(), bin_dir, env)
        assert result.returncode == 0, result.stderr
        prompt = prompt_log.read_text()
        assert prompt.startswith("[车道] exercise the runner contract\n\nSTUB LANE PREAMBLE\n\n")
        assert "# Objective" in prompt
        assert prompt.index("STUB LANE PREAMBLE") < prompt.index("# Objective")
        prompt_log.unlink()
        if call_log.exists():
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
            assert neg_res.returncode != 0 and neg_rec["error_class"] == "empty_report" and neg_rec["verdict"] is None, (bad_opening, neg_rec)
            assert "first non-empty line" in neg_rec["reason"], neg_rec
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

        res, rec = run_runner(runner, cwd, base_spec(resume_session_id="sess-1"), bin_dir, env)
        assert res.returncode != 0 and rec["error_class"] == "spec_invalid", rec
        assert "allow_stale_reuse_reason" in (rec.get("next_action") or ""), rec
        assert not call_log.exists()

        seed_prior_receipt(cwd, "sess-1", age_sec=3700)
        res, rec = run_runner(runner, cwd, base_spec(resume_session_id="sess-1"), bin_dir, env)
        assert res.returncode != 0 and rec["error_class"] == "spec_invalid", rec
        assert "reuse window" in (rec.get("reason") or ""), rec
        assert not call_log.exists()

        res, rec = run_runner(
            runner, cwd,
            base_spec(resume_session_id="sess-1", allow_stale_reuse_reason="continue interrupted patch"),
            bin_dir, env,
        )
        assert res.returncode == 0 and rec["error_class"] == "complete", (res.stderr, rec)
        assert rec["allow_stale_reuse_reason"] == "continue interrupted patch"

        seed_prior_receipt(cwd, "sess-fresh", age_sec=60)
        res, rec = run_runner(runner, cwd, base_spec(resume_session_id="sess-fresh"), bin_dir, env)
        assert res.returncode == 0 and rec["error_class"] == "complete", (res.stderr, rec)
    print("ASSERT session reuse window: missing/stale blocked spawn-free; fresh and allow_stale_reuse_reason allowed")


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
        cooldown_file = home_dir / ".gemini-advisor" / "cooldown.json"
        assert cooldown_file.is_file(), cooldown_file

        # Even once codex is placed on PATH, active cooldown short-circuits without spawning codex unless --force is passed.
        fake_codex(bin_dir)
        res2, rec2 = run_runner(runner, cwd, base_spec(), bin_dir, env)
        assert res2.returncode != 0 and rec2["error_class"] == "codex_unavailable", rec2
        assert "cooldown" in (rec2.get("reason") or ""), rec2
        assert "--force" in (rec2.get("next_action") or ""), rec2
        assert not call_log.exists(), "cooldown still probed codex on PATH"

        res3, rec3 = run_runner(
            runner, cwd, base_spec(), bin_dir, env,
            extra_args=["--force"],
        )
        assert res3.returncode == 0 and rec3["error_class"] == "complete", (res3.stderr, rec3)
        assert rec3["reason"] is None and rec3["next_action"] is None, rec3

        assert not (home_dir / ".gemini-advisor" / "telemetry.jsonl").exists()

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
            capture_output=True, text=True, env={**os.environ, "HOME": tmp},
        )
        assert bad_cleanup.returncode != 0 and victim.exists(), "missing --spec deleted --cleanup-file target"

        valid_spec_path = Path(tmp) / "unowned-spec.json"
        valid_spec_path.write_text(json.dumps(base_spec(scene="check")), encoding="utf-8")
        unowned_cleanup = subprocess.run(
            [NODE, str(runner), "--spec", str(valid_spec_path), "--cwd", str(cwd), "--cleanup-file", str(victim)],
            capture_output=True, text=True, env={**os.environ, "HOME": tmp, "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"},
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
                title="Review\n3",
                objective=f"Inspect diff at: {owned_diff}",
            )), encoding="utf-8")
            owned_res = subprocess.run(
                [NODE, str(runner), "--spec", str(bad_title_spec_path), "--cwd", str(cwd), "--cleanup-file", str(owned_diff)],
                capture_output=True, text=True, env={**os.environ, "HOME": tmp, "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"},
            )
            assert owned_res.returncode != 0 and not owned_diff.exists(), "owned temp diff leaked on spec_invalid"
        finally:
            owned_diff.unlink(missing_ok=True)

        # Verify collectReviewDiff skips symlinks outside workspace but fails loud on unreadable untracked files.
        diff_repo = Path(tmp) / "diffrepo"
        diff_repo.mkdir()
        subprocess.run(["git", "init", "-q", str(diff_repo)], check=True)
        outside_secret = Path(tmp) / "outside_secret.txt"
        outside_secret.write_text("SECRET_OUTSIDE", encoding="utf-8")
        (diff_repo / "escape.txt").symlink_to(outside_secret)
        locked_dir = diff_repo / "locked"
        locked_dir.mkdir()
        (locked_dir / "file.txt").write_text("data", encoding="utf-8")
        fake_git_dir = Path(tmp) / "fake_git_bin"
        fake_git_dir.mkdir()
        git_stub = fake_git_dir / "git"
        git_stub.write_text(
            "#!/bin/sh\n"
            "for arg in \"$@\"; do\n"
            "  if [ \"$arg\" = \"--others\" ]; then\n"
            "    printf 'escape.txt\\0locked/file.txt\\0'\n"
            "    exit 0\n"
            "  fi\n"
            "done\n"
            "exec \"$REAL_GIT\" \"$@\"\n",
            encoding="utf-8",
        )
        git_stub.chmod(0o755)
        diff_env = {**os.environ, "REAL_GIT": shutil.which("git"), "PATH": f"{fake_git_dir}:{os.environ.get('PATH', '')}"}
        sym_only_res = subprocess.run(
            [NODE, "--input-type=module", "-e",
             "import { collectReviewDiff } from %r;"
             "const out = await collectReviewDiff({ diagnostic() {} }, %r, 'HEAD');"
             "console.log(JSON.stringify(out));" % (str(common_mod), str(diff_repo))],
            capture_output=True, text=True, env=diff_env,
        )
        assert sym_only_res.returncode == 0, sym_only_res.stderr
        assert "SECRET_OUTSIDE" not in sym_only_res.stdout

        if os.name == "posix" and hasattr(os, "geteuid") and os.geteuid() != 0:
            locked_dir.chmod(0o000)
            try:
                err_diff = subprocess.run(
                    [NODE, "--input-type=module", "-e",
                     "import { collectReviewDiff } from %r;"
                     "await collectReviewDiff({ diagnostic() {} }, %r, 'HEAD');" % (str(common_mod), str(diff_repo))],
                    capture_output=True, text=True, env=diff_env,
                )
                assert err_diff.returncode != 0 and "cannot inspect untracked file locked/file.txt" in err_diff.stderr, (err_diff.returncode, err_diff.stderr)
            finally:
                locked_dir.chmod(0o755)
    print("ASSERT cooldown/force/diagnostics: cooldown short-circuit + --force + max_idle_ms + truncateMarkdown")


CASES = [
    ("routing profile parser", case_routing_profile_parser),
    ("runner routing", case_runner_routing),
    ("route validation", case_route_validation),
    ("mode validation", case_mode_validation),
    ("report and implement modes", case_report_and_implement_modes),
    ("runner owns verification list", case_runner_owns_verification_list),
    ("verification output log", case_verification_output_log),
    ("empty report", case_empty_report),
    ("dirty baseline", case_dirty_baseline),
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
