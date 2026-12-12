"""SessionStart hook: inject delegation card on parent sessions and prune aged state."""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOK_DIR not in sys.path:
    sys.path.insert(0, HOOK_DIR)

from telemetry import append_event  # noqa: E402
from unit_rules import is_subagent, resolve_cwd  # noqa: E402

RETENTION_SEC = 7 * 86400
FILE_ATTRIBUTE_REPARSE_POINT = 0x400


def _emit(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _is_link_or_reparse(path_str):
    try:
        st = os.lstat(path_str)
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)


def _protected_pending_digests(pending_dir):
    try:
        st = os.lstat(str(pending_dir))
    except FileNotFoundError:
        return set()
    except OSError:
        return None
    if stat.S_ISLNK(st.st_mode):
        return None
    attrs = getattr(st, "st_file_attributes", 0)
    if (attrs & FILE_ATTRIBUTE_REPARSE_POINT) or not stat.S_ISDIR(st.st_mode):
        return None
    digests = set()
    try:
        with os.scandir(pending_dir) as entries:
            for entry in entries:
                if _is_link_or_reparse(entry.path):
                    return None
                if not entry.name.endswith(".json"):
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                data = Path(entry.path).read_bytes()
                digests.add(hashlib.sha256(data).hexdigest())
    except OSError:
        return None
    return digests


def _is_protected_receipt_file(name, protected_digests):
    for digest in protected_digests:
        if name == f"{digest}.json" or name.startswith(f"{digest}.verification-"):
            return True
    return False


def cleanup_old_state(cwd):
    state_root = Path(cwd) / ".gemini-advisor"
    if _is_link_or_reparse(str(state_root)) or not state_root.is_dir():
        return 0
    protected = _protected_pending_digests(state_root / "pending")
    subdirs = ("running", "state") if protected is None else ("receipts", "running", "state")
    cutoff = time.time() - RETENTION_SEC
    removed = 0
    for subdir_name in subdirs:
        subdir = state_root / subdir_name
        if _is_link_or_reparse(str(subdir)) or not subdir.is_dir():
            continue
        try:
            with os.scandir(subdir) as entries:
                for entry in entries:
                    if _is_link_or_reparse(entry.path) or not entry.is_file(follow_symlinks=False):
                        continue
                    if subdir_name == "receipts" and _is_protected_receipt_file(entry.name, protected):
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                        if st.st_mtime < cutoff:
                            os.unlink(entry.path)
                            removed += 1
                    except OSError:
                        continue
        except OSError:
            continue
    return removed


def main():
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        _emit({})
        return
    if not isinstance(data, dict):
        _emit({})
        return

    conv_id = data.get("conversationId")
    cwd = resolve_cwd(data)
    model_name = data.get("modelName")
    main_session_id = conv_id if isinstance(conv_id, str) and conv_id else None

    subagent = is_subagent(data)
    skip_env = os.environ.get("GEMINI_ADVISOR_SKIP_CARD") == "1"
    if subagent or skip_env:
        append_event(
            "session_start",
            {
                "session_id": main_session_id,
                "main_session_id": data.get("rootConversationId") if subagent else main_session_id,
                "cwd": cwd,
                "card": "skipped",
                "skip_reason": "subagent" if subagent else "env",
                "model_name": model_name,
            },
        )
        _emit({})
        return

    cleaned = cleanup_old_state(cwd)
    plugin_root = Path(os.environ.get("PLUGIN_ROOT") or Path(__file__).resolve().parents[1]).resolve()
    card_path = plugin_root / "skills" / "orchestration" / "delegation-card.md"
    try:
        card_template = card_path.read_text(encoding="utf-8")
    except OSError:
        append_event(
            "session_start",
            {
                "session_id": main_session_id,
                "main_session_id": main_session_id,
                "cwd": cwd,
                "card": "missing",
                "cleaned_count": cleaned,
                "model_name": model_name,
            },
        )
        _emit({})
        return

    if not card_template.strip():
        append_event(
            "session_start",
            {
                "session_id": main_session_id,
                "main_session_id": main_session_id,
                "cwd": cwd,
                "card": "missing",
                "cleaned_count": cleaned,
                "model_name": model_name,
            },
        )
        _emit({})
        return

    card_text = card_template.replace("{plugin_root}", str(plugin_root))
    append_event(
        "session_start",
        {
            "session_id": main_session_id,
            "main_session_id": main_session_id,
            "cwd": cwd,
            "card": "injected",
            "cleaned_count": cleaned,
            "model_name": model_name,
        },
    )
    _emit({"injectSteps": [{"systemMessage": {"systemMessage": card_text}}]})


if __name__ == "__main__":
    main()
