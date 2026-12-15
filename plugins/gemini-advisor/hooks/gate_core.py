"""Assignment, approval and acceptance rules and Git collection.

parse_unit_lines(text) returns {valid: [{name, who, scene, basis, readonly,
files}], invalid: [{line, reason}]}. parse_plans(text) returns visible tables
as {id, valid, invalid}. parse_commands(text) returns (verb, id or None) pairs.
current_plan(timeline, state) returns the latest table or None. Its approval
is the authorizing user event or None, and duplicate flags conflicting IDs.
is_coordination_relpath(path) classifies a repository-relative path.

evaluate(session) takes timeline, state, baseline (defaults to state.repos),
repo_state and receipts. A timeline contains ordered {kind, step_index,
created_at, text} events: explicit user requests, visible assistant replies
and tool_call events with tool: {name, args}. Times are UTC ISO-8601.
Repository keys are real paths with forward slashes, lowercased on Windows.
File keys are relative with forward slashes. Versions are Git blob IDs,
<deleted> or <absent>. Baseline entries are {head_oid, dirty: {path: version}}.
session_changes(repo_state) filters {repo: {head_oid, candidates: {path:
{base, worktree, index}}}} to {(repo, path): candidate}. Null index means
no staged version. For waivers, supply mtimes[repo][path] in UTC. Files
without a known modification time are excluded unless deleted.

Receipts have spec_hash, scene, error_class, verdict, blocking_count,
finished_at, changed_files, coverage_snapshot and work_snapshot. Missing
fields are null. A coverage_snapshot has collected_at and repos keyed by
repository with {base, files: {path: {worktree, index}}}. A work_snapshot
has repos with {files: {path: version}}. Supply work_units[spec_hash] as
the unit name when multiple work units are present. An unassigned receipt
in that case grants no repair paths.

evaluate returns a context with the plan, delegated paths, R3 repair paths,
session changes, uncovered files, review count, read budget bucket, receipts
and state_patch. Apply the patch as top-level replacements in session state.
closed_plans lists IDs. waiver stores the user event time and step plus a
per-repository snapshot of waived versions.

edit_gate(context, path, *, subagent, temporary) takes a relative path or
None outside the workspace. plan_gate(context, text, *, subagent) checks
the proposed plan. is_commit_attempt(command) recognizes Git commit or push.
command_gate(context, command) checks acceptance after polling checks.
stop_gate(context, *, continuation_active, pending_reason) takes the pending
contract diagnostic or an empty string. read_gate(context) always allows.
All gates return {decision, reason_code, reason, state_patch}.

classify_read(context, read, history) returns the bucket, exemption and
r1_gemini, r1_gpt, r2_gemini, r2_gpt flags for a log row. Reads have path,
file_size, read_bytes and optional repo, line_count and host_output. History
contains previous reads with their flags and bucket, keyed by the latest
explicit user step. Command output rows have no path.
"""
from datetime import datetime, timezone
import os
from pathlib import Path
import stat
import subprocess
import posixpath
import re


