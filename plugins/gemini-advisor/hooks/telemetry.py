"""Home telemetry writer matching scripts/telemetry.mjs JSONL format."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

LINE_LIMIT = 4096
LIST_FIELDS = ("changed_files", "blocked_specs", "contracts", "wide_checks")


def _utc_iso_z():
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def plugin_version():
    manifest = Path(__file__).resolve().parents[1] / "plugin.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        version = data.get("version")
        return version if isinstance(version, str) else None
    except Exception:
        return None


def _encode(record):
    return (json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def encode_line(raw_record):
    record = dict(raw_record)
    line = _encode(record)
    if len(line) <= LINE_LIMIT:
        return line

    record["truncated"] = []
    other_strings = sorted(
        (
            k
            for k, v in record.items()
            if isinstance(v, str) and k not in ("event", "ts", "reason", "note")
        ),
        key=lambda k: len(record[k]),
        reverse=True,
    )
    for key in [*LIST_FIELDS, "reason", "note", *other_strings]:
        val = record.get(key)
        if not val or not isinstance(val, (str, list)):
            continue
        record["truncated"].append(key)
        low, high = 0, len(val) - 1
        while low <= high:
            mid = (low + high) // 2
            record[key] = val[:mid]
            if len(_encode(record)) <= LINE_LIMIT:
                low = mid + 1
            else:
                high = mid - 1
        record[key] = val[: max(high, 0)]
        line = _encode(record)
        if len(line) <= LINE_LIMIT:
            return line
    raise ValueError("telemetry line exceeds byte limit")


def append_event(event, fields=None, *, filename="telemetry.jsonl"):
    try:
        payload = dict(fields or {})
        main_session_id = (
            payload.get("main_session_id")
            or payload.get("session_id")
            or os.environ.get("ANTIGRAVITY_CONVERSATION_ID")
            or None
        )
        record = {
            "v": 1,
            "event": event,
            "ts": _utc_iso_z(),
            "plugin_version": plugin_version(),
            **payload,
            "main_session_id": main_session_id,
        }
        line = encode_line(record)
        state_dir = Path.home() / ".gemini-advisor"
        state_dir.mkdir(parents=True, exist_ok=True)
        target = state_dir / filename
        fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            written = 0
            while written < len(line):
                written += os.write(fd, line[written:])
        finally:
            os.close(fd)
    except Exception as exc:
        sys.stderr.write(f"[gemini-advisor] telemetry append failed: {exc}\n")
