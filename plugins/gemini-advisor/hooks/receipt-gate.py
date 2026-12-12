"""Stop hook: block claiming completion while pending specs lack complete receipts."""
import glob
import hashlib
import json
import os
import sys
import time

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOK_DIR not in sys.path:
    sys.path.insert(0, HOOK_DIR)

from telemetry import append_event  # noqa: E402
from unit_rules import resolve_cwd  # noqa: E402

# Keep in step with MARKER_STALE_MS in scripts/runner-common.mjs.
MARKER_STALE_SEC = 180


def allow():
    sys.stdout.write(json.dumps({"decision": "allow"}) + "\n")


def block(reason):
    sys.stdout.write(json.dumps({"decision": "continue", "reason": reason}, ensure_ascii=False) + "\n")


def runner_in_flight(cwd, digest):
    marker = os.path.join(cwd, ".gemini-advisor", "running", digest + ".json")
    try:
        return time.time() - os.path.getmtime(marker) < MARKER_STALE_SEC
    except OSError:
        return False


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        allow()
        return
    if not isinstance(data, dict):
        allow()
        return
    # Allow stopping after a Stop-hook continuation turn to prevent infinite loops.
    if data.get("continuationActive") is True:
        allow()
        return
    term = data.get("terminationReason")
    if isinstance(term, str) and term and term != "NO_TOOL_CALL":
        allow()
        return

    cwd = resolve_cwd(data)
    pending_dir = os.path.join(cwd, ".gemini-advisor", "pending")
    if not os.path.isdir(pending_dir):
        allow()
        return

    spec_paths = sorted(glob.glob(os.path.join(pending_dir, "*.json")))
    if not spec_paths:
        allow()
        return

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

    conv_id = data.get("conversationId")
    conv_key = conv_id if isinstance(conv_id, str) and conv_id else None
    append_event(
        "receipt_gate",
        {
            "session_id": conv_key,
            "main_session_id": data.get("rootConversationId") or conv_key,
            "cwd": cwd,
            "decision": "continue" if unmatched else "allow",
            "blocked_specs": unmatched,
        },
    )

    if unmatched:
        plugin_root = os.environ.get("PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        runner_script = os.path.join(plugin_root, "scripts", "run-codex.mjs")
        wait_script = os.path.join(plugin_root, "scripts", "wait-receipt.mjs")
        block(
            "RECEIPT GATE: pending spec(s) without a complete receipt and with no runner in flight: "
            + ", ".join(unmatched)
            + f". Run `node \"{runner_script}\" --spec .gemini-advisor/pending/<file> "
            f"--cwd \"{cwd}\"` (or wait for an active background run via `node \"{wait_script}\" --spec-hash <hash> --cwd \"{cwd}\"` "
            "with WaitMsBeforeAsync: 500 and end the turn to wait for completion). If the task was re-routed or abandoned, delete "
            "the pending spec file and disclose that to the user before finishing."
        )
        return
    allow()


if __name__ == "__main__":
    main()