UNIT_LINE_PREFIX_RE = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(`*)Unit:(.*)$")
UNIT_FIELD_RE = re.compile(r"(?<!\S)(who|scene|files|basis)=")
UNIT_WHO_VALUES = ("self", "research", "swarm", "codex")
UNIT_SCENE_VALUES = ("plan", "check", "work", "review")
READONLY_BASIS_RE = re.compile(
    r"(?:只读|不改动|排查|诊断|澄清|探查|\breadonly\b|\bread-only\b|\binvestigate\b|\bdiagnose\b)",
    re.IGNORECASE,
)
EXEMPT_DIR_PREFIXES = (
    ".scratch/", ".memory/", ".gemini-advisor/", ".trellis/", "docs/adr/", "docs/agents/",
)
EXEMPT_ROOT_FILES = ("context.md", "agents.md", "gemini.md")
_COMMAND = re.compile(r"(?<!\w)(?:(批准|撤销)[ \t]*(P[0-9]+)|(豁免验收))(?!\w)")


def is_coordination_relpath(path):
    norm = path.replace("\\", "/").lower()
    while norm.startswith("./"):
        norm = norm[2:]
    return norm in EXEMPT_ROOT_FILES or norm.startswith(EXEMPT_DIR_PREFIXES)


def _visible_lines(text):
    fence = None
    for raw in text.splitlines() if isinstance(text, str) else ():
        line = raw.strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]).strip():
                fence = None
            continue
        line = re.sub(r"^(?:(?:[-*+]|\d+[.)]|#{1,6})\s+)+", "", line)
        marker = re.match(r"`{3,}|~{3,}", line)
        if marker:
            fence = marker.group()
            continue
        line = line.replace("`", "").replace("**", "").strip()
        yield raw.strip(), re.sub(r"^__(Plan-ID:|Unit:)(.*?)__(?=\s|$)", r"\1\2", line)


def _split_unit_fields(rest):
    starts = {}
    for match in UNIT_FIELD_RE.finditer(rest):
        starts.setdefault(match.group(1), match)
    ordered = list(starts.values())
    fields = {}
    for idx, match in enumerate(ordered):
        end = ordered[idx + 1].start() if idx + 1 < len(ordered) else len(rest)
        fields[match.group(1)] = rest[match.end():end].strip()
    return rest[:ordered[0].start()].strip() if ordered else "", fields


def _files(value):
    if not value:
        return []
    paths = []
    for item in value.split(","):
        path = item.strip().replace("\\", "/")
        norm = posixpath.normpath(path)
        if norm in (".", "..") or norm.startswith(("/", "../")) or re.match(r"^[a-zA-Z]:", norm):
            raise ValueError("files= requires repository-relative paths")
        paths.append(norm + "/" if path.endswith("/") else norm)
    return paths


def _first_token(value):
    return value.split(maxsplit=1)[0] if value else value


def _unit(rest):
    name, fields = _split_unit_fields(rest)
    who = _first_token(fields.get("who"))
    scene = _first_token(fields.get("scene"))
    basis = fields.get("basis", "")
    if (not name or who not in UNIT_WHO_VALUES or not basis
            or (scene is not None and scene not in UNIT_SCENE_VALUES)):
        raise ValueError("malformed Unit line")
    if who == "codex" and scene is None:
        raise ValueError("who=codex requires scene=plan|check|work|review")
    if who != "codex" and scene is not None:
        raise ValueError("scene= is only valid with who=codex")
    return {
        "name": name, "who": who, "scene": scene, "basis": basis,
        "readonly": bool(READONLY_BASIS_RE.search(basis)), "files": _files(fields.get("files")),
    }


def _delegated(unit):
    return unit["who"] == "swarm" or unit["scene"] == "work"


def _self(unit):
    return unit["who"] == "self" and not unit["readonly"]


def _parse(lines, require_files):
    valid, invalid = [], []
    for raw, line in lines:
        match = UNIT_LINE_PREFIX_RE.match(line)
        if not match:
            continue
        try:
            unit = _unit(match[2])
            if require_files and _delegated(unit) and not unit["files"]:
                raise ValueError("delegated work requires files=")
            valid.append(unit)
        except ValueError as exc:
            invalid.append({"line": raw, "reason": str(exc)})
    return {"valid": valid, "invalid": invalid}


def parse_unit_lines(text):
    return _parse(_visible_lines(text), False)


def parse_plans(text):
    tables = []
    for raw, line in _visible_lines(text):
        if line.startswith("Plan-ID:"):
            tables.append((line[8:].strip(), []))
        elif tables:
            tables[-1][1].append((raw, line))
    return [{"id": key, **_parse(lines, True)} for key, lines in tables]


def parse_commands(text):
    return [(m[1] or m[3], m[2]) for m in _COMMAND.finditer(text)]


def _time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _order(event):
    return _time(event["created_at"]), event["step_index"]


def _identity(table):
    return [(u["name"], u["who"], u["scene"], sorted(u["files"])) for u in table["valid"]]


def _latest_table(timeline):
    seen = {}
    current = None
    for idx, event in enumerate(timeline):
        if event["kind"] != "assistant":
            continue
        for table in parse_plans(event["text"]):
            key = table["id"]
            identity = _identity(table)
            duplicate = seen.setdefault(key, identity) != identity
            if (current and current["id"] == key and not duplicate and not current["duplicate"]
                    and not table["invalid"] and not current["invalid"]):
                continue
            current = dict(table, duplicate=duplicate, shown=event, start=idx + 1, approval=None)
    return current


def current_plan(timeline, state):
    table = _latest_table(timeline)
    if (not table or table["duplicate"] or not table["valid"] or table["invalid"]
            or not re.fullmatch(r"P[0-9]+", table["id"])):
        return table
    # A SessionStart after compaction can also rebuild a lost state, so both sources cut off.
    cutoff = state.get("created_at") if state.get("baseline_source") in ("lazy", "session_start") else None
    for event in timeline[table["start"]:]:
        if event["kind"] != "user" or _order(event) <= _order(table["shown"]):
            continue
        if cutoff and _time(event["created_at"]) < _time(cutoff):
            continue
        for verb, key in parse_commands(event["text"]):
            if key == table["id"]:
                table["approval"] = event if verb == "批准" else None
    if table["id"] in state.get("closed_plans", []):
        table["closed_approval"] = table["approval"]
        table["approval"] = None
    return table


def _partial(file):
    return file["index"] not in (None, file["base"], file["worktree"])


def session_changes(repo_state):
    return {
        (repo, path): file
        for repo, data in repo_state.items()
        for path, file in data["candidates"].items()
        if file["worktree"] != file["base"] or _partial(file)
    }


def _matches(path, patterns):
    return any(path == p or (p.endswith("/") and path.startswith(p)) for p in patterns)


def _later(receipt, approval):
    return bool(approval and receipt.get("finished_at")
                and _time(receipt["finished_at"]) > _time(approval["created_at"]))


def _waiver_version(file):
    return {"worktree": file["worktree"], "index": file["index"] if _partial(file) else None}


def _unsaved_waiver(timeline, saved):
    event = next((e for e in reversed(timeline) if e["kind"] == "user"
                  and ("豁免验收", None) in parse_commands(e["text"])), None)
    return None if not event or (saved and _order(saved) >= _order(event)) else event


def _waiver(session, changes, patch):
    saved = session["state"].get("waiver") or {}
    event = _unsaved_waiver(session["timeline"], saved)
    if not event:
        return saved
    repos = {}
    for (repo, path), file in changes.items():
        modified = session.get("mtimes", {}).get(repo, {}).get(path)
        if file["worktree"] == "<deleted>" or (modified and _time(modified) <= _time(event["created_at"])):
            repos.setdefault(repo, {"files": {}})["files"][path] = _waiver_version(file)
    patch["waiver"] = {
        "created_at": event["created_at"], "step_index": event["step_index"], "repos": repos,
    }
    return patch["waiver"]


def _waived(waiver, key, file):
    repo, path = key
    saved = waiver.get("repos", {}).get(repo, {}).get("files", {}).get(path)
    return saved == _waiver_version(file)


def _accepted(receipt):
    return (receipt.get("scene") == "review" and receipt.get("error_class") == "complete"
            and receipt.get("verdict") == "ACCEPT" and receipt.get("blocking_count") == 0)


def _reviewed(receipt, baseline, key, file):
    repo, path = key
    snapshot = receipt.get("coverage_snapshot") or {}
    entry = snapshot.get("repos", {}).get(repo, {})
    return (not _partial(file) and repo in baseline and "base" in entry
            and entry["base"] == baseline[repo]["head_oid"]
            and entry.get("files", {}).get(path, {}).get("worktree") == file["worktree"])


def _work_matches(receipt, changes):
    snapshot = receipt.get("work_snapshot") or {}
    repos = snapshot.get("repos")
    return bool(repos) and all(
        not _partial(file) and repos.get(repo, {}).get("files", {}).get(path) == file["worktree"]
        for (repo, path), file in changes.items()
    )


def _coding(plan):
    return [u for u in plan["valid"] if _self(u) or _delegated(u)]


def _work(session, plan, changes):
    repairs = set()
    covered = False
    if not plan:
        return repairs, covered
    approval = plan["approval"] or plan.get("closed_approval")
    coding = _coding(plan)
    units = {u["name"]: u for u in coding if u["scene"] == "work"}
    for receipt in session["receipts"]:
        if (receipt.get("scene") != "work" or receipt.get("error_class") != "complete"
                or not _later(receipt, approval)):
            continue
        name = session.get("work_units", {}).get(receipt.get("spec_hash"))
        if name is None and len(units) == 1:
            name = next(iter(units))
        if name not in units:
            continue
        for path in receipt.get("changed_files") or []:
            if _matches(path, units[name]["files"]):
                repairs.add(path)
        if len(coding) == 1 and _work_matches(receipt, changes):
            covered = True
    return repairs, covered


def _coverage(session, plan, changes, patch):
    waiver = _waiver(session, changes, patch)
    repairs, work = _work(session, plan, changes)
    accepted = [r for r in session["receipts"] if _accepted(r)]
    baseline = session.get("baseline", session["state"].get("repos", {}))
    uncovered = [
        key for key, file in changes.items()
        if not work and not _waived(waiver, key, file)
        and not any(_reviewed(r, baseline, key, file) for r in accepted)
    ]
    approval = plan and plan["approval"]
    if approval and not uncovered and (
        work or (waiver and _order(waiver) > _order(approval))
        or any(_later(r, approval) for r in accepted)
    ):
        patch["closed_plans"] = [*session["state"].get("closed_plans", []), plan["id"]]
        plan["closed_approval"] = plan["approval"]
        plan["approval"] = None
    return uncovered, repairs


def _bucket(timeline):
    return next((e["step_index"] for e in reversed(timeline) if e["kind"] == "user"), None)


def evaluate(session):
    timeline = session["timeline"]
    plan = current_plan(timeline, session["state"])
    changes = session_changes(session["repo_state"])
    patch = {}
    uncovered, repairs = _coverage(session, plan, changes, patch)
    approval = plan and plan["approval"]
    units = plan["valid"] if approval else []
    return {
        "plan": plan, "changes": changes, "receipts": session["receipts"],
        "delegated": [p for u in units if _delegated(u) for p in u["files"]],
        "self": [u for u in units if _self(u)], "r3": repairs if approval else set(),
        "uncovered": uncovered, "state_patch": patch,
        "bucket": _bucket(timeline),
        "failed_reviews": sum(
            1 for r in session["receipts"]
            if r.get("scene") == "review" and r.get("verdict") != "ACCEPT" and _later(r, approval)
        ),
    }


def _decision(context, decision="allow", code="allowed", reason=""):
    return {"decision": decision, "reason_code": code, "reason": reason,
            "state_patch": context["state_patch"]}


def _unapproved(context):
    plan = context["plan"]
    if plan and plan["duplicate"]:
        return _decision(context, "deny", "duplicate_plan_id",
                         "Use a new Plan-ID for a different assignment table and obtain approval.")
    if plan and plan.get("closed_approval"):
        return _decision(context, "deny", "no_approved_plan",
                         f"{plan['id']} closed once its changes were covered. Committing needs no table, "
                         "so run git commit directly. Before new edits, show a new Plan-ID table "
                         "and wait for 批准 <编号>.")
    return _decision(context, "deny", "no_approved_plan",
                     "Show the assignment table with Plan-ID: P<number>, end the turn, "
                     "and wait for the user to reply with 批准 <编号>.")


def edit_gate(context, path, *, subagent=False, temporary=False):
    if subagent or not path or temporary or is_coordination_relpath(path):
        return _decision(context)
    if not context["plan"] or not context["plan"]["approval"]:
        return _unapproved(context)
    if path in context["r3"]:
        return _decision(context, code="returned_file")
    if _matches(path, context["delegated"]):
        return _decision(context, "deny", "delegated_file", f"{path} belongs to a delegated unit.")
    if not context["self"]:
        return _decision(context, "deny", "no_self_unit",
                         "The approved assignment table has no coding unit with who=self.")
    return _decision(context)


_COMPLEX = re.compile(
    r"(?im)^[ \t]*(?:[-*+][ \t]+|#{1,6}[ \t]+)?(?:\*\*|`)?Plan:(?:\*\*|`)?[ \t]*`?complex(?:\*\*|`)?(?:[ \t\r]|$)"
)
_CODEX_HASH = re.compile(r"(?:^|[\s\-*+`])(?:\*\*)?Codex:(?:\*\*)?\s*`?([0-9a-fA-F]{64})\b")
_SECTIONS = (
    r"一致结论|agreed\s+conclusions", r"采纳增量|adopted\s+additions",
    r"代码核验排除项|excluded\s+after\s+code\s+check", r"待拍板分歧|open\s+disagreements",
)


def _plan_error(text, parsed, receipts):
    if parsed["invalid"]:
        bad = parsed["invalid"][0]
        return f"Invalid Unit line ({bad['reason']}): {bad['line']}"
    if not parsed["valid"]:
        return "Declare at least one Unit: line."
    if not _COMPLEX.search(text):
        return None
    if any(not re.search(pattern, text, re.IGNORECASE) for pattern in _SECTIONS):
        return "Include the four merge sections for Plan: complex."
    match = _CODEX_HASH.search(text)
    if not match or not any(
        r.get("spec_hash") == match[1].lower() and r.get("scene") == "plan"
        and r.get("error_class") == "complete" for r in receipts
    ):
        return "Cite Codex: <64-hex spec_hash> from a complete scene=plan receipt."
    return None


def _conflict(context, unit):
    if unit["who"] == "self":
        if _self(unit) and not context["self"]:
            return True
        return any(_matches(p, [q]) or _matches(q, [p])
                   for p in unit["files"] for q in context["delegated"])
    if unit["scene"] == "work":
        return not any(u["scene"] == "work" and u["name"] == unit["name"]
                       for u in context["plan"]["valid"])
    return False


def plan_gate(context, text, *, subagent=False):
    if subagent:
        return _decision(context)
    parsed = parse_unit_lines(text)
    error = _plan_error(text, parsed, context["receipts"])
    if error:
        return _decision(context, "deny", "invalid_plan", error)
    if not context["plan"] or not context["plan"]["approval"]:
        if any(_self(u) or _delegated(u) for u in parsed["valid"]):
            return _unapproved(context)
    elif any(_conflict(context, u) for u in parsed["valid"]):
        return _decision(context, "deny", "plan_conflict",
                         "Use the delegated files and work unit names in the approved table.")
    return _decision(context)


_VALUE = r"""(?:[^\s"']*"[^"]*"|[^\s"']*'[^']*'|[^\s"']+)"""
_GIT = re.compile(
    r"""(?<![\w.-])git(?:\.exe)?["']?\s+"""
    rf"""(?:(?:-c\s*{_VALUE}|--(?:git-dir|work-tree|namespace|config-env)\s+{_VALUE}"""
    rf"""|--(?!(?:git-dir|work-tree|namespace|config-env)\s)[\w-]+(?:={_VALUE})?|-(?!c)\w+)\s+)*"""
    r"""["']?(?:commit|push)(?=$|[\s"')])""", re.IGNORECASE,
)


def is_commit_attempt(command):
    return any(_GIT.search(part) for part in re.split(r"[\r\n;&|]", command))


def _uncovered(context, decision):
    paths = ", ".join(posixpath.join(*key) for key in context["uncovered"])
    if context["failed_reviews"] >= 2:
        action = ("Stop patching. Ask the user to decide the remaining blockers: "
                  "authorize rework or reply with 豁免验收.")
    else:
        action = ("Obtain an ACCEPT review for these versions, provide a matching single "
                  "work unit receipt, or ask the user for 豁免验收.")
    if any(_partial(context["changes"][key]) for key in context["uncovered"]):
        action += " Reviews and work receipts never cover partially staged files: stage them fully in a separate command first."
    return _decision(context, decision, "unreviewed_changes", f"Uncovered files: {paths}. {action}")


def command_gate(context, command):
    if is_commit_attempt(command) and context["uncovered"]:
        return _uncovered(context, "deny")
    return _decision(context)


def stop_gate(context, *, continuation_active=False, pending_reason=""):
    if continuation_active is True:
        return _decision(context)
    if pending_reason:
        return _decision(context, "continue", "pending_contracts", pending_reason)
    if context["uncovered"]:
        return _uncovered(context, "continue")
    return _decision(context)


def may_change_state(timeline, state, plan, receipts):
    """Tell whether evaluate can return a state patch, which needs the state of every repository."""
    saved = state.get("waiver") or {}
    if _unsaved_waiver(timeline, saved):
        return True
    approval = plan and plan["approval"]
    if not approval:
        return False
    single = len(_coding(plan)) == 1
    return bool(saved and _order(saved) > _order(approval)) or any(
        _later(r, approval) and (_accepted(r) or (
            single and r.get("scene") == "work" and r.get("error_class") == "complete"))
        for r in receipts
    )


def read_context(session):
    """Inputs for classifying a read whose session holds one repository, too few to judge coverage."""
    plan = current_plan(session["timeline"], session["state"])
    changes = session_changes(session["repo_state"])
    approval = plan and plan["approval"]
    units = plan["valid"] if approval else []
    return {"plan": plan, "changes": changes, "self": [u for u in units if _self(u)],
            "r3": _work(session, plan, changes)[0] if approval else set(), "bucket": _bucket(session["timeline"]),
            "state_patch": {}}


def read_gate(context):
    return _decision(context)


def _read_exempt(context, read):
    path = read["path"]
    changed = any(p == path and read.get("repo", repo) == repo for repo, p in context["changes"])
    return (changed or is_coordination_relpath(path) or path in context["r3"]
            or any(_matches(path, u["files"]) for u in context["self"]))


def _read_key(read):
    return read.get("repo"), read["path"]


def classify_read(context, read, history):
    bucket = context["bucket"]
    rows = [r for r in history if r.get("bucket") == bucket and r.get("path")]
    path = read["path"]
    key = _read_key(read)
    same = [r for r in rows if _read_key(r) == key]
    output = read.get("host_output", False) or path.lower().split("/")[-1] == "output.txt"
    log = path.lower().endswith(".log") or output
    data = log or path.lower().endswith((".txt", ".jsonl", ".csv"))
    lines = read.get("line_count")
    paged = any(r.get("line_count") is not None for r in same)
    exempt = _read_exempt(context, read)
    counted = {_read_key(r) for r in rows if not r["exempt"]}
    return {
        "bucket": bucket, "exempt": exempt,
        "r1_gemini": data and read["file_size"] >= 30000 and (lines is None or lines > 150 or paged),
        "r1_gpt": log and read["read_bytes"] + sum(r["read_bytes"] for r in same) >= 32768,
        "r2_gemini": not exempt and key not in counted and len(counted) >= 10,
        "r2_gpt": len({_read_key(r) for r in rows} | {key}) >= 12
        and read["read_bytes"] + sum(r["read_bytes"] for r in rows) >= 131072,
    }


_SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".gemini-advisor"}


