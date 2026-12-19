#!/usr/bin/env python3
"""Offline regressions for inherited pipes after a codex lane process exits."""
import json
import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from test_runner_contract import (
    NODE, base_spec, copy_runner, fake_git, fake_report_cli, process_is_running, run_runner,
    write_executable,
)


def case_direct_prompt():
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_git(bin_dir)
        fake_report_cli(bin_dir)
        runner = copy_runner(tmp)
        cwd = Path(tmp) / "work"
        prompt = Path(tmp) / "prompt"
        objective = "Review\n" + "检查😀" * 20000
        result, receipt = run_runner(runner, cwd, base_spec(scene="check", objective=objective), bin_dir, {
            "TMPDIR": str(Path(tmp) / "missing"), "CALL_LOG": str(Path(tmp) / "calls"),
            "PROMPT_LOG": str(prompt),
        })
        assert result.returncode == 0, (receipt, result.stderr)
        assert objective in prompt.read_text(encoding="utf-8")
    print("ASSERT large UTF-8 prompt delivered without a writable temporary directory")


def case_inherited_pipes(mode="inherited"):
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_git(bin_dir)
        write_executable(bin_dir, "codex", '''#!/usr/bin/env python3
import json, os, signal, subprocess, sys, time
from pathlib import Path
args = sys.argv[1:]
if args == ["--version"]:
    raise SystemExit(0)
sys.stdin.read()
mode = os.environ["PIPE_MODE"]
late = {"type": "item.completed", "item": {"type": "agent_message", "text": "tail report"}}
child_code = ("import time; time.sleep(0.2); print(%r, flush=True)" % json.dumps(late)
              if mode == "drain" else "import time; time.sleep(60)")
descendant = subprocess.Popen(
    [sys.executable, "-c", child_code],
    stdin=subprocess.DEVNULL, start_new_session=True,
    **({"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
       if os.environ["PIPE_MODE"] == "redirected" else {}),
)
Path(os.environ["PIDS"]).write_text(json.dumps([os.getpid(), descendant.pid]))
if mode == "kill_failed":
    time.sleep(60)
    raise SystemExit(0)
print(json.dumps({"type": "thread.started", "thread_id": "pipe-session"}))
print(json.dumps({"type": "turn.completed"}))
sys.stdout.flush()
if mode == "interrupt":
    os.kill(os.getppid(), signal.SIGTERM)
if mode in ("timeout", "idle", "interrupt"):
    time.sleep(60)
raise SystemExit(7 if mode == "nonzero" else 0)
''')
        runner = copy_runner(tmp, "run-codex.mjs")
        env_extra = {"PIDS": str(Path(tmp) / "pids.json"), "PIPE_MODE": mode}
        if mode == "kill_failed":
            preload = Path(tmp) / "kill-failed.cjs"
            preload.write_text("process.kill = () => true;\n", encoding="utf-8")
            env_extra["NODE_OPTIONS"] = "--require=" + str(preload)
            runner.write_text(runner.read_text().replace(
                "const SESSION_TIMEOUT_MS = 30_000;", "const SESSION_TIMEOUT_MS = 100;",
            ))
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        pids_path = Path(tmp) / "pids.json"
        try:
            started = time.monotonic()
            result, receipt = run_runner(
                runner, cwd,
                base_spec(
                    scene="check" if mode == "drain" else "work",
                    model="gpt-6.3-astra",
                    effort="medium" if mode == "kill_failed" else "high",
                    **({"escalate_reason": "lifecycle pipe test"} if mode != "kill_failed" else {}),
                    **({"timeout_sec": 0.3} if mode == "timeout" else {}),
                    **({"idle_timeout_sec": 0.3} if mode == "idle" else {}),
                    **({"timeout_sec": 0.5, "idle_timeout_sec": 0.3}
                       if mode in ("inherited", "nonzero") else {}),
                    **({"mode": "report", "verification": []} if mode == "drain" else
                       {"verification": ["echo verified"]}),
                ),
                bin_dir, env_extra,
                pending=True, timeout=12 if mode == "kill_failed" else 6,
            )
            elapsed = time.monotonic() - started
            expected = {
                "timeout": "timeout", "idle": "idle_timeout", "interrupt": "interrupted",
                "nonzero": "codex_failed", "kill_failed": "preparation_stalled",
            }.get(mode, "complete")
            assert (result.returncode == 0) == (expected == "complete"), (result.stderr, receipt)
            assert receipt["error_class"] == expected, receipt
            assert receipt["model_used"] == "gpt-6.3-astra", receipt
            assert receipt["effort"] == ("medium" if mode == "kill_failed" else "high"), receipt
            if mode == "kill_failed":
                assert "process" in (receipt.get("next_action") or "").lower(), receipt
            if mode == "nonzero":
                assert receipt["exit_status"] == 7, receipt
            elif expected == "complete":
                assert receipt["exit_status"] == 0, receipt
            if mode in ("timeout", "idle", "interrupt", "kill_failed"):
                assert receipt["verification"] == [], receipt
                assert receipt["fallback_reason"] is None, receipt
            if mode == "drain":
                assert receipt["report"] == "tail report", receipt
                assert receipt["end_to_close_ms"] >= 150, receipt
            elif mode != "redirected":
                assert receipt["end_to_close_ms"] is None, receipt
                assert "cleanup deadline reached" in result.stderr, result.stderr
            assert elapsed < (9 if mode == "kill_failed" else 5), elapsed
            if mode == "kill_failed":
                assert elapsed >= 7, elapsed
                assert "exit observed: false" in result.stderr, result.stderr
            parent, descendant = json.loads(pids_path.read_text())
            assert process_is_running(parent) == (mode == "kill_failed"), parent
            assert process_is_running(descendant) == (mode != "drain"), descendant
            assert (cwd / ".gemini-advisor/pending/job.json").exists() == (expected != "complete")
            receipts = list((cwd / ".gemini-advisor/receipts").glob("*.json"))
            assert len(receipts) == 1 and json.loads(receipts[0].read_text()) == receipt
            assert list((cwd / ".gemini-advisor/running").glob("*")) == []
            print("PASS pipes: codex %s completed in %.2fs" % (mode, elapsed))
        except subprocess.TimeoutExpired:
            parent, descendant = json.loads(pids_path.read_text())
            print("OBSERVED codex %s: parent_alive=%s descendant_alive=%s" % (
                mode, process_is_running(parent), process_is_running(descendant),
            ))
            raise
        finally:
            if pids_path.exists():
                for pid in json.loads(pids_path.read_text()):
                    if process_is_running(pid):
                        os.kill(pid, signal.SIGKILL)


