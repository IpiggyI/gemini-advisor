#!/usr/bin/env python3
"""Exercise the host adapter against real repositories and hook records."""
from contextlib import redirect_stderr
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/gemini-advisor/hooks"))
import gate_core as core
import gemini_adapter as adapter


def git(root, *args):
    return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                                    "-c", "commit.gpgsign=false", *args], cwd=root).decode().strip()


def init(root):
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q")
    return root


def case_discovery(root):
    one = init(root / "one")
    two = init(one / "two")
    three = init(two / "three")
    for skip in ("node_modules", ".venv", "__pycache__", ".gemini-advisor"):
        init(root / skip)
    (root / "link").symlink_to(three, target_is_directory=True)
    other = root.parent / "other"
    (other / "linked").mkdir(parents=True)
    git(other / "linked", "init", "-q", "--separate-git-dir", str(root.parent / "meta"))
    keys = {core.repo_key(p) for p in (root, one, two, other / "linked")}
    repos = core.discover_repos([root, other, root])
    assert set(repos) == keys, repos
    for repo in repos:
        (Path(repo) / "file").write_text("ok")
    (root / ".scratch").mkdir()
    (root / ".scratch/note").write_text("skip")
    (root / "extra").touch()
    baseline = core.collect_baseline(repos, lambda p: core.is_coordination_relpath(p) or p == "extra")
    assert all(b["head_oid"] is None for b in baseline.values())
    assert all(set(b["dirty"]) == {"file", "link"} if r == core.repo_key(root)
               else set(b["dirty"]) == {"file"} for r, b in baseline.items()), baseline
    assert core.discover_repos([three]) == [core.repo_key(three)]
    print("PASS discovery, nested roots, skips, exclusions and unborn HEAD")


def case_versions(root):
    key = core.repo_key(root)
    for name in ("partial", "dirty", "remove", "gone", "committed", "staged"):
        (root / name).write_text("base")
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")
    head = git(root, "rev-parse", "HEAD")
    original = git(root, "rev-parse", "HEAD:partial")
    (root / "dirty").write_text("initial")
    (root / "staged").write_text("initial")
    git(root, "add", "staged")
    (root / "gone").unlink()
    unusual = '空 格\n".txt' if os.name != "nt" else "空 格.txt"
    (root / unusual).write_text("initial")
    initial = git(root, "hash-object", "dirty")
    baseline = core.collect_baseline([key])
    assert baseline[key] == {"head_oid": head, "dirty": {"dirty": initial, "staged": initial,
                                                        unusual: initial, "gone": "<deleted>"}}, baseline
    assert not core.session_changes(core.collect_repo_state(baseline)[0])
    (root / "committed").write_text("initial")
    git(root, "commit", "-qm", "next", "--", "committed")
    (root / "partial").write_text("initial")
    git(root, "add", "partial")
    (root / "partial").write_text("base")
    (root / "remove").unlink()
    (root / "dirty").write_text("new")
    (root / "added").write_text("new")
    (root / "AGENTS.md").touch()
    repos, times = core.collect_repo_state(baseline)
    changes = core.session_changes(repos)
    assert {p for _, p in changes} == {"committed", "partial", "remove", "dirty", "added"}, changes
    assert changes[key, "partial"] == dict(base=original, worktree=original, index=initial)
    assert changes[key, "dirty"]["base"] == initial
    assert changes[key, "committed"]["worktree"] == initial
    assert changes[key, "added"]["base"] == "<absent>"
    assert changes[key, "remove"]["worktree"] == "<deleted>" and "remove" not in times[key]
    assert datetime.fromisoformat(times[key]["partial"]) == datetime.fromtimestamp(
        (root / "partial").stat().st_mtime, timezone.utc)
    print("PASS initial dirt, committed changes, partial staging, blob IDs and UTC mtimes")


def write_rows(path, rows):
    path.write_text("".join(json.dumps(dict(row, step_index=i, created_at="2020-01-01T00:00:00Z"))
                            + "\n" for i, row in enumerate(rows)), encoding="utf-8")