def _git(root, *args, data=b""):
    result = subprocess.run(["git", *args], cwd=root, input=data, capture_output=True,
                            timeout=5, check=True, env={**os.environ, "LC_ALL": "C"})
    return result.stdout


def repo_key(path):
    return os.path.normcase(os.path.realpath(path)).replace("\\", "/")


def repository_root(path):
    try:
        return repo_key(os.fsdecode(_git(path, "rev-parse", "--show-toplevel").rstrip(b"\n")))
    except subprocess.CalledProcessError as error:
        if error.returncode != 128 or b"not a git repository" not in error.stderr:
            raise
        return None


def _nested_roots(root, depth):
    if not depth:
        return
    with os.scandir(root) as entries:
        for entry in entries:
            if entry.name in _SKIP_DIRS or not entry.is_dir(follow_symlinks=False):
                continue
            info = entry.stat(follow_symlinks=False)
            if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                continue
            marker = Path(entry.path) / ".git"
            if not marker.is_symlink() and (marker.is_file() or marker.is_dir()):
                yield repo_key(entry.path)
            yield from _nested_roots(entry.path, depth - 1)


def discover_repos(roots):
    repos = set()
    for path in dict.fromkeys(roots):
        root = repository_root(path)
        if root:
            repos.add(root)
        repos.update(_nested_roots(path, 2))
    return sorted(repos)