def case_auxiliary_pipes(stage):
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fixture = '''#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
name = Path(sys.argv[0]).name
preflight = sys.argv[1:] == ["--version"]
if (os.environ["STAGE"] == "preflight" and preflight) or name == os.environ["STAGE"]:
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        stdin=subprocess.DEVNULL, start_new_session=True,
    )
    with open(os.environ["PIDS"], "a") as handle:
        handle.write(str(child.pid) + "\\n")
if preflight:
    pass
elif name in ("verify", "verify_ok"):
    print("verification output")
    raise SystemExit(17 if name == "verify" else 0)
elif name == "codex":
    sys.stdin.read()
    print(json.dumps({"type": "thread.started", "thread_id": "aux-session"}))
    print(json.dumps({"type": "turn.completed"}))
'''
        for name in ("codex", "verify_ok", "verify"):
            write_executable(bin_dir, name, fixture)
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        pids_path = Path(tmp) / "pids"
        try:
            result, receipt = run_runner(
                runner, cwd,
                base_spec(verification=[stage] if stage.startswith("verify") else ["true"]),
                bin_dir, {"PIDS": str(pids_path), "STAGE": stage},
                pending=True, timeout=8,
            )
            expected = "verification_failed" if stage == "verify" else "complete"
            assert receipt["error_class"] == expected, (receipt, result.stderr)
            assert (result.returncode == 0) == (expected == "complete")
            assert "cleanup deadline reached" in result.stderr, result.stderr
            if stage.startswith("verify"):
                assert receipt["verification"][0]["exit_code"] == (17 if stage == "verify" else 0), receipt
                assert "verification output" in receipt["verification"][0]["output_tail"]
            assert pids_path.exists()
            assert all(process_is_running(int(pid)) for pid in pids_path.read_text().split())
            print("PASS auxiliary pipes: codex %s" % stage)
        finally:
            if pids_path.exists():
                for pid in map(int, pids_path.read_text().split()):
                    if process_is_running(pid):
                        os.kill(pid, signal.SIGKILL)


