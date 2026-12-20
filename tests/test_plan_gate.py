#!/usr/bin/env python3
"""Process tests for hooks/plan-gate.py."""
import json
import tempfile

from test_edit_gate import APPROVE, SELF, TABLE, WORK, check, reject, run_hook, setup, transcript


def plan(repo, text, **fields):
    return run_hook(repo, {"name": "exit_plan_mode", "args": {"plan": text}}, **fields)


def approvals(repo):
    transcript(repo)
    check(plan(repo, "", conversationId="child"))
    check(plan(repo, SELF, transcriptPath=str(repo.parent / "missing"), warning="Cannot read transcript"), "Plan-ID:")
    check(plan(repo, SELF))
    transcript(repo, APPROVE, TABLE)
    check(plan(repo, WORK), "Plan-ID:")
    check(plan(repo, "Unit: survey who=self basis=readonly"))
    # Strict small-edit plan checks: reject tables, duplicates, trailing malformed lines, same-turn Plan-ID, revoke, and active locks.
    for bad in (
        "Unit: fix who=self basis=copy who=codex",
        "| Unit | Who | Basis |\n| --- | --- | --- |\n| fix | self | copy |",
        SELF + "\nUnit: broken",
        "Plan-ID: P2\n" + SELF,
        "Plan: complex\n## 一致结论\n## 采纳增量\n## 代码核验排除项\n## 待拍板分歧\n" + SELF,
    ):
        transcript(repo)
        check(plan(repo, bad), "Plan-ID:" if "Plan: complex" not in bad else "Codex:")
    transcript(repo, "Plan-ID: P2\n" + SELF)
    check(plan(repo, SELF), "Plan-ID:")
    transcript(repo, "撤销 P1；改文案")
    check(plan(repo, SELF), "Plan-ID:")
    import hashlib, json as _json
    pdir = repo / ".gemini-advisor/pending"
    rdir = repo / ".gemini-advisor/running"
    pdir.mkdir(exist_ok=True)
    rdir.mkdir(exist_ok=True)
    spec = _json.dumps({"scene": "work", "plan_id": "P2", "files": ["src/api/"]}).encode("utf-8")
    digest = hashlib.sha256(spec).hexdigest()
    (pdir / "p2.json").write_bytes(spec)
    (rdir / f"{digest}.json").touch()
    transcript(repo)
    check(plan(repo, "Unit: fix who=self files=src/api/x.py basis=copy"), "Plan-ID:")
    check(plan(repo, "Unit: fix who=self files=docs/a.md basis=copy"))
    (pdir / "p2.json").unlink()
    (rdir / f"{digest}.json").unlink()
    # B1 (P9): second distinct small-edit unit in the same turn denies; repeating the same unit allows.
    transcript(repo, "Unit: first who=self files=a.md basis=copy fix")
    check(plan(repo, "Unit: second who=self files=b.md basis=copy fix"), "Plan-ID:")
    check(plan(repo, "Unit: first who=self files=a.md basis=copy fix"))
    # B2 (P10): two Unit lines inside one message poison the turn even if one is repeated later.
    transcript(repo, "Unit: first who=self files=a.md basis=copy fix\nUnit: second who=self files=b.md basis=copy fix")
    check(plan(repo, "Unit: first who=self files=a.md basis=copy fix"), "Plan-ID:")
    # B2 (P11): mixed content + exit_plan_mode still checks content for multiple or conflicting Unit lines.
    from test_edit_gate import write_rows
    unit_a = "Unit: first who=self files=a.md basis=copy fix"
    unit_b = "Unit: second who=self files=b.md basis=copy fix"
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix copy"},
        {"type": "PLANNER_RESPONSE", "content": unit_a + "\n" + unit_b, "tool_calls": [
            {"name": "exit_plan_mode", "args": {"plan": unit_a}}
        ]},
        {"type": "GENERIC", "status": "DONE", "content": "Plan mode is off."},
        {"type": "PLANNER_RESPONSE", "content": unit_a},
    )
    check(plan(repo, unit_a), "Plan-ID:")
    write_rows(
        repo,
        {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "fix copy"},
        {"type": "PLANNER_RESPONSE", "content": unit_a, "tool_calls": [
            {"name": "exit_plan_mode", "args": {"plan": unit_b}}
        ]},
        {"type": "GENERIC", "status": "DONE", "content": "Plan mode is off."},
    )
    check(plan(repo, unit_b), "Plan-ID:")
    # B1 (P10): approval in turn 1, ACCEPT completes in turn 2 -> plan handoff in turn 2 stays denied; turn 3 allows.
    import hashlib as _h
    (repo / "app.py").write_bytes(b"v1")
    accept_receipt = {
        "scene": "review", "producer": "codex", "error_class": "complete",
        "verdict": "ACCEPT", "blocking_count": 0, "spec_hash": "8" * 64,
        "plan_id": "P1", "review_files": ["app.py"],
        "review_sha256": {"app.py": _h.sha256(b"v1").hexdigest()},
        "review_frozen_at": "2026-01-02T00:00:00Z", "finished_at": "2026-01-03T00:00:00Z",
    }
    (repo / ".gemini-advisor/receipts/plan-accept-p1.json").write_text(json.dumps(accept_receipt), encoding="utf-8")
    (repo.parent / "transcript_full.jsonl").write_text("\n".join([
        json.dumps({"step_index": 0, "created_at": "2026-01-01T00:00:00Z", "type": "PLANNER_RESPONSE", "content": "Plan-ID: P1\n" + SELF}),
        json.dumps({"step_index": 1, "created_at": "2026-01-01T00:00:01Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": APPROVE}),
        json.dumps({"step_index": 2, "created_at": "2026-01-02T00:00:00Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "continue review"}),
    ]), encoding="utf-8")
    check(plan(repo, SELF), "run git commit directly")
    (repo.parent / "transcript_full.jsonl").write_text("\n".join([
        json.dumps({"step_index": 0, "created_at": "2026-01-01T00:00:00Z", "type": "PLANNER_RESPONSE", "content": "Plan-ID: P1\n" + SELF}),
        json.dumps({"step_index": 1, "created_at": "2026-01-01T00:00:01Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": APPROVE}),
        json.dumps({"step_index": 2, "created_at": "2026-01-04T00:00:00Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "next task"}),
    ]), encoding="utf-8")
    check(plan(repo, SELF))
    (repo / ".gemini-advisor/receipts/plan-accept-p1.json").unlink()
    (repo / "app.py").unlink()

    # B1 (P11): subagent ACCEPT created in turn 1 and finishing in turn 2 blocks turn 2 plan handoff; turn 3 allows.
    import shutil
    sub_dir = repo / "sub-b1"
    sub_dir.mkdir(exist_ok=True)
    child_log = sub_dir / "transcript.jsonl"
    child_log.write_text(json.dumps({
        "step_index": 0, "created_at": "2026-01-03T00:00:00Z", "type": "PLANNER_RESPONSE",
        "tool_calls": [{"name": "send_message", "args": {"Recipient": "c1", "Message": "Verdict: ACCEPT\nBlocking: 0"}}],
    }) + "\n", encoding="utf-8")
    work_only_table = "Plan-ID: P1\n" + WORK
    work_receipt_path = repo / ".gemini-advisor/receipts/plan-work-b1.json"
    work_receipt_path.write_text(json.dumps({
        "scene": "work", "error_class": "complete", "finished_at": "2026-01-01T00:00:05Z",
        "spec_hash": "6" * 64, "plan_id": "P1",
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
            (repo.parent / "transcript_full.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            check(plan(repo, SELF), "run git commit directly")
            rows.append({"step_index": step, "created_at": "2026-01-04T00:00:00Z", "type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "next task"})
            (repo.parent / "transcript_full.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
            check(plan(repo, SELF))
    finally:
        work_receipt_path.unlink(missing_ok=True)
        shutil.rmtree(sub_dir, ignore_errors=True)

    # B2: directory vs glob partial overlap blocks handoff cleanly without false-blocking unrelated dirs.
    spec_glob = _json.dumps({"scene": "work", "plan_id": "P2", "files": ["src/*/config.py"]}).encode("utf-8")
    digest_glob = hashlib.sha256(spec_glob).hexdigest()
    (pdir / "p2-glob.json").write_bytes(spec_glob)
    (rdir / f"{digest_glob}.json").touch()
    transcript(repo)
    check(plan(repo, "Unit: fix who=self files=src/api/ basis=copy"), "Plan-ID:")
    check(plan(repo, "Unit: fix who=self files=src/api2/ basis=copy"), "Plan-ID:")
    check(plan(repo, "Unit: fix who=self files=docs/a/ basis=copy"))
    import sys
    from test_edit_gate import HOOKS
    sys.path.insert(0, str(HOOKS))
    import gemini_adapter
    assert gemini_adapter._paths_overlap("src/api/", "src/*/config.py") is True
    assert gemini_adapter._paths_overlap("src/api/", "src/api2/") is False
    (pdir / "p2-glob.json").unlink()
    (rdir / f"{digest_glob}.json").unlink()

    # Bracket literal paths (e.g. Next.js dynamic routes) and bracket glob character classes.
    spec_lit = _json.dumps({"scene": "work", "plan_id": "P2", "files": ["app/[id]/page.tsx"]}).encode("utf-8")
    digest_lit = hashlib.sha256(spec_lit).hexdigest()
    (pdir / "p2-lit.json").write_bytes(spec_lit)
    (rdir / f"{digest_lit}.json").touch()
    transcript(repo)
    check(plan(repo, "Unit: fix who=self files=docs/ basis=copy"))
    check(plan(repo, "Unit: fix who=self files=docs/a.md basis=copy"))
    check(plan(repo, "Unit: fix who=self files=app/[id]/ basis=copy"), "Plan-ID:")
    (pdir / "p2-lit.json").unlink()
    (rdir / f"{digest_lit}.json").unlink()

    spec_cls = _json.dumps({"scene": "work", "plan_id": "P2", "files": ["app/[id]/*.tsx"]}).encode("utf-8")
    digest_cls = hashlib.sha256(spec_cls).hexdigest()
    (pdir / "p2-cls.json").write_bytes(spec_cls)
    (rdir / f"{digest_cls}.json").touch()
    transcript(repo)
    check(plan(repo, "Unit: fix who=self files=docs/ basis=copy"))
    check(plan(repo, "Unit: fix who=self files=app/x/ basis=copy"))
    check(plan(repo, "Unit: fix who=self files=app/i/ basis=copy"), "Plan-ID:")
    (pdir / "p2-cls.json").unlink()
    (rdir / f"{digest_cls}.json").unlink()

    assert gemini_adapter._paths_overlap("app/[id]/page.tsx", "docs/") is False
    assert gemini_adapter._paths_overlap("app/[id]/page.tsx", "app/[id]/") is True
    assert gemini_adapter._paths_overlap("app/[id]/*.tsx", "docs/") is False
    assert gemini_adapter._paths_overlap("app/[id]/*.tsx", "app/i/") is True
    assert gemini_adapter._paths_overlap("app/[id]/*.tsx", "app/x/") is False
    assert gemini_adapter._paths_overlap("src/[!a]/*.py", "src/a/") is False
    assert gemini_adapter._paths_overlap("src/[!a]/*.py", "src/b/") is True

    # Closed table stays denied on the waiver turn (both formal and small-edit); fresh user turn allows small-edit handoff.
    transcript(repo, TABLE, APPROVE, "豁免验收")
    check(plan(repo, "Plan-ID: P1\n" + SELF), "run git commit directly")
    check(plan(repo, SELF), "run git commit directly")
    transcript(repo, TABLE, APPROVE, "豁免验收", "next task")
    check(plan(repo, SELF))
    # Existing approval tests.
    transcript(repo, TABLE, APPROVE)
    check(plan(repo, SELF + "\n" + WORK))
    check(plan(repo, SELF, git=False))
    check(plan(repo, "Unit: fix who=self files=src/api/x.py basis=patch"), "approved table")
    check(plan(repo, WORK.replace("backend-api", "other")), "approved table")
    transcript(repo, TABLE, APPROVE, "撤销 P1")
    check(plan(repo, SELF, git=False), "Plan-ID:")
    transcript(repo, TABLE, APPROVE, "Plan-ID: P1\n" + WORK, APPROVE)
    check(plan(repo, SELF), "new Plan-ID")
    transcript(repo, "Plan-ID: P1\n" + WORK, APPROVE)
    check(plan(repo, SELF), "approved table")


def unit_lines(repo):
    transcript(repo, TABLE, APPROVE)
    for text in ("", None, "## Steps\n1. Edit code"):
        check(plan(repo, text), "at least one assignment")
    check(plan(repo, "Unit: api who=codex basis=backend"), "scene=")
    check(plan(repo, "Unit: api who=self scene=work basis=local"), "scene=")

    # Unit lines tolerate list markers, backtick wrapping and any field order.
    for good_line in (
        "- `Unit: fix-bug who=self basis=bounded patch`",
        "`Unit: unclosed who=self basis=missing closing backtick",
        "1. Unit: backend-api basis=isolated module who=codex scene=work",
        "2) `Unit: review-pass scene=review who=codex basis=correctness check`",
        "* Unit: docs who=self dial=unused basis=wording fix",
        "Unit: who-check who=self basis=补全 who=self 检查",
    ):
        check(plan(repo, good_line))
    for bad_line in (
        "- `Unit: who=self basis=no name`",
        "Unit: no-basis who=self basis=",
        "`Unit: api basis=backend who=codex`",
    ):
        check(plan(repo, bad_line), "scene=" if "codex" in bad_line else "malformed Unit line")


def complex_plan(repo):
    transcript(repo, TABLE, APPROVE)
    # Complex plan checks (all markdown variants + CRLF must enforce merge sections + receipt).
    valid_hash = "a" * 64
    for variant in (
        "Plan: complex",
        "**Plan: complex**",
        "## Plan: complex",
        "Plan: complex\r",
        "## Plan: complex\r",
    ):
        sep = "\r\n" if variant.endswith("\r") else "\n"
        clean_var = variant.rstrip("\r")
        missing_sections = f"{clean_var}{sep}Unit: backend-api who=codex scene=work basis=multi-file{sep}Codex: {valid_hash}{sep}"
        check(plan(repo, missing_sections), "four merge sections")

    merge_headers = "\n".join([
        "Plan: complex",
        "## 一致结论",
        "## 采纳增量",
        "## 代码核验排除项",
        "## 待拍板分歧",
        "Unit: backend-api who=codex scene=work basis=multi-file",
    ])
    check(plan(repo, merge_headers), "Codex:")
    text = merge_headers + f"\nCodex: {valid_hash}\n"
    receipt = repo / ".gemini-advisor" / "receipts" / f"{valid_hash}.json"
    check(plan(repo, text), "scene=plan")
    for scene, status in (("check", "complete"), ("plan", "codex_failed"), ("plan", "complete")):
        data = {"spec_hash": valid_hash, "scene": scene, "error_class": status}
        receipt.write_text(json.dumps(data), encoding="utf-8")
        check(plan(repo, text), "" if (scene, status) == ("plan", "complete") else "scene=plan")
    check(plan(repo, text.replace(valid_hash, valid_hash[:12])))
    check(plan(repo, text.replace(valid_hash, valid_hash[:11])), "scene=plan")
    check(plan(repo, text.replace("\n", "\r\n")))
    check(plan(repo, text.replace(valid_hash, "b" * 64)), "scene=plan")
    transcript(repo, TABLE, APPROVE, "豁免验收")
    check(plan(repo, text), "run git commit directly")
    transcript(repo, TABLE, APPROVE)
    reject(repo, "d")
    reject(repo, "e")
    check(plan(repo, text), "Stop patching")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        repo = setup(tmp)
        approvals(repo)
        unit_lines(repo)
        complex_plan(repo)
    print("PASS plan-gate approval, conflicts, tolerant Unit lines, complex receipts and closure")


if __name__ == "__main__":
    main()