def _head(root):
    try:
        return _git(root, "rev-parse", "--verify", "--quiet", "HEAD").decode().strip()
    except subprocess.CalledProcessError as error:
        if error.returncode != 1:
            raise
        return None


def _candidate_paths(root, roots, tree, exclude):
    args = ("--no-renames", "--name-only", "-z", tree, "--")
    output = (_git(root, "diff", *args) + _git(root, "diff", "--cached", *args)
              + _git(root, "ls-files", "--others", "--exclude-standard", "-z"))
    nested = {key[len(root) + 1:] for key in roots if key.startswith(root + "/")}
    paths = set()
    for path in os.fsdecode(output).split("\0"):
        if not path or path.endswith("/") or path.startswith(".gemini-advisor/") or exclude(path):
            continue
        key = os.path.normcase(path).replace("\\", "/")
        if not any(key == child or key.startswith(child + "/") for child in nested):
            paths.add(path)
    return sorted(paths)


def _objects(output, field, paths):
    values = {}
    for row in output.split(b"\0"):
        if row:
            meta, name = row.split(b"\t", 1)
            path = os.fsdecode(name)
            if path in paths:
                values[path] = meta.split()[field].decode()
    return values


def _hash_files(root, paths):
    # Git reads one C-quoted pathname per line.
    quoted = [b'"' + os.fsencode(p).replace(b"\\", b"\\\\").replace(b'"', b'\\"').replace(b"\n", b"\\n")
              + b'"\n' for p in paths]
    hashes = _git(root, "hash-object", "--stdin-paths", data=b"".join(quoted)).decode().splitlines()
    if len(hashes) != len(paths):
        raise ValueError("Git returned an incomplete list of blob IDs")
    return dict(zip(paths, hashes))


