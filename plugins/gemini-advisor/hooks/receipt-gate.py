"""Stop hook: block claiming completion while pending specs lack receipts.

Specs queued for the codex runner live in <cwd>/.gemini-advisor/pending/.
The runner writes a receipt keyed by the spec file's sha256 and deletes the
pending spec on success. While a runner works on a spec it refreshes
<cwd>/.gemini-advisor/running/<sha256>.json; a fresh marker means the lane is
in flight, so the stop is allowed and the harness wakes the session when the
backgrounded command exits. A pending spec with neither a complete receipt nor
a fresh marker blocks stopping with decision=continue. Deliberately fail-open on
malformed input: this gate only backstops the main session itself.
"""
import glob
import hashlib
import json
import os
import sys
import time

# Keep in step with MARKER_STALE_MS in scripts/run-codex.mjs.
MARKER_STALE_SEC = 180


def allow():
    sys.stdout.write(json.dumps({"decision": "allow"}) + "\n")


def block(reason):
    sys.stdout.write(json.dumps({"decision": "continue", "reason": reason}) + "\n")


def resolve_cwd(data):
    cwd = data.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        return cwd
    workspace_paths = data.get("workspacePaths")
    if isinstance(workspace_paths, list):
        for entry in workspace_paths:
            if isinstance(entry, str) and entry.strip():
                return entry
    return os.getcwd()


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

    unmatched = []
    for spec_path in sorted(glob.glob(os.path.join(pending_dir, "*.json"))):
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
        block(
            "RECEIPT GATE: pending spec(s) without a complete receipt and with no runner in flight: "
            + ", ".join(unmatched)
            + ". Run `node <plugin-root>/scripts/run-codex.mjs --spec .gemini-advisor/pending/<file> "
            "--cwd <repo>` via run_command (set WaitMsBeforeAsync: 500 when running in the background "
            "and end the turn to wait for completion). If the task was re-routed or abandoned, delete "
            "the pending spec file and disclose that to the user before finishing."
        )
        return
    allow()


if __name__ == "__main__":
    main()