def case_sigint_grace(path, behaviour):
    with tempfile.TemporaryDirectory() as tmp:
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir()
        fake_git(bin_dir)
        write_executable(bin_dir, "codex", """#!/usr/bin/env python3
import json, os, signal, sys, time
from pathlib import Path
args = sys.argv[1:]
if args == ["--version"]:
    raise SystemExit(0)
log = Path(os.environ["SIGNAL_LOG"])
Path(os.environ["PIDS"]).write_text(json.dumps([os.getpid()]))
def on_sigint(*_):
    log.write_text("sigint\\n")
    if os.environ["BEHAVIOUR"] == "trap":
        time.sleep(2.5)
        log.write_text("sigint\\nexited\\n")
        os._exit(130)
signal.signal(signal.SIGINT, on_sigint)
sys.stdin.read()
print(json.dumps({"type": "thread.started", "thread_id": "grace-session"}), flush=True)
if os.environ["STOP_PATH"] == "interrupt":
    os.kill(os.getppid(), signal.SIGTERM)
time.sleep(60)
""")
        runner = copy_runner(tmp, "run-codex.mjs")
        cwd = Path(tmp) / "work"
        cwd.mkdir()
        pids_path = Path(tmp) / "pids.json"
        signal_log = Path(tmp) / "signal.log"
        try:
            started = time.monotonic()
            result, receipt = run_runner(
                runner, cwd,
                base_spec(
                    scene="work",
                    model="gpt-6.3-astra",
                    effort="medium",
                    **({"timeout_sec": 0.3} if path == "timeout" else {}),
                    **({"idle_timeout_sec": 0.3} if path == "idle" else {}),
                ),
                bin_dir,
                {"PIDS": str(pids_path), "SIGNAL_LOG": str(signal_log),
                 "BEHAVIOUR": behaviour, "STOP_PATH": path},
                pending=True, timeout=15,
            )
            elapsed = time.monotonic() - started
            expected = {"timeout": "timeout", "idle": "idle_timeout",
                        "interrupt": "interrupted"}[path]
            assert receipt["error_class"] == expected, (receipt, result.stderr)
            assert receipt["verification"] == [], receipt
            (pid,) = json.loads(pids_path.read_text())
            assert not process_is_running(pid), pid
            if behaviour == "trap":
                assert signal_log.exists(), "CLI never saw SIGINT"
                assert signal_log.read_text() == "sigint\nexited\n", signal_log.read_text()
                assert receipt["exit_status"] == 130, receipt
                assert "cleanup deadline reached" not in result.stderr, result.stderr
                assert elapsed < 5, elapsed
            else:
                assert signal_log.exists(), "CLI never saw SIGINT"
                assert signal_log.read_text() == "sigint\n", signal_log.read_text()
                assert receipt["exit_status"] is None, receipt
                assert elapsed >= 5, elapsed
            print("PASS sigint grace: codex %s %s exit_status=%s completed in %.2fs" % (
                path, behaviour, receipt["exit_status"], elapsed,
            ))
        finally:
            if pids_path.exists():
                for pid in json.loads(pids_path.read_text()):
                    if process_is_running(pid):
                        os.kill(pid, signal.SIGKILL)


def case_concurrent_work():
    with tempfile.TemporaryDirectory() as tmp:
        runner = copy_runner(tmp)
        cwd = Path(tmp) / "work"
        pending = cwd / ".gemini-advisor/pending"
        pending.mkdir(parents=True)
        fake_report_cli(Path(tmp))
        jobs = {}
        for name in ("one", "two"):
            spec = pending / (name + ".json")
            spec.write_text(json.dumps(base_spec(files=[name], verification=[
                "for i in 1 2 3 4 5; do test -f one && test -f two && exit 0; sleep 0.2; done; exit 1"
            ])))
            env = dict(os.environ, HOME=tmp, PATH=tmp + os.pathsep + os.environ["PATH"], WRITE_FILE=name,
                       CALL_LOG=str(cwd / "calls"), PROMPT_LOG=str(cwd / (name + ".prompt")))
            jobs[name] = subprocess.Popen([NODE, str(runner), "--cwd", str(cwd), "--spec", str(spec)],
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        for name, job in jobs.items():
            out, err = job.communicate(timeout=8)
            assert job.returncode == 0 and json.loads(out)["changed_files"] == [name], (out, err)
        assert not list(pending.iterdir())
    print("PASS concurrent non-Git work: disjoint changes and pending cleanup")


def main():
    case_concurrent_work()
    case_direct_prompt()
    failed = 0
    for mode in ("redirected", "inherited", "nonzero", "drain", "timeout", "idle",
                 "interrupt", "kill_failed"):
        try:
            case_inherited_pipes(mode)
        except Exception as error:
            failed += 1
            print("FAIL pipes: codex %s: %s: %s" % (mode, type(error).__name__, error))
    for path, behaviour in (("timeout", "trap"), ("idle", "trap"),
                            ("interrupt", "trap"), ("timeout", "ignore")):
        try:
            case_sigint_grace(path, behaviour)
        except Exception as error:
            failed += 1
            print("FAIL sigint grace: codex %s %s: %s: %s" % (path, behaviour, type(error).__name__, error))
    for stage in ("preflight", "verify_ok", "verify"):
        try:
            case_auxiliary_pipes(stage)
        except Exception as error:
            failed += 1
            print("FAIL auxiliary pipes: codex %s: %s: %s" % (stage, type(error).__name__, error))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
