#!/usr/bin/env python3
"""Process tests for the edit gate and shared hook fixtures."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HOOKS = Path(__file__).resolve().parents[1] / "plugins" / "gemini-advisor" / "hooks"
SELF = "Unit: fix-bug who=self basis=bounded patch"
WORK = "Unit: backend-api who=codex scene=work files=src/api/,main.py basis=backend"
TABLE = "Plan-ID: P1\n" + SELF + "\n" + WORK
APPROVE = "批准 P1"


def setup(tmp):
    repo = Path(tmp).resolve() / "repo"
    subprocess.run(["git", "init", "-q", repo], check=True)
    (repo / ".gemini-advisor" / "receipts").mkdir(parents=True)
    (repo.parent / "transcript.jsonl").write_text("", encoding="utf-8")
    return repo


def transcript(repo, *messages, stamp=None):
    stamp = stamp or datetime.now(timezone.utc).isoformat()
    rows = []
    for step, message in enumerate(messages):
        row = {"step_index": step, "created_at": stamp, "content": message}
        if message.startswith(("批准", "撤销", "豁免验收", "next task")):
            row.update(type="USER_INPUT", source="USER_EXPLICIT")
        else:
            row.update(type="PLANNER_RESPONSE")
        rows.append(json.dumps(row))
    (repo.parent / "transcript_full.jsonl").write_text("\n".join(rows), encoding="utf-8")


def run_hook(repo, call, *, warning="", git=True, **fields):
    payload = {"hookEventName": "PreToolUse", "conversationId": "c1", "rootConversationId": "c1",
               "cwd": str(repo), "workspacePaths": [str(repo)], "toolCall": call,
               "transcriptPath": str(repo.parent / "transcript.jsonl"), **fields}
    env = dict(os.environ, HOME=str(repo.parent), USERPROFILE=str(repo.parent))
    if not git:
        env["PATH"] = str(repo.parent / "empty")
    hook = "plan-gate.py" if call["name"] == "exit_plan_mode" else "edit-gate.py"
    res = subprocess.run([sys.executable, "-X", "utf8", HOOKS / hook], cwd=repo, env=env,
                         input=json.dumps(payload), capture_output=True, encoding="utf-8")
    assert res.returncode == 0, res.stderr
    assert (warning in res.stderr if warning else not res.stderr), res.stderr
    result = json.loads(res.stdout)
    assert isinstance(result["reason"], str), result
    return result


def check(result, reason=""):
    assert result["decision"] == ("deny" if reason else "allow"), result
    assert reason in result["reason"], result


def edit(repo, path="app.py", *, tool="write_file", **fields):
    target = str(repo / path) if isinstance(path, str) and path else path
    return run_hook(repo, {"name": tool, "args": {"Path": target}}, **fields)


def exemptions(repo):
    for path in ("", None, 42, "../outside.py", ".scratch/spec.md", "docs/adr/0005.md",
                 "docs/agents/guide.md", ".memory/note.md", ".trellis/task.md",
                 ".gemini-advisor/pending/p.json", "AGENTS.md", "CONTEXT.md", "GEMINI.md"):
        check(edit(repo, path))
    check(edit(repo, conversationId="child"))
    check(edit(repo, str(Path(tempfile.gettempdir()) / "scratch-probe.txt"),
               workspacePaths=[tempfile.gettempdir()]))
    check(edit(repo, "src/temp/helper.py"), "Plan-ID:")
    check(edit(repo, transcriptPath=str(repo.parent / "missing"), warning="Cannot read transcript"))


def approvals(repo):
    transcript(repo, SELF)
    first = edit(repo)
    check(first, "Plan-ID:")
    assert "end the turn" in first["reason"] and "批准 <编号>" in first["reason"], first
    assert edit(repo) == first
    transcript(repo, APPROVE, TABLE)
    check(edit(repo), "Plan-ID:")
    transcript(repo, TABLE, APPROVE)
    check(edit(repo, tool="edit_file"))
    check(edit(repo, git=False, warning="Cannot collect session changes"))
    transcript(repo, TABLE, APPROVE, "撤销 P1")
    check(edit(repo, git=False, warning="Cannot collect session changes"), "Plan-ID:")
    transcript(repo, TABLE, APPROVE, "Plan-ID: P1\n" + SELF, APPROVE)
    check(edit(repo), "new Plan-ID")
    transcript(repo, TABLE, APPROVE, "Plan-ID: P2\n" + SELF)
    check(edit(repo), "Plan-ID:")
    for unit in ("Unit: api who=codex scene=work basis=backend", "Unit: ui who=swarm basis=ui"):
        transcript(repo, "Plan-ID: P1\n" + SELF + "\n" + unit, APPROVE)
        check(edit(repo), "Plan-ID:")


def delegation(repo):
    (repo / "src").mkdir()
    transcript(repo, TABLE, APPROVE)
    check(edit(repo, "main.py"), "main.py belongs to a delegated unit")
    check(edit(repo, "src/api/x.py", cwd=str(repo / "src")), "src/api/x.py belongs to a delegated unit")
    check(edit(repo, "src/api2/x.py"))
    transcript(repo, "Plan-ID: P1\nUnit: survey who=self basis=readonly", APPROVE)
    check(edit(repo), "no coding unit")
    transcript(repo, "Plan-ID: P1\n" + WORK + "\nUnit: ui who=swarm files=ui/ basis=ui", APPROVE)
    check(edit(repo), "no coding unit")
    check(edit(repo, "src/api/x.py"), "delegated unit")
    receipt = {"scene": "work", "error_class": "complete", "finished_at": "2099-01-01T00:00:00Z",
               "spec_hash": "work", "spec_files": ["src/api/"],
               "changed_files": ["src/api/x.py", "ui/y.py", "app.py"]}
    (repo / ".gemini-advisor/receipts/work.json").write_text(json.dumps(receipt), encoding="utf-8")
    check(edit(repo, "src/api/x.py"))
    check(edit(repo, "src/api/z.py"), "delegated unit")
    # Receipts whose declared files miss the unit, or declare none, belong to other tasks.
    for name, files in (("other", ["other/"]), ("blank", [])):
        other = dict(receipt, spec_hash=name, spec_files=files, changed_files=["src/api/z.py"])
        (repo / f".gemini-advisor/receipts/{name}.json").write_text(json.dumps(other), encoding="utf-8")
        check(edit(repo, "src/api/z.py"), "delegated unit")
    check(edit(repo, "ui/y.py"), "delegated unit")
    check(edit(repo), "no coding unit")


def closure(repo):
    transcript(repo, TABLE, APPROVE, "next task")
    check(edit(repo))
    (repo / "app.py").write_bytes(b"change")
    oid = subprocess.check_output(["git", "hash-object", "app.py"], cwd=repo, text=True).strip()
    key = os.path.normcase(str(repo)).replace("\\", "/")
    entry = {"base": None, "files": {"app.py": {"worktree": oid, "index": None}}}
    receipt = {"scene": "review", "error_class": "complete", "verdict": "ACCEPT", "blocking_count": 0,
               "finished_at": "2099-01-01T00:00:00Z", "coverage_snapshot": {"repos": {key: entry}}}
    path = repo / ".gemini-advisor/receipts/review.json"
    path.write_text(json.dumps(receipt), encoding="utf-8")
    check(edit(repo, "next.py"), "run git commit directly")
    path.unlink()
    check(edit(repo, "next.py"), "run git commit directly")
    state, = (repo / ".gemini-advisor/state/sessions").glob("*.json")
    assert json.loads(state.read_text(encoding="utf-8"))["closed_plans"] == ["P1"]
    state.write_text("{", encoding="utf-8")
    check(edit(repo, warning="Moved corrupt session state"), "Plan-ID:")
    transcript(repo, "Plan-ID: P2\n" + SELF, "批准 P2")
    check(edit(repo))


def rebuilt_at_session_start(repo):
    transcript(repo, TABLE, APPROVE, stamp="2000-01-01T00:00:00Z")
    payload = {"hookEventName": "SessionStart", "conversationId": "c1", "rootConversationId": "c1",
               "cwd": str(repo), "workspacePaths": [str(repo)],
               "transcriptPath": str(repo.parent / "transcript.jsonl")}
    env = dict(os.environ, HOME=str(repo.parent), USERPROFILE=str(repo.parent), GEMINI_ADVISOR_SKIP_CARD="1")
    subprocess.run([sys.executable, "-X", "utf8", HOOKS / "session-start.py"], input=json.dumps(payload),
                   env=env, cwd=repo, capture_output=True, encoding="utf-8", check=True)
    state, = (repo / ".gemini-advisor/state/sessions").glob("*.json")
    assert json.loads(state.read_text(encoding="utf-8"))["baseline_source"] == "session_start"
    # A lost state rebuilt by SessionStart after compaction voids earlier approvals.
    check(edit(repo), "Plan-ID:")


def without_git(repo):
    transcript(repo, TABLE, APPROVE)
    check(edit(repo, git=False, warning="Cannot collect session changes"))
    transcript(repo, TABLE, APPROVE, "豁免验收")
    check(edit(repo, git=False, warning="Cannot save session state"), "run git commit directly")
    assert not list((repo / ".gemini-advisor/state").rglob("*.json"))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        without_git(setup(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        rebuilt_at_session_start(setup(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        repo = setup(tmp)
        transcript(repo, TABLE, APPROVE, stamp="2000-01-01T00:00:00Z")
        exemptions(repo)
        approvals(repo)
        delegation(repo)
        closure(repo)
    print("PASS edit-gate exemptions, approval order, retries, delegation, returned files, closure and recovery")


if __name__ == "__main__":
    main()
