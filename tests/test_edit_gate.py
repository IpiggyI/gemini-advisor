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
    check(edit(repo, ".other-advisor/running/" + "a" * 64 + ".json"))
    check(edit(repo, str(Path(tempfile.gettempdir()) / "scratch-probe.txt"),
               workspacePaths=[tempfile.gettempdir()]))
    check(edit(repo, "src/temp/helper.py"), "Plan-ID:")
    check(edit(repo, transcriptPath=str(repo.parent / "missing"), warning="Cannot read transcript"), "Plan-ID:")


def approvals(repo):
    transcript(repo)
    first = edit(repo)
    check(first, "Plan-ID:")
    assert "end the turn" in first["reason"] and "批准 <编号>" in first["reason"], first
    assert edit(repo) == first
    transcript(repo, SELF)
    check(edit(repo))
    transcript(repo, APPROVE, TABLE)
    check(edit(repo), "Plan-ID:")
    transcript(repo, TABLE, APPROVE)
    check(edit(repo, tool="edit_file"))
    check(edit(repo, git=False))
    transcript(repo, TABLE, APPROVE, "撤销 P1")
    check(edit(repo, git=False), "Plan-ID:")
    transcript(repo, TABLE, APPROVE, "Plan-ID: P1\n" + SELF, APPROVE)
    check(edit(repo), "new Plan-ID")
    transcript(repo, TABLE, APPROVE, "Plan-ID: P2\n" + SELF)
    check(edit(repo), "Plan-ID:")
    for unit in ("Unit: api who=codex scene=work basis=backend", "Unit: ui who=swarm basis=ui"):
        transcript(repo, "Plan-ID: P1\n" + SELF + "\n" + unit, APPROVE)
        check(edit(repo))


def write_rows(repo, *rows):
    stamp = datetime.now(timezone.utc).isoformat()
    payload = []
    for step, row in enumerate(rows):
        entry = {"step_index": step, "created_at": stamp, **row}
        payload.append(json.dumps(entry, ensure_ascii=False))
    (repo.parent / "transcript_full.jsonl").write_text("\n".join(payload), encoding="utf-8")


