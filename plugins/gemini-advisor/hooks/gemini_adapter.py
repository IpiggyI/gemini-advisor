"""Translate AGY hook input into gate_core sessions and persist gate decisions.

load_session(data) returns the input to gate_core.evaluate. A None result
signals unavailable input. Edit and plan hooks can use require_git=False
to retain transcript checks when Git is unavailable.
Call apply_state_patch(data, decision["state_patch"]) after evaluation.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

import gate_core
from unit_rules import collect_workspace_roots, is_subagent, resolve_cwd

_RECEIPT_FIELDS = ("spec_hash", "scene", "error_class", "verdict", "blocking_count",
                   "finished_at", "changed_files", "coverage_snapshot", "work_snapshot")
_GIT_ERRORS = (OSError, subprocess.SubprocessError, ValueError)


def read_input():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def emit(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _warn(message):
    print(f"gemini-advisor: {message}", file=sys.stderr)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _events(row, index):
    kind = row.get("type")
    text = row.get("content") or ""
    if kind == "USER_INPUT" and row.get("source") == "USER_EXPLICIT":
        if text.lstrip().startswith("# Resuming from a compaction"):
            return
        match = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", text, re.S)
        if match:
            text = match[1].strip()
        if text.lstrip().startswith("# Resuming from a compaction"):
            return
    elif kind != "PLANNER_RESPONSE":
        return
    stamp = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
    event = {"step_index": int(row.get("step_index", index)),
             "created_at": stamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")}
    if kind == "USER_INPUT":
        yield dict(event, kind="user", text=text)
        return
    if text:
        yield dict(event, kind="assistant", text=text)
    for call in row.get("tool_calls") or []:
        tool = {"name": call["name"], "args": call.get("args", {})}
        yield dict(event, kind="tool_call", text="", tool=tool)


def load_timeline(transcript_path):
    path = Path(transcript_path or "")
    if path.name == "transcript.jsonl" and path.with_name("transcript_full.jsonl").is_file():
        path = path.with_name("transcript_full.jsonl")
    events = []
    try:
        with path.open(encoding="utf-8") as stream:
            for index, line in enumerate(stream):
                if line.strip():
                    events.extend(_events(json.loads(line), index))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        _warn(f"Cannot read transcript {path}: {error}")
        return None
    return events


def load_receipts(root):
    receipts = []
    for path in sorted((Path(root) / ".gemini-advisor" / "receipts").glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Expected a receipt object")
        except (OSError, ValueError) as error:
            _warn(f"Cannot read receipt {path}: {error}")
            continue
        receipt = {key: raw.get(key) for key in _RECEIPT_FIELDS}
        if isinstance(raw.get("spec_files"), list):
            receipt["spec_files"] = raw["spec_files"]
        receipts.append(receipt)
    return receipts


def pending_specs(root, receipts):
    """Return pending spec names without a complete receipt or live runner."""
    directory = Path(root) / ".gemini-advisor"
    complete = {r["spec_hash"] for r in receipts if r["error_class"] == "complete"}
    pending = []
    for path in sorted((directory / "pending").glob("*.json")):
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest in complete:
                continue
            marker = directory / "running" / (digest + ".json")
            if marker.is_file() and time.time() - marker.stat().st_mtime < 180:
                continue
        except OSError as error:
            _warn(f"Cannot check pending spec {path}: {error}")
        pending.append(path.name)
    return pending


def _overlap(left, right):
    return (left == right or (left.endswith("/") and right.startswith(left))
            or (right.endswith("/") and left.startswith(right)))


def work_units(plan, receipts):
    units = [u for u in plan["valid"] if u["scene"] == "work"] if plan else []
    mapping = {}
    for receipt in receipts:
        if receipt["scene"] != "work" or not receipt["spec_hash"]:
            continue
        files = [p.replace("\\", "/").removeprefix("./") for p in receipt.get("spec_files", [])
                 if isinstance(p, str)]
        matches = [unit["name"] for unit in units
                   if any(_overlap(a, b) for a in unit["files"] for b in files)]
        # Only declared files tie a receipt to a unit; any other receipt stays unassigned.
        mapping[receipt["spec_hash"]] = matches[0] if len(matches) == 1 else ""
    return mapping


def workspace_root(data):
    paths = data.get("workspacePaths")
    if isinstance(paths, list) and paths and paths[0]:
        return Path(paths[0]).resolve()
    cwd = resolve_cwd(data)
    try:
        return Path(gate_core.repository_root(cwd) or cwd).resolve()
    except _GIT_ERRORS as error:
        _warn(f"Cannot locate Git root: {error}")
        return Path(cwd).resolve()


def state_dir(data):
    directory = workspace_root(data) / ".gemini-advisor" / "state"
    try:
        (directory / "sessions").mkdir(parents=True, exist_ok=True)
        if all(os.access(p, os.W_OK | os.X_OK) for p in (directory, directory / "sessions")):
            return directory
        _warn(f"State directory is not writable: {directory}")
    except OSError as error:
        _warn(f"Cannot create state directory: {error}")
    directory = Path(tempfile.gettempdir()) / "gemini-advisor-state"
    (directory / "sessions").mkdir(parents=True, exist_ok=True)
    return directory


def session_file(data, directory=None):
    digest = hashlib.sha256(data["conversationId"].encode("utf-8")).hexdigest()
    return (directory or state_dir(data)) / "sessions" / (digest + ".json")


def _replace(source, target):
    try:
        os.replace(source, target)
    except PermissionError:
        time.sleep(0.05)
        os.replace(source, target)


def atomic_write(path, value):
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    try:
        with tmp:
            json.dump(value, tmp)
        _replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _point(data, path):
    directory = path.parent.parent
    atomic_write(directory / "current-baseline.json", {
        "conversation_id": data["conversationId"], "state_file": path.relative_to(directory).as_posix(),
        "updated_at": _now(),
    })


def _read_state(path):
    state = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(state, dict) or state.get("schema_version") != 1
            or state.get("baseline_source") not in ("lazy", "session_start")
            or not isinstance(state.get("repos"), dict) or not isinstance(state.get("closed_plans"), list)
            or not isinstance(state.get("created_at"), str)):
        raise ValueError("Invalid session state")
    datetime.fromisoformat(state["created_at"].replace("Z", "+00:00"))
    for root, entry in state["repos"].items():
        if (not os.path.isabs(root) or not isinstance(entry, dict) or not isinstance(entry.get("dirty"), dict)
                or "head_oid" not in entry or (entry["head_oid"] is not None and
                not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", str(entry["head_oid"])))):
            raise ValueError("Invalid repository baseline")
    return state


def load_state(data, *, session_start=False, directory=None):
    path = session_file(data, directory)
    try:
        state = _read_state(path)
    except (FileNotFoundError, ValueError) as error:
        source = "session_start" if session_start else "lazy"
        if isinstance(error, ValueError):
            quarantine = path.with_name(f"{path.name}.corrupt.{time.time_ns()}")
            _replace(path, quarantine)
            _warn(f"Moved corrupt session state to {quarantine}: {error}")
            source = "lazy"
        roots = collect_workspace_roots(data) or [resolve_cwd(data)]
        repos = gate_core.collect_baseline(gate_core.discover_repos(roots))
        if source == "lazy":
            # Changes made before a lazy rebuild were never reviewed, so only HEAD is trusted.
            repos = {root: {**entry, "dirty": {}} for root, entry in repos.items()}
        state = {"schema_version": 1, "baseline_source": source, "created_at": _now(), "repos": repos,
                 "closed_plans": [], "waiver": None, "last_cmd_tally_step": -1}
        atomic_write(path, state)
        _point(data, path)
        return state
    if session_start:
        _point(data, path)
    return state


def apply_state_patch(data, patch):
    if patch:
        directory = state_dir(data)
        try:
            state = load_state(data, directory=directory)
        except _GIT_ERRORS as error:
            # Without Git no baseline can be created, so there is no state to patch.
            _warn(f"Cannot save session state: {error}")
            return
        path = session_file(data, directory)
        atomic_write(path, {**state, **patch})
        _point(data, path)


def _owner(repos, path):
    key = gate_core.repo_key(path)
    owners = [root for root in repos if key == root or key.startswith(root.rstrip("/") + "/")]
    return {max(owners, key=len)} if owners else set()


def _session_receipts(data):
    root = workspace_root(data)
    cwd = Path(resolve_cwd(data)).resolve()
    receipts = load_receipts(cwd)
    if root != cwd:
        seen = {r["spec_hash"] for r in receipts if r["spec_hash"]}
        receipts.extend(r for r in load_receipts(root) if r["spec_hash"] not in seen)
    return receipts


def load_session(data, *, require_git=True, target=None):
    """Load the session; with a target path, collect only the innermost repository holding it.

    A read that can change the session state still collects every repository, and partial is False.
    """
    timeline = load_timeline(data.get("transcriptPath"))
    if timeline is None:
        return None
    state, only, receipts = None, None, None
    try:
        state = load_state(data)
        if target is not None:
            receipts = _session_receipts(data)
            if not gate_core.may_change_state(
                    timeline, state, gate_core.current_plan(timeline, state), receipts):
                only = _owner(state["repos"], target)
        repos, mtimes = gate_core.collect_repo_state(state["repos"], only=only)
    except _GIT_ERRORS as error:
        _warn(f"Cannot collect session changes: {error}")
        if require_git:
            return None
        # This stand-in is never saved, so a lazy cutoff at "now" would void every approval.
        state = state or {"repos": {}, "baseline_source": "unavailable", "created_at": _now()}
        repos, mtimes = {}, {}
    if receipts is None:
        # Collection takes time, so every gate but a read sees receipts written meanwhile.
        receipts = _session_receipts(data)
    plan = gate_core.current_plan(timeline, state)
    return {"timeline": timeline, "state": state, "baseline": state["repos"], "repo_state": repos,
            "mtimes": mtimes, "receipts": receipts, "work_units": work_units(plan, receipts),
            "partial": only is not None}


def budget_file(data):
    directory = state_dir(data)
    return directory / "read-budget" / session_file(data, directory).with_suffix(".jsonl").name


def _append_budget(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row) + "\n")


def _read_size(path, args):
    with path.open("rb") as stream:
        size = os.fstat(stream.fileno()).st_size
        start, end = args.get("StartLine"), args.get("EndLine")
        if start is None and end is None:
            return size, max(0, size - max(0, int(args.get("ByteOffset", 0)))), None
        first = max(1, int(start or 1))
        last = int(end) if end is not None else None
        count = max(0, last - first + 1) if start is not None and last is not None else None
        total = 0
        for number, line in enumerate(stream, 1):
            if last is not None and number > last:
                break
            if number >= first:
                total += len(line)
        return size, total, count


def _read_path(data, path):
    root = workspace_root(data)
    roots = collect_workspace_roots(data) or [str(root)]
    if any(path.is_relative_to(Path(entry).resolve()) for entry in roots):
        try:
            return Path(os.path.relpath(path, root)).as_posix()
        except ValueError:
            # Separate Windows drives have no relative path.
            return path.as_posix()
    return path.as_posix()


def read_target(data):
    args = data["toolCall"]["args"]
    return (Path(resolve_cwd(data)) / (args.get("Path") or args["AbsolutePath"])).resolve()


def record_read(data, context, timeline):
    call = data["toolCall"]
    args = call["args"]
    path = read_target(data)
    size, length, count = _read_size(path, args)
    step = data.get("step_index", timeline[-1]["step_index"] if timeline else None)
    row = {"kind": "read", "tool_call_id": call.get("id"), "path": _read_path(data, path),
           "step_index": step, "file_size": size, "read_bytes": length,
           "line_count": count}
    # Git keys are repository-relative. Classify the target in workspace coordinates.
    changes = {(repo, row["path"]) for repo, name in context["changes"] if Path(repo) / name == path}
    log = budget_file(data)
    history = _read_history(log, context["bucket"])
    row.update(gate_core.classify_read(dict(context, changes=changes), row, history))
    _append_budget(log, row)


def _read_history(log, bucket):
    history = []
    if log.exists():
        with log.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    prior = json.loads(line)
                    if prior.get("kind") == "read" and prior.get("bucket") == bucket:
                        history.append(prior)
                except (ValueError, AttributeError) as error:
                    _warn(f"Cannot parse read history: {error}")
    return history


def _command_outputs(stream, last):
    bucket = None
    calls = iter(())
    for index, line in enumerate(stream):
        if not line.strip():
            continue
        row = json.loads(line)
        kind = row.get("type")
        if kind == "USER_INPUT":
            for event in _events(row, index):
                bucket = event["step_index"]
                calls = iter(())
        elif kind == "PLANNER_RESPONSE":
            calls = iter(row.get("tool_calls") or [])
        elif kind == "GENERIC":
            call = next(calls, None)
            if not call or call.get("name") != "run_command":
                continue
            content = row.get("content") or ""
            step = int(row.get("step_index", -1))
            if step > last and "Command output:" in content and ("exit_code" in row or "exit_code" in content):
                yield {"kind": "command_output", "step_index": step, "bucket": bucket,
                       "bytes": len(content.encode("utf-8"))}
                last = step


def tally_commands(data, state):
    previous = last = state.get("last_cmd_tally_step", -1)
    try:
        path = Path(data["transcriptPath"])
        full = path.with_name("transcript_full.jsonl")
        if path.name == "transcript.jsonl" and full.is_file():
            path = full
        log = budget_file(data)
        with path.open(encoding="utf-8") as stream:
            for row in _command_outputs(stream, last):
                _append_budget(log, row)
                last = row["step_index"]
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        _warn(f"Cannot tally command output: {error}")
    return {"last_cmd_tally_step": last} if last > previous else {}
