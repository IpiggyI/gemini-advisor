"""Check pending contracts and file coverage at Stop."""
import glob
import hashlib
import json
import os
import time

import gate_core
import gemini_adapter as adapter

# Keep in step with MARKER_STALE_MS in scripts/runner-common.mjs.
MARKER_STALE_SEC = 180


def runner_in_flight(cwd, digest):
    marker = os.path.join(cwd, ".gemini-advisor", "running", digest + ".json")
    try:
        return time.time() - os.path.getmtime(marker) < MARKER_STALE_SEC
    except OSError:
        return False


def pending_reason(cwd):
    pending_dir = os.path.join(cwd, ".gemini-advisor", "pending")
    if not os.path.isdir(pending_dir):
        return ""

    spec_paths = sorted(glob.glob(os.path.join(pending_dir, "*.json")))
    if not spec_paths:
        return ""

    unmatched = []
    for spec_path in spec_paths:
        name = os.path.basename(spec_path)
        try:
            with open(spec_path, "rb") as f:
                digest = hashlib.sha256(f.read()).hexdigest()
        except OSError:
            unmatched.append(name)
            continue
        if runner_in_flight(cwd, digest):
            continue
        receipt_path = os.path.join(cwd, ".gemini-advisor", "receipts", digest + ".json")
        try:
            with open(receipt_path, encoding="utf-8") as f:
                receipt = json.load(f)
        except (OSError, ValueError):
            unmatched.append(name + " (no receipt)")
            continue
        if not isinstance(receipt, dict) or receipt.get("error_class") != "complete":
            status = receipt.get("error_class") if isinstance(receipt, dict) else "invalid"
            unmatched.append("%s (receipt: %s)" % (name, status))

    if unmatched:
        plugin_root = os.environ.get("PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        runner_script = os.path.join(plugin_root, "scripts", "run-codex.mjs")
        wait_script = os.path.join(plugin_root, "scripts", "wait-receipt.mjs")
        return (
            "RECEIPT GATE: pending spec(s) without a complete receipt and with no runner in flight: "
            + ", ".join(unmatched)
            + f". Run `node \"{runner_script}\" --spec .gemini-advisor/pending/<file> "
            f"--cwd \"{cwd}\"` (or wait for an active background run via `node \"{wait_script}\" --spec-hash <hash> --cwd \"{cwd}\"` "
            "with WaitMsBeforeAsync: 500 and end the turn to wait for completion). If the task was re-routed or abandoned, delete "
            "the pending spec file and disclose that to the user before finishing."
        )
    return ""


def main():
    data = adapter.read_input()
    if not data:
        adapter.emit({"decision": "allow"})
        return
    term = data.get("terminationReason")
    stopping = data.get("continuationActive") is True or (
        isinstance(term, str) and bool(term) and term != "NO_TOOL_CALL")
    pending = "" if stopping else pending_reason(adapter.resolve_cwd(data))
    # The main conversation owns acceptance; a subagent stop checks pending contracts only.
    main = data.get("conversationId") and not adapter.is_subagent(data)
    session = adapter.load_session(data) if main else None
    if session is None:
        adapter.emit({"decision": "continue", "reason": pending} if pending else {"decision": "allow"})
        return

    result = gate_core.stop_gate(gate_core.evaluate(session), continuation_active=stopping,
                                 pending_reason=pending)
    patch = result["state_patch"]
    patch.update(adapter.tally_commands(data, session["state"]))
    adapter.apply_state_patch(data, patch)
    output = {"decision": result["decision"]}
    if result["reason"]:
        output["reason"] = result["reason"]
    adapter.emit(output)


if __name__ == "__main__":
    main()