def small_edit_channel(repo):
    # Omitted transcriptPath denies even with no other errors.
    payload = {"hookEventName": "PreToolUse", "conversationId": "c1", "rootConversationId": "c1",
               "cwd": str(repo), "workspacePaths": [str(repo)],
               "toolCall": {"name": "write_file", "args": {"Path": str(repo / "app.py")}}}
    res = subprocess.run([sys.executable, "-X", "utf8", HOOKS / "edit-gate.py"], cwd=repo,
                         env=dict(os.environ, HOME=str(repo.parent), USERPROFILE=str(repo.parent)),
                         input=json.dumps(payload), capture_output=True, encoding="utf-8")
    assert res.returncode == 0 and json.loads(res.stdout)["decision"] == "deny", res.stdout

    # Strict single-line small-edit validation rejects loose core-compatible forms.
    for bad in (
        "",
        "Unit: who=self basis=fix",
        "Unit: fix who=self basis=",
        "Unit: survey who=self basis=readonly",
        WORK,
        "Unit: ui who=swarm basis=ui",
        SELF + "\n" + WORK,
        "| Unit | Who | Basis |\n| --- | --- | --- |\n| fix | self | copy |",
        "Unit: x who=self basis=patch who=codex",
        SELF + "\nUnit: broken",
        "```md\n" + SELF + "\n```",
        "Plan-ID: bad\n" + SELF,
        "Plan: complex\n## 一致结论\n## 采纳增量\n## 代码核验排除项\n## 待拍板分歧\n" + SELF,
    ):
        transcript(repo, bad)
        check(edit(repo), "Plan-ID:")

    # Unapproved Plan-ID table before or after a small-edit line denies the whole turn.
    transcript(repo, "Plan-ID: P2\n" + SELF, SELF)
    check(edit(repo), "Plan-ID:")
    transcript(repo, SELF, "Plan-ID: P2\n" + SELF)
    check(edit(repo), "Plan-ID:")

    # Revoke in the same user turn blocks small edit.
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "撤销 P1；改个文案"},
        {"type": "PLANNER_RESPONSE", "content": SELF},
    )
    check(edit(repo), "Plan-ID:")

    # Orchestrator exit_plan_mode handoff: succeeds on Plan mode is off., persists across SYSTEM_MESSAGE and compaction, expires on next USER_INPUT.
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix typo"},
        {"type": "PLANNER_RESPONSE", "content": "", "tool_calls": [{"name": "exit_plan_mode", "args": {"plan": SELF}}]},
        {"type": "GENERIC", "status": "DONE", "content": "Plan mode is off."},
        {"type": "SYSTEM_MESSAGE", "source": "SYSTEM", "content": "Plan mode is off: execute now."},
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "# Resuming from a compaction"},
    )
    check(edit(repo))
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix typo"},
        {"type": "PLANNER_RESPONSE", "content": "", "tool_calls": [{"name": "exit_plan_mode", "args": {"plan": SELF}}]},
        {"type": "GENERIC", "status": "DONE", "content": "Plan mode is off."},
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "next task"},
    )
    check(edit(repo), "Plan-ID:")

    # Rejected or unresolved exit_plan_mode denies even if PLANNER_RESPONSE content repeated SELF.
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix typo"},
        {"type": "PLANNER_RESPONSE", "content": SELF, "tool_calls": [{"name": "exit_plan_mode", "args": {"plan": SELF}}]},
        {"type": "GENERIC", "status": "ERROR", "error": "denied", "content": "Encountered error in step execution"},
    )
    check(edit(repo), "Plan-ID:")
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix typo"},
        {"type": "PLANNER_RESPONSE", "content": SELF, "tool_calls": [{"name": "exit_plan_mode", "args": {"plan": SELF}}]},
    )
    check(edit(repo), "Plan-ID:")

    # B1 (P9): Two distinct small-edit declarations across separate assistant messages in one turn deny both; idempotent repeat allows.
    unit_a = "Unit: first who=self files=a.md basis=copy fix"
    unit_b = "Unit: second who=self files=b.md basis=copy fix"
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix copy"},
        {"type": "PLANNER_RESPONSE", "content": unit_a},
        {"type": "PLANNER_RESPONSE", "content": unit_b},
    )
    check(edit(repo, "a.md"), "Plan-ID:")
    check(edit(repo, "b.md"), "Plan-ID:")
    # B2 (P10): Two Unit lines inside a single assistant message or exit_plan_mode plan poison the turn even if one is repeated later.
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix copy"},
        {"type": "PLANNER_RESPONSE", "content": unit_a + "\n" + unit_b},
        {"type": "PLANNER_RESPONSE", "content": unit_a},
    )
    check(edit(repo, "a.md"), "Plan-ID:")
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix copy"},
        {"type": "PLANNER_RESPONSE", "content": "", "tool_calls": [
            {"name": "exit_plan_mode", "args": {"plan": unit_a + "\n" + unit_b}}
        ]},
        {"type": "GENERIC", "status": "DONE", "content": "Plan mode is off."},
        {"type": "PLANNER_RESPONSE", "content": unit_a},
    )
    check(edit(repo, "a.md"), "Plan-ID:")
    # B2 (P11): mixed content + exit_plan_mode still checks content for multiple or conflicting Unit lines.
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix copy"},
        {"type": "PLANNER_RESPONSE", "content": unit_a + "\n" + unit_b, "tool_calls": [
            {"name": "exit_plan_mode", "args": {"plan": unit_a}}
        ]},
        {"type": "GENERIC", "status": "DONE", "content": "Plan mode is off."},
        {"type": "PLANNER_RESPONSE", "content": unit_a},
    )
    check(edit(repo, "a.md"), "Plan-ID:")
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix copy"},
        {"type": "PLANNER_RESPONSE", "content": unit_a, "tool_calls": [
            {"name": "exit_plan_mode", "args": {"plan": unit_b}}
        ]},
        {"type": "GENERIC", "status": "DONE", "content": "Plan mode is off."},
    )
    check(edit(repo, "b.md"), "Plan-ID:")
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix copy"},
        {"type": "PLANNER_RESPONSE", "content": unit_a},
        {"type": "PLANNER_RESPONSE", "content": unit_a},
    )
    check(edit(repo, "a.md"))

    # Optional files= constrains edit target when specified.
    transcript(repo, "Unit: label who=self files=docs/a.md basis=copy fix")
    check(edit(repo, "docs/a.md"))
    check(edit(repo, "docs/b.md"), "Plan-ID:")

    # Cross-plan active work locks (file, dir, glob, Windows case) and unreadable pending block small edits.
    pending_dir = repo / ".gemini-advisor/pending"
    pending_dir.mkdir(exist_ok=True)
    running_dir = repo / ".gemini-advisor/running"
    running_dir.mkdir(exist_ok=True)
    import hashlib
    spec_bytes = json.dumps({
        "scene": "work", "plan_id": "P2", "files": ["src/api/", "lib/mod.py", "cfg/*.yml"],
    }).encode("utf-8")
    spec_path = pending_dir / "other-plan.json"
    spec_path.write_bytes(spec_bytes)
    digest = hashlib.sha256(spec_bytes).hexdigest()
    (running_dir / f"{digest}.json").touch()
    transcript(repo, SELF)
    check(edit(repo, "src/api/x.py"), "Plan-ID:")
    check(edit(repo, "lib/mod.py"), "Plan-ID:")
    check(edit(repo, "cfg/app.yml"), "Plan-ID:")
    check(edit(repo, "app.py"))
    spec_path.unlink()
    (running_dir / f"{digest}.json").unlink()
    # Unreadable pending spec blocks small edit fail-closed.
    bad_pending = pending_dir / "corrupt.json"
    bad_pending.write_text("{broken", encoding="utf-8")
    check(edit(repo, "app.py"), "Plan-ID:")
    bad_pending.unlink()

    # Windows case folding against cross-plan active work lock via host helper directly.
    sys.path.insert(0, str(HOOKS))
    import gemini_adapter
    assert not gemini_adapter.small_edit_allowed(
        {"windows": True, "evidence_errors": []},
        {"transcript_ok": True, "pending_error": False, "revoked_in_turn": False,
         "has_plan_table": False, "confirmed_unit": {"name": "f", "who": "self", "scene": None, "readonly": False, "files": []},
         "work_locks": ["src/api/"]},
        target="SRC/API/X.PY",
    )

    # Closed table without new turn/declaration stays closed; new user turn with fresh SELF allows.
    transcript(repo, TABLE, APPROVE, "豁免验收")
    check(edit(repo), "run git commit directly")
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "批准 P1"},
        {"type": "PLANNER_RESPONSE", "content": TABLE},
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "next task"},
        {"type": "PLANNER_RESPONSE", "content": SELF},
    )
    check(edit(repo))
    # Even a closed cycle from earlier turn followed by fresh user turn + SELF allows.
    write_rows(
        repo,
        {"type": "PLANNER_RESPONSE", "content": TABLE},
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "批准 P1"},
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "豁免验收"},
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "next task"},
        {"type": "PLANNER_RESPONSE", "content": SELF},
    )
    check(edit(repo))

    # Multi-tool handoff: read_file precedes exit_plan_mode in the same PLANNER_RESPONSE.
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix typo"},
        {"type": "PLANNER_RESPONSE", "content": "", "tool_calls": [
            {"name": "read_file", "args": {"Path": "README.md"}},
            {"name": "exit_plan_mode", "args": {"plan": SELF}},
        ]},
        {"type": "GENERIC", "status": "DONE", "content": "file contents"},
    )
    check(edit(repo), "Plan-ID:")
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix typo"},
        {"type": "PLANNER_RESPONSE", "content": "", "tool_calls": [
            {"name": "read_file", "args": {"Path": "README.md"}},
            {"name": "exit_plan_mode", "args": {"plan": SELF}},
        ]},
        {"type": "GENERIC", "status": "DONE", "content": "file contents"},
        {"type": "GENERIC", "status": "DONE", "content": "Plan mode is off."},
    )
    check(edit(repo))

    # Post-ACCEPT same-turn tampering stays denied; next user turn with fresh SELF allows.
    (repo / "app.py").write_bytes(b"v1")
    accept_digest = hashlib.sha256(b"v1").hexdigest()
    accept_receipt = {
        "scene": "review", "producer": "codex", "error_class": "complete",
        "verdict": "ACCEPT", "blocking_count": 0, "spec_hash": "9" * 64,
        "plan_id": "P1", "review_files": ["app.py"], "review_sha256": {"app.py": accept_digest},
        "review_frozen_at": "2026-01-02T00:00:00Z", "finished_at": "2026-01-03T00:00:00Z",
    }
    (repo / ".gemini-advisor/receipts/accept-p1.json").write_text(json.dumps(accept_receipt), encoding="utf-8")
    single_table = "Plan-ID: P1\n" + SELF
    (repo.parent / "transcript_full.jsonl").write_text("\n".join([
        json.dumps({"step_index": 0, "created_at": "2026-01-01T00:00:00Z", "type": "PLANNER_RESPONSE", "content": single_table}),
        json.dumps({"step_index": 1, "created_at": "2026-01-01T00:00:01Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": APPROVE}),
        json.dumps({"step_index": 2, "created_at": "2026-01-01T00:00:02Z", "type": "PLANNER_RESPONSE", "content": SELF}),
    ]), encoding="utf-8")
    check(edit(repo, "app.py"), "run git commit directly")
    # B1 (P10): approval in turn 1, ACCEPT completes in turn 2 -> small edit later in turn 2 still stays denied; turn 3 allows.
    (repo.parent / "transcript_full.jsonl").write_text("\n".join([
        json.dumps({"step_index": 0, "created_at": "2026-01-01T00:00:00Z", "type": "PLANNER_RESPONSE", "content": single_table}),
        json.dumps({"step_index": 1, "created_at": "2026-01-01T00:00:01Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": APPROVE}),
        json.dumps({"step_index": 2, "created_at": "2026-01-02T00:00:00Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "continue review"}),
        json.dumps({"step_index": 3, "created_at": "2026-01-03T00:00:01Z", "type": "PLANNER_RESPONSE", "content": SELF}),
    ]), encoding="utf-8")
    check(edit(repo, "app.py"), "run git commit directly")
    (repo.parent / "transcript_full.jsonl").write_text("\n".join([
        json.dumps({"step_index": 0, "created_at": "2026-01-01T00:00:00Z", "type": "PLANNER_RESPONSE", "content": single_table}),
        json.dumps({"step_index": 1, "created_at": "2026-01-01T00:00:01Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": APPROVE}),
        json.dumps({"step_index": 2, "created_at": "2026-01-04T00:00:00Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "next task"}),
        json.dumps({"step_index": 3, "created_at": "2026-01-04T00:00:01Z", "type": "PLANNER_RESPONSE", "content": SELF}),
    ]), encoding="utf-8")
    check(edit(repo, "app.py"))
    (repo / ".gemini-advisor/receipts/accept-p1.json").unlink()
    (repo / "app.py").unlink()

    # B1 (P11): subagent ACCEPT created in turn 1 and finishing in turn 2 blocks turn 2 small edits; turn 3 allows.
    import shutil
    sub_dir = repo / "sub-b1"
    sub_dir.mkdir(exist_ok=True)
    child_log = sub_dir / "transcript.jsonl"
    child_log.write_text(json.dumps({
        "step_index": 0, "created_at": "2026-01-03T00:00:00Z", "type": "PLANNER_RESPONSE",
        "tool_calls": [{"name": "send_message", "args": {"Recipient": "c1", "Message": "Verdict: ACCEPT\nBlocking: 0"}}],
    }) + "\n", encoding="utf-8")
    work_only_table = "Plan-ID: P1\n" + WORK
    work_receipt_path = repo / ".gemini-advisor/receipts/work-b1.json"
    work_receipt_path.write_text(json.dumps({
        "scene": "work", "error_class": "complete", "finished_at": "2026-01-01T00:00:05Z",
        "spec_hash": "7" * 64, "plan_id": "P1",
        "spec_files": ["src/api/x.py", "main.py"], "changed_files": ["src/api/x.py", "main.py"],
    }), encoding="utf-8")
    sub_prompt = 'Review: P1 unit=backend-api\nFiles: ["src/api/x.py", "main.py"]\n只读'
    sub_created_msg = json.dumps({"conversationId": "sub-b1", "logAbsoluteUri": child_log.resolve().as_uri()})
    try:
        for with_parent_event in (True, False):
            rows = [
                {"step_index": 0, "created_at": "2026-01-01T00:00:00Z", "type": "PLANNER_RESPONSE", "content": work_only_table},
                {"step_index": 1, "created_at": "2026-01-01T00:00:01Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": APPROVE},
                {"step_index": 2, "created_at": "2026-01-01T00:00:09Z", "type": "PLANNER_RESPONSE", "content": "",
                 "tool_calls": [{"name": "invoke_subagent", "args": {"Role": "Reviewer", "Prompt": sub_prompt}}]},
                {"step_index": 3, "created_at": "2026-01-01T00:00:10Z", "type": "GENERIC", "status": "DONE", "content": sub_created_msg},
                {"step_index": 4, "created_at": "2026-01-02T00:00:00Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "continue review"},
            ]
            step = 5
            if with_parent_event:
                rows.append({"step_index": step, "created_at": "2026-01-03T00:00:00Z", "type": "SYSTEM_MESSAGE",
                             "source": "SYSTEM", "content": "Subagent finished sender=sub-b1"})
                step += 1
            rows.append({"step_index": step, "created_at": "2026-01-03T00:00:01Z", "type": "PLANNER_RESPONSE", "content": SELF})
            (repo.parent / "transcript_full.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            check(edit(repo, "app.py"), "run git commit directly")
            if with_parent_event:
                data_sub = {"cwd": str(repo), "workspacePaths": [str(repo)],
                            "transcriptPath": str(repo.parent / "transcript.jsonl")}
                ctx_sub_plain = gemini_adapter.evaluate_session(data_sub)
                host_sub = {}
                ctx_sub_host = gemini_adapter.evaluate_session(data_sub, small_edit=host_sub)
                assert ctx_sub_plain == ctx_sub_host, (ctx_sub_plain, ctx_sub_host)
            rows.extend([
                {"step_index": step + 1, "created_at": "2026-01-04T00:00:00Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "next task"},
                {"step_index": step + 2, "created_at": "2026-01-04T00:00:01Z", "type": "PLANNER_RESPONSE", "content": SELF},
            ])
            (repo.parent / "transcript_full.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            check(edit(repo, "app.py"))
    finally:
        work_receipt_path.unlink(missing_ok=True)
        shutil.rmtree(sub_dir, ignore_errors=True)

    # Review cap still hard-stops even with a fresh small-edit line.
    reject(repo, "1")
    reject(repo, "2")
    transcript(repo, TABLE, APPROVE, "next task", SELF, stamp="2026-01-01T00:00:00Z")
    check(edit(repo), "Stop patching")
    for name in ("1.json", "2.json"):
        (repo / ".gemini-advisor/receipts" / name).unlink()

    # Corrupt transcript denies fail-closed.
    (repo.parent / "transcript_full.jsonl").write_text("{broken", encoding="utf-8")
    check(edit(repo, warning="Cannot read transcript"), "Plan-ID:")

    # Structural invariants: exit_plan_mode args do not enter core timeline, and small_edit does not alter evaluate().
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "hi"},
        {"type": "PLANNER_RESPONSE", "content": "", "tool_calls": [
            {"name": "exit_plan_mode", "args": {"plan": "Plan-ID: P99\n" + SELF}}
        ]},
        {"type": "GENERIC", "status": "DONE", "content": "Plan mode is off."},
    )
    data = {"cwd": str(repo), "workspacePaths": [str(repo)],
            "transcriptPath": str(repo.parent / "transcript.jsonl")}
    session = gemini_adapter.load_session(data)
    assert all(e["kind"] != "assistant" for e in session["timeline"]), session["timeline"]
    import gate_core
    assert gate_core.current_plan(session["timeline"]) is None
    ctx_plain = gemini_adapter.evaluate_session(data)
    holder = {}
    ctx_host = gemini_adapter.evaluate_session(data, small_edit=holder)
    assert ctx_plain == ctx_host and holder["transcript_ok"] is True and holder["confirmed_unit"] is None

    # Clean up temporary transcript_full.jsonl overwrite for subsequent tests.
    (repo.parent / "transcript_full.jsonl").write_text("", encoding="utf-8")


def delegation(repo):
    (repo / "src").mkdir()
    transcript(repo, TABLE, APPROVE)
    check(edit(repo, "main.py"), "main.py belongs to a delegated unit")
    check(edit(repo, "src/api/x.py", cwd=str(repo / "src")), "src/api/x.py belongs to a delegated unit")
    check(edit(repo, "src/api2/x.py"))
    transcript(repo, "Plan-ID: P1\nUnit: survey who=self basis=readonly", APPROVE)
    check(edit(repo), "no main-session coding unit")
    transcript(repo, "Plan-ID: P1\n" + WORK + "\nUnit: ui who=swarm files=ui/ basis=ui", APPROVE)
    check(edit(repo), "no main-session coding unit")
    check(edit(repo, "src/api/x.py"), "delegated unit")
    receipt = {"scene": "work", "error_class": "complete", "finished_at": "2099-01-01T00:00:00Z",
               "spec_hash": "a" * 64, "spec_files": ["src/api/x.py"],
               "changed_files": ["src/api/x.py", "ui/y.py", "app.py"]}
    (repo / ".gemini-advisor/receipts/work.json").write_text(json.dumps(receipt), encoding="utf-8")
    check(edit(repo, "src/api/x.py"))
    check(edit(repo, "src/api/z.py"), "delegated unit")
    # Receipts whose declared files miss the unit, or declare none, belong to other tasks.
    for name, files in (("other", ["other/"]), ("blank", [])):
        other = dict(receipt, spec_hash=("b" if files else "c") * 64, spec_files=files, changed_files=["src/api/z.py"])
        (repo / f".gemini-advisor/receipts/{name}.json").write_text(json.dumps(other), encoding="utf-8")
        check(edit(repo, "src/api/z.py"), "delegated unit")
    check(edit(repo, "ui/y.py"), "delegated unit")
    check(edit(repo), "no main-session coding unit")


def reject(repo, key):
    receipt = dict(scene="review", producer="codex", error_class="complete", verdict="REJECT",
                   blocking_count=1, finished_at="2099-01-02T00:00:00Z", spec_hash=key * 64, plan_id="P1")
    (repo / f".gemini-advisor/receipts/{key}.json").write_text(json.dumps(receipt))


def closure(repo):
    transcript(repo, TABLE, APPROVE, "豁免验收")
    check(edit(repo), "run git commit directly")
    transcript(repo, TABLE, APPROVE)
    reject(repo, "d")
    check(edit(repo))
    reject(repo, "e")
    check(edit(repo), "Stop patching")
    check(edit(repo, "src/api/x.py"), "Stop patching")
    assert not (repo / ".gemini-advisor/state").exists()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        repo = setup(tmp)
        exemptions(repo)
        approvals(repo)
        small_edit_channel(repo)
        delegation(repo)
        closure(repo)
    print("PASS edit-gate exemptions, approval, small-edit channel, delegated files, R3, closure and review cap")


if __name__ == "__main__":
    main()
