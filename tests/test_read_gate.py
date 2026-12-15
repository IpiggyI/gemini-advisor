#!/usr/bin/env python3
"""Process checks for the read budget log."""
import hashlib
import json
from pathlib import Path
import tempfile

from test_command_gate import PLUGIN_ROOT, command, denied, launch, session
from test_gemini_adapter import git, init, write_rows


def read(data, path, *, warning="", view=False, **args):
    args["AbsolutePath" if view else "Path"] = str(path)
    call = dict(name="view_file" if view else "read_file", id="call-1", args=args)
    result = launch(dict(data, toolCall=call), "read-gate", warning=warning)
    assert result == {"decision": "allow"}, result


def rows(log):
    return [json.loads(line) for line in log.read_text().splitlines()]


def ranges(repo, data, log):
    folder = repo / "src"
    folder.mkdir()
    path = folder / "output.txt"
    path.write_bytes("中文\r\n".encode() + b"123\n" * 10000)
    launch(dict(data, hookEventName="SessionStart"), "session-start")  # The file predates the session.
    read(dict(data, conversationId="child"), path)
    assert not log.exists()
    read(dict(data, cwd=str(folder)), path, view=True, StartLine=1, EndLine=2)
    first, = rows(log)
    assert first["tool_call_id"] == "call-1" and first["kind"] == "read" and first["bucket"] == 0
    assert first["path"] == "src/output.txt" and first["file_size"] == 40008 and first["line_count"] == 2
    assert first["read_bytes"] == 12 and not first["exempt"] and not first["r1_gemini"] and not first["r1_gpt"]
    read(data, path, StartLine=3, EndLine=4)
    assert rows(log)[-1]["r1_gemini"]
    read(data, path, ByteOffset=8)
    last = rows(log)[-1]
    assert last["read_bytes"] == 40000 and last["line_count"] is None and last["r1_gpt"]
    path.write_bytes(b"new")
    read(data, path)
    assert rows(log)[-1]["exempt"]
    read(data, repo / "missing", warning="Cannot record read")
    assert len(rows(log)) == 4


def breadth(repo, data, log):
    for number in range(12):
        path = repo.parent / f"{number}.py"
        path.write_bytes(b"x" * 12000)
        read(data, path)
    history = rows(log)
    assert history[-1]["path"] == path.as_posix()
    assert not history[9]["r2_gemini"] and history[10]["r2_gemini"]
    assert not history[10]["r2_gpt"] and history[11]["r2_gpt"]
    user = dict(type="USER_INPUT", source="USER_EXPLICIT", content="user")
    write_rows(repo.parent / "transcript_full.jsonl", [user, user, dict(user, source="AUTO")])
    read(data, path)
    last = rows(log)[-1]
    assert last["bucket"] == 1 and not last["r2_gemini"] and not last["r2_gpt"]
    log.unlink()
    log.mkdir()
    read(data, path, warning="Cannot record read")


def scoped(repo, data, log):
    nested = init(repo / "lib")
    for folder in (repo, nested):
        (folder / "file.txt").write_text("x\n")
    launch(dict(data, hookEventName="SessionStart"), "session-start")
    heads = {folder: (folder / ".git/HEAD").read_text() for folder in (repo, nested)}
    (nested / ".git/HEAD").write_text("broken\n")
    read(data, repo / "file.txt")  # A broken sibling repository is never asked.
    (repo / "file.txt").write_text("changed\n")
    read(data, repo / "file.txt")
    (nested / ".git/HEAD").write_text(heads[nested])
    (repo / ".git/HEAD").write_text("broken\n")
    (nested / "file.txt").write_text("changed\n")
    read(data, nested / "file.txt")  # Only the innermost repository holding the file is asked.
    outside = repo.parent / "outside.txt"
    outside.write_text("x\n")
    read(data, outside)
    (repo / ".git/HEAD").write_text(heads[repo])
    assert [(row["path"], row["exempt"]) for row in rows(log)] == [
        ("file.txt", False), ("file.txt", True), ("lib/file.txt", True), (outside.as_posix(), False)]


def waived(repo, data, log):
    nested = init(repo / "lib")
    for folder in (repo, nested):
        (folder / "file.txt").write_text("x\n")
        git(folder, "add", "file.txt")
        git(folder, "commit", "-qm", "base")
    launch(dict(data, hookEventName="SessionStart"), "session-start")
    state = repo / ".gemini-advisor/state/sessions" / (hashlib.sha256(b"test").hexdigest() + ".json")
    before = state.read_bytes()
    read(data, repo / "file.txt")
    assert state.read_bytes() == before
    write_rows(repo.parent / "transcript_full.jsonl",
               [dict(type="USER_INPUT", source="USER_EXPLICIT", content="豁免验收")])
    read(data, repo / "file.txt")  # The first read after a waiver fixes its versions in every repository.
    (nested / "file.txt").unlink()
    denied(command(data, "git commit -am change"), "lib/file.txt")


def closed(repo, data, log):
    (repo / "file.txt").write_text("x\n")
    launch(dict(data, hookEventName="SessionStart"), "session-start")
    user = dict(type="USER_INPUT", source="USER_EXPLICIT", content="批准 P1")
    write_rows(repo.parent / "transcript_full.jsonl",
               [dict(type="PLANNER_RESPONSE", content="Plan-ID: P1\nUnit: fix who=self basis=local"), user])
    state = repo / ".gemini-advisor/state/sessions" / (hashlib.sha256(b"test").hexdigest() + ".json")
    # The fixed transcript stamps must not predate the state, which would void the approval.
    state.write_text(json.dumps({**json.loads(state.read_text()), "created_at": "2000-01-01T00:00:00Z"}))
    read(data, repo / "file.txt")
    assert json.loads(state.read_text())["closed_plans"] == []
    receipts = repo / ".gemini-advisor/receipts"
    receipts.mkdir()
    (receipts / "review.json").write_text(json.dumps(dict(
        spec_hash="review", scene="review", error_class="complete", verdict="ACCEPT", blocking_count=0,
        finished_at="2099-01-01T00:00:00Z")))
    read(data, repo / "file.txt")
    assert json.loads(state.read_text())["closed_plans"] == ["P1"]


def main():
    hooks = json.loads((PLUGIN_ROOT / "hooks.json").read_text())
    assert hooks["read-gate"]["PreToolUse"][0]["matcher"] == "^(?:read_file|view_file)$"
    for case in (ranges, breadth, scoped, waived, closed):
        with tempfile.TemporaryDirectory() as tmp:
            repo = init(Path(tmp).resolve() / "repo")
            digest = hashlib.sha256(b"test").hexdigest()
            case(repo, session(repo), repo / ".gemini-advisor/state/read-budget" / (digest + ".jsonl"))
    print("PASS read-gate ranges, offsets, buckets, exemptions, R1/R2 flags, logging failures, "
          "repository scope, waiver snapshot and plan closure")


if __name__ == "__main__":
    main()