def case_session(root):
    data = {"conversationId": "test", "workspacePaths": [str(root)], "cwd": str(root / "src"),
            "transcriptPath": str(root / "transcript.jsonl")}
    (root / "src").mkdir()
    assert adapter.workspace_root({"cwd": data["cwd"]}) == root.resolve()
    file = adapter.session_file(data)
    assert file == root / ".gemini-advisor/state/sessions" / (hashlib.sha256(b"test").hexdigest() + ".json")
    user = dict(type="USER_INPUT", source="USER_EXPLICIT", content="raw")
    plan = "Plan-ID: P3\nUnit: a who=codex scene=work files=src/ basis=fix\n" \
           "Unit: b who=codex scene=work files=b basis=fix"
    tool = {"name": "edit_file", "args": {"path": "b"}}
    write_rows(Path(data["transcriptPath"]), [user])
    assert adapter.load_timeline(data["transcriptPath"])[0]["text"] == "raw"
    write_rows(root / "transcript_full.jsonl", [dict(user, source="AUTO"),
               dict(user, content="# Resuming from a compaction\n批准P3"),
               dict(type="PLANNER_RESPONSE", thinking="hidden", content=plan, tool_calls=[tool]),
               dict(user, content="<USER_REQUEST>\n批准P3\n</USER_REQUEST>撤销P3")])
    receipts = root / ".gemini-advisor/receipts"
    receipts.mkdir()
    for name, files in (("a", ["./src/a"]), ("both", ["src/", "b"]), ("none", ["c"])):
        (receipts / f"{name}.json").write_text(json.dumps(dict(scene="work", spec_hash=name,
                                                           spec_files=files, extra=True)))
    session = adapter.load_session(data)
    timeline = session["timeline"]
    assert [e["kind"] for e in timeline] == ["assistant", "tool_call", "user"]
    assert timeline[1]["tool"] == tool and timeline[2]["text"] == "批准P3" and timeline[2]["step_index"] == 3
    assert "hidden" not in str(timeline) and session["work_units"] == {"a": "a", "both": "", "none": ""}
    assert all(r["coverage_snapshot"] is None and "extra" not in r for r in session["receipts"])
    assert session["state"]["baseline_source"] == "lazy"
    assert core.evaluate(session)["plan"]["approval"] is None
    # A lazy baseline trusts only HEAD, so files already present count as session changes.
    assert {path for _, path in core.evaluate(session)["changes"]} == {"transcript.jsonl", "transcript_full.jsonl"}
    local = root / "src/.gemini-advisor/receipts"
    local.mkdir(parents=True)
    (local / "a.json").write_bytes((receipts / "a.json").read_bytes())
    (local / "local.json").write_text('{"spec_hash":"local","scene":"review"}')
    with patch.object(core, "collect_repo_state", side_effect=FileNotFoundError("git")), redirect_stderr(io.StringIO()) as log:
        assert adapter.load_session(data) is None
        degraded = adapter.load_session(data, require_git=False)
    assert "git" in log.getvalue() and degraded["timeline"] == timeline
    assert sorted(r["spec_hash"] for r in degraded["receipts"]) == ["a", "both", "local", "none"]
    late = receipts / "late.json"
    def collect(*args, **kwargs):
        late.write_text('{"spec_hash":"late","scene":"review"}')
        return {}, {}
    with patch.object(core, "collect_repo_state", side_effect=collect):
        assert "late" in {r["spec_hash"] for r in adapter.load_session(data)["receipts"]}
    late.unlink()
    (root / "src/a").touch()
    assert (core.repo_key(root), "src/a") in core.evaluate(adapter.load_session(data))["changes"]
    adapter.apply_state_patch(data, {"closed_plans": ["P3"], "waiver": {"old": True}})
    adapter.apply_state_patch(data, {"waiver": None})
    state = adapter.load_state(data)
    assert state["closed_plans"] == ["P3"] and state["waiver"] is None and state["repos"] == session["baseline"]
    file.write_text("{")
    warnings = io.StringIO()
    with redirect_stderr(warnings):
        recovered = adapter.load_state(data, session_start=True)
    assert "corrupt" in warnings.getvalue() and recovered["baseline_source"] == "lazy"
    assert next(file.parent.glob(file.name + ".corrupt.*")).read_text() == "{"
    assert recovered["repos"][core.repo_key(root)]["dirty"] == {}
    real_replace = os.replace
    def retry(source, target):
        if replace.call_count == 1:
            raise PermissionError()
        return real_replace(source, target)

    with patch.object(os, "replace", side_effect=retry) as replace:
        adapter.atomic_write(file, state)
        assert replace.call_count == 2 and Path(replace.call_args.args[0]).parent == file.parent
    assert json.loads(file.read_text()) == state
    assert not Path(replace.call_args.args[0]).exists()
    with patch.object(os, "access", return_value=False), patch.object(tempfile, "gettempdir", return_value=str(root)), redirect_stderr(io.StringIO()):
        assert adapter.state_dir(data) == root / "gemini-advisor-state"
    print("PASS timeline, receipts, work units, lazy baseline, patch, recovery, retry and fallback")


def case_budget(root):
    data = dict(conversationId="budget", workspacePaths=[str(root)], cwd=str(root),
                transcriptPath=str(root.parent / "transcript.jsonl"))
    child = init(root / "nested")
    (root / "file").touch()
    write_rows(Path(data["transcriptPath"]), [dict(type="USER_INPUT", source="USER_EXPLICIT", content="start")])
    adapter.load_state(data, session_start=True)
    (child / "file").write_bytes(b"changed")
    session = adapter.load_session(data)
    context = core.evaluate(session)
    log = adapter.budget_file(data)
    log.parent.mkdir()
    log.write_text("broken\n")
    with redirect_stderr(io.StringIO()) as warnings:
        for path in ("nested/file", "file"):
            adapter.record_read(dict(data, toolCall=dict(id="call", args={"Path": path})),
                                context, session["timeline"])
    assert "Cannot parse read history" in warnings.getvalue()
    nested, other = map(json.loads, log.read_text().splitlines()[1:])
    assert nested["exempt"] and nested["path"] == "nested/file" and not other["exempt"]
    assert nested["step_index"] == 0
    print("PASS nested read exemptions and recovery from malformed history")


def main():
    for case in (case_discovery, case_versions, case_session, case_budget):
        with tempfile.TemporaryDirectory() as tmp:
            case(init(Path(tmp) / "repo"))
    print("PASS gemini adapter")


if __name__ == "__main__":
    main()