def _worktree(root, paths):
    versions, times, regular = {}, {}, []
    for path in paths:
        file = Path(root) / path
        try:
            info = file.lstat()
        except (FileNotFoundError, NotADirectoryError):
            versions[path] = "<deleted>"
            continue
        parent = repo_key(file.parent)
        if parent != root and not parent.startswith(root.rstrip("/") + "/"):
            versions[path] = "<deleted>"
            continue
        if stat.S_ISREG(info.st_mode):
            regular.append(path)
        elif stat.S_ISLNK(info.st_mode):
            target = os.fsencode(os.readlink(file))
            versions[path] = _git(root, "hash-object", "--stdin", data=target).decode().strip()
        else:
            versions[path] = "<deleted>"
            continue
        times[path] = datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat()
    if regular:
        versions.update(_hash_files(root, regular))
    return versions, times


def _tree(root, head):
    return head or _git(root, "hash-object", "-t", "tree", "--stdin").decode().strip()


def collect_baseline(roots, exclude=is_coordination_relpath):
    repos = {}
    for root in roots:
        head = _head(root)
        paths = _candidate_paths(root, roots, _tree(root, head), exclude)
        dirty, _ = _worktree(root, paths)
        repos[root] = {"head_oid": head, "dirty": dirty}
    return repos


def collect_repo_state(baseline, exclude=is_coordination_relpath, only=None):
    """Return candidate versions and modification times keyed by repository, optionally for `only` roots."""
    repos, mtimes = {}, {}
    for root, entry in baseline.items():
        if only is not None and root not in only:
            continue
        head = entry["head_oid"]
        tree = _tree(root, head)
        paths = _candidate_paths(root, baseline, tree, exclude)
        versions, mtimes[root] = _worktree(root, paths)
        candidates = {}
        repos[root] = {"head_oid": head, "candidates": candidates}
        if not paths:
            continue
        index = _objects(_git(root, "ls-files", "-s", "-z"), 1, versions)
        original = _objects(_git(root, "ls-tree", "-r", "-z", tree), 2, versions)
        for path in paths:
            base = entry["dirty"].get(path, original.get(path, "<absent>"))
            staged = index.get(path)
            if staged is None and path in original:
                staged = "<deleted>"
            elif staged == original.get(path) and path in entry["dirty"]:
                staged = None
            candidates[path] = {"base": base, "worktree": versions[path], "index": staged}
    return repos, mtimes
