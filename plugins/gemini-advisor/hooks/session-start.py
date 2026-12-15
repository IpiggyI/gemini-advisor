"""SessionStart hook: inject delegation card on parent sessions and prune aged state."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOK_DIR not in sys.path:
    sys.path.insert(0, HOOK_DIR)

from gemini_adapter import emit as _emit, is_subagent, load_state, read_input, state_dir  # noqa: E402
from unit_rules import resolve_cwd  # noqa: E402

RETENTION_SEC = 7 * 86400
FILE_ATTRIBUTE_REPARSE_POINT = 0x400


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


def _state_subdirs(directory):
    pointer = directory / "current-baseline.json"
    if _is_link_or_reparse(directory.parent) or _is_link_or_reparse(directory):
        return [], set()
    subdirs = [directory, directory / "read-budget"]
    keep = {pointer}
    if pointer.is_file():
        try:
            keep.add(directory / json.loads(pointer.read_text(encoding="utf-8"))["state_file"])
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"Cannot read baseline pointer: {error}", file=sys.stderr)
            return subdirs, keep
    subdirs.append(directory / "sessions")
    return subdirs, keep


def cleanup_old_state(cwd, directory):
    subdirs, keep = _state_subdirs(directory)
    state_root = Path(cwd) / ".gemini-advisor"
    if not _is_link_or_reparse(state_root) and state_root.is_dir():
        protected = _protected_pending_digests(state_root / "pending")
        subdirs.append(state_root / "running")
        if protected is not None:
            subdirs.append(state_root / "receipts")
    for subdir in subdirs:
        cutoff = time.time() - (30 * 86400 if subdir.name == "read-budget" else RETENTION_SEC)
        if _is_link_or_reparse(str(subdir)) or not subdir.is_dir():
            continue
        try:
            with os.scandir(subdir) as entries:
                for entry in entries:
                    if _is_link_or_reparse(entry.path) or not entry.is_file(follow_symlinks=False):
                        continue
                    if Path(entry.path) in keep:
                        continue
                    if subdir.name == "receipts" and _is_protected_receipt_file(entry.name, protected):
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                        if st.st_mtime < cutoff:
                            os.unlink(entry.path)
                    except OSError:
                        continue
        except OSError:
            continue


def main():
    data = read_input()
    if data is None or is_subagent(data):
        _emit({})
        return

    try:
        directory = state_dir(data)
        if isinstance(data.get("conversationId"), str) and data["conversationId"]:
            load_state(data, session_start=True, directory=directory)
        cleanup_old_state(resolve_cwd(data), directory)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Cannot initialize session state: {error}", file=sys.stderr)

    if os.environ.get("GEMINI_ADVISOR_SKIP_CARD") == "1":
        _emit({})
        return

    plugin_root = Path(os.environ.get("PLUGIN_ROOT") or Path(__file__).resolve().parents[1]).resolve()
    card_path = plugin_root / "skills" / "orchestration" / "delegation-card.md"
    try:
        card_template = card_path.read_text(encoding="utf-8")
    except OSError:
        _emit({})
        return

    if not card_template.strip():
        _emit({})
        return

    card_text = card_template.replace("{plugin_root}", str(plugin_root))
    _emit({"injectSteps": [{"systemMessage": {"systemMessage": card_text}}]})


if __name__ == "__main__":
    main()
