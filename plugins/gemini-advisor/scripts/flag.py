#!/usr/bin/env python3
"""Record a user or session flag event with recent receipt correlation."""
import argparse
import json
import os
from pathlib import Path
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
HOOKS_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, "..", "hooks"))
if HOOKS_DIR not in sys.path:
    sys.path.insert(0, HOOKS_DIR)

from telemetry import _utc_iso_z, encode_line, plugin_version  # noqa: E402


def find_last_spec_hash(state_dir, main_session_id):
    if not main_session_id:
        return None
    telemetry_path = state_dir / "telemetry.jsonl"
    if not telemetry_path.is_file():
        return None
    last_hash = None
    try:
        with telemetry_path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    rec = json.loads(stripped)
                except ValueError:
                    continue
                if not isinstance(rec, dict) or rec.get("event") != "runner_receipt":
                    continue
                rec_sid = rec.get("main_session_id") or rec.get("session_id")
                if rec_sid != main_session_id:
                    continue
                spec_hash = rec.get("spec_hash")
                if isinstance(spec_hash, str) and spec_hash.strip():
                    last_hash = spec_hash.strip()
    except OSError:
        return None
    return last_hash


def main(argv=None):
    parser = argparse.ArgumentParser(description="Append a diagnostic flag record.")
    parser.add_argument("--session-id", default=None, help="Conversation ID override.")
    parser.add_argument("note", nargs="*", help="Flag note text (reads stdin when omitted).")
    args = parser.parse_args(argv)

    if args.note:
        raw_note = " ".join(args.note)
    elif not sys.stdin.isatty():
        raw_note = sys.stdin.read()
    else:
        raw_note = ""

    note = raw_note.strip()
    if not note:
        sys.stderr.write("flag.py: note must not be empty\n")
        return 1

    main_session_id = args.session_id or os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or None
    state_dir = Path.home() / ".gemini-advisor"
    last_spec_hash = find_last_spec_hash(state_dir, main_session_id)

    record = {
        "v": 1,
        "event": "flag",
        "ts": _utc_iso_z(),
        "plugin_version": plugin_version(),
        "main_session_id": main_session_id,
        "last_spec_hash": last_spec_hash,
        "note": note,
    }
    try:
        line = encode_line(record)
        state_dir.mkdir(parents=True, exist_ok=True)
        target = state_dir / "flags.jsonl"
        fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            written = 0
            while written < len(line):
                written += os.write(fd, line[written:])
        finally:
            os.close(fd)
    except Exception as exc:
        sys.stderr.write(f"flag.py: failed to write flag: {exc}\n")
        return 1

    written_obj = json.loads(line.decode("utf-8"))
    out = {
        "ok": True,
        "path": str(target),
        "main_session_id": main_session_id,
        "last_spec_hash": last_spec_hash,
        "truncated": written_obj.get("truncated", []),
    }
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
