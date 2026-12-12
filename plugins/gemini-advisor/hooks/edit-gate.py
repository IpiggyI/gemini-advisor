"""PreToolUse(write_file|edit_file) hook: deny-once when deliverables lack a coding Unit or approved plan."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOK_DIR not in sys.path:
    sys.path.insert(0, HOOK_DIR)

from telemetry import append_event  # noqa: E402
from unit_rules import (  # noqa: E402
    collect_workspace_roots,
    find_workspace_relpath,
    is_bare_temp_root,
    is_coordination_relpath,
    is_subagent,
    is_temp_path,
    parse_unit_lines,
)


def _allow():
    sys.stdout.write(json.dumps({"decision": "allow"}) + "\n")


def _deny(reason):
    sys.stdout.write(json.dumps({"decision": "deny", "reason": f"gemini-advisor edit gate: {reason}"}, ensure_ascii=False) + "\n")


def _resolve_transcript(raw_path):
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None
    p = Path(raw_path)
    if p.name == "transcript.jsonl":
        full_candidate = p.parent / "transcript_full.jsonl"
        if full_candidate.is_file():
            return full_candidate
    return p if p.is_file() else None


def _read_jsonl_tolerant(path):
    entries = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                except ValueError:
                    continue
                if isinstance(obj, dict):
                    entries.append(obj)
    except OSError:
        return None
    return entries


def _has_approved_plan(tail):
    for idx, entry in enumerate(tail):
        if entry.get("type") != "PLANNER_RESPONSE":
            continue
        tcs = entry.get("tool_calls")
        if not isinstance(tcs, list):
            continue
        plan_ok = False
        for tc in tcs:
            if not isinstance(tc, dict) or tc.get("name") != "exit_plan_mode":
                continue
            args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
            plan_text = args.get("plan")
            if isinstance(plan_text, str) and parse_unit_lines(plan_text)["valid"]:
                plan_ok = True
                break
        if not plan_ok:
            continue
        for later in tail[idx + 1 :]:
            ltype = later.get("type")
            content = str(later.get("content") or "")
            if ltype == "GENERIC" and later.get("status") == "DONE" and "Plan mode is off" in content:
                return True
            if ltype == "SYSTEM_MESSAGE" and "Plan mode is off" in content:
                return True
    return False


def _scan_visible_units(tail):
    saw_readonly_self = False
    saw_non_self = False
    for entry in tail:
        if entry.get("type") != "PLANNER_RESPONSE":
            continue
        # Only inspect model-visible content, never hidden thinking traces.
        content = entry.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        for unit in parse_unit_lines(content)["valid"]:
            if unit["who"] == "self":
                if not unit["readonly"]:
                    return "unit_present"
                saw_readonly_self = True
            else:
                saw_non_self = True
    if saw_readonly_self:
        return "readonly_unit"
    if saw_non_self:
        return "non_self_unit"
    return "missing_unit"


def _claim_deny_once_lock(lock_dir, lock_name, metadata):
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_path = lock_dir / lock_name
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return "already_locked"
    try:
        os.write(fd, (json.dumps(metadata, ensure_ascii=False) + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    return "locked"


def _deny_reason(reason_code):
    if reason_code == "readonly_unit":
        return (
            "the latest `Unit:` line uses a read-only basis (investigate/diagnose/readonly). "
            "Declare a new coding-stage line such as `Unit: <slug> who=self basis=<implementation reason>` before editing deliverables, "
            "or propose a plan / dispatch `codex` for multi-module work."
        )
    if reason_code == "non_self_unit":
        return (
            "the declared `Unit:` line assigns work away from `who=self`. "
            "Either invoke the delegated lane (`codex` / `swarm` / `research`) or output `Unit: <slug> who=self basis=<reason>` before editing directly."
        )
    return (
        "missing a coding `Unit:` line (or approved `exit_plan_mode`) for deliverable edits after the latest user message. "
        "For bounded local edits, output `Unit: <slug> who=self basis=<reason>` first; for new features or 2+ modules, draft a plan or dispatch `codex` (`scene=work`)."
    )


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        _allow()
        return
    if not isinstance(data, dict) or is_subagent(data):
        _allow()
        return

    tool_call = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
    tool_name = tool_call.get("name") or ""
    args = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
    target = args.get("Path") or args.get("path") or ""
    if not isinstance(target, str) or not target.strip():
        _allow()
        return
    roots = collect_workspace_roots(data)
    matched_root, rel_posix = find_workspace_relpath(target, roots)
    if matched_root is None or rel_posix is None:
        _allow()
        return
    if is_bare_temp_root(matched_root) or (is_temp_path(target) and not is_temp_path(matched_root)):
        _allow()
        return
    if is_coordination_relpath(rel_posix):
        _allow()
        return

    transcript_path = _resolve_transcript(data.get("transcriptPath"))
    if transcript_path is None:
        _allow()
        return
    entries = _read_jsonl_tolerant(transcript_path)
    if not entries:
        _allow()
        return

    last_user_pos = None
    last_user_step_idx = None
    for idx in range(len(entries) - 1, -1, -1):
        row = entries[idx]
        if row.get("type") == "USER_INPUT" and row.get("source") == "USER_EXPLICIT":
            last_user_pos = idx
            step = row.get("step_index")
            last_user_step_idx = step if isinstance(step, int) else idx
            break
    if last_user_pos is None:
        _allow()
        return

    tail = entries[last_user_pos + 1 :]
    conv_id = data.get("conversationId")
    conv_key = conv_id if isinstance(conv_id, str) and conv_id else "unknown"

    if _has_approved_plan(tail):
        append_event(
            "edit_gate",
            {
                "session_id": conv_key,
                "main_session_id": conv_key,
                "cwd": matched_root,
                "decision": "allow",
                "reason_code": "approved_plan",
                "tool_name": tool_name,
            },
        )
        _allow()
        return

    unit_status = _scan_visible_units(tail)
    if unit_status == "unit_present":
        append_event(
            "edit_gate",
            {
                "session_id": conv_key,
                "main_session_id": conv_key,
                "cwd": matched_root,
                "decision": "allow",
                "reason_code": "unit_present",
                "tool_name": tool_name,
            },
        )
        _allow()
        return

    lock_digest = hashlib.sha256(f"{conv_key}:{last_user_step_idx}".encode("utf-8")).hexdigest()
    lock_name = f"edit-deny-{lock_digest}.lock"
    meta = {"conversation_id": conv_key, "step_index": last_user_step_idx, "reason_code": unit_status}

    lock_outcome = None
    for candidate_dir in (
        Path(matched_root) / ".gemini-advisor" / "state",
        Path(tempfile.gettempdir()) / "gemini-advisor-state",
    ):
        try:
            lock_outcome = _claim_deny_once_lock(candidate_dir, lock_name, meta)
            break
        except OSError:
            continue

    if lock_outcome is None:
        _allow()
        return

    if lock_outcome == "locked":
        append_event(
            "edit_gate",
            {
                "session_id": conv_key,
                "main_session_id": conv_key,
                "cwd": matched_root,
                "decision": "deny",
                "reason_code": unit_status,
                "tool_name": tool_name,
            },
        )
        _deny(_deny_reason(unit_status))
    else:
        append_event(
            "edit_gate",
            {
                "session_id": conv_key,
                "main_session_id": conv_key,
                "cwd": matched_root,
                "decision": "allow_after_deny",
                "reason_code": unit_status,
                "tool_name": tool_name,
            },
        )
        _allow()


if __name__ == "__main__":
    main()
