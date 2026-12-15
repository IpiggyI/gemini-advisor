"""Check direct deliverable writes against the approved assignment table."""
import os
from pathlib import Path

import gate_core
import gemini_adapter
from unit_rules import (collect_workspace_roots, find_workspace_relpath, is_bare_temp_root,
                        is_coordination_relpath, is_temp_path)


def _target(data):
    call = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
    args = call.get("args") if isinstance(call.get("args"), dict) else {}
    target = args.get("Path") or args.get("path")
    root, relative = find_workspace_relpath(target, collect_workspace_roots(data))
    if root is None or is_coordination_relpath(relative):
        return None
    if is_bare_temp_root(root) or (is_temp_path(target) and not is_temp_path(root)):
        return None

    # The closest root can be a nested cwd. Assignment paths start at the workspace root.
    path = Path(target).resolve()
    try:
        return Path(os.path.relpath(path, gemini_adapter.workspace_root(data))).as_posix()
    except ValueError:
        # A workspace on another Windows drive has no relative path to the first root.
        return path.as_posix()


def main():
    data = gemini_adapter.read_input()
    target = _target(data) if data and not gemini_adapter.is_subagent(data) else None
    if not target:
        gemini_adapter.emit({"decision": "allow", "reason": ""})
        return
    session = gemini_adapter.load_session(data, require_git=False)
    if session is None:
        gemini_adapter.emit({"decision": "allow", "reason": "Transcript unavailable."})
        return

    result = gate_core.edit_gate(gate_core.evaluate(session), target)
    gemini_adapter.apply_state_patch(data, result["state_patch"])
    gemini_adapter.emit({"decision": result["decision"], "reason": result["reason"]})


if __name__ == "__main__":
    main()
