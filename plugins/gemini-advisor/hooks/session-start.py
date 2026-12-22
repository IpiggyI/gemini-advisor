"""SessionStart hook: inject delegation card on parent sessions and prune expired runner files."""
import hashlib
import os
from pathlib import Path
import stat
import sys
import time

HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
if HOOK_DIR not in sys.path:
    sys.path.insert(0, HOOK_DIR)

from unit_rules import emit as _emit, is_subagent, read_input, resolve_cwd  # noqa: E402

RETENTION_SEC = 30 * 86400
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


def prune(directory, protected=()):
    if protected is None or _is_link_or_reparse(directory.parent) or _is_link_or_reparse(directory):
        return
    cutoff = time.time() - RETENTION_SEC
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if _is_link_or_reparse(entry.path) or _is_protected_receipt_file(entry.name, protected):
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                    if stat.S_ISREG(st.st_mode) and st.st_mtime < cutoff:
                        os.unlink(entry.path)
                except OSError:
                    continue
    except OSError as error:
        print(f"Cannot prune {directory}: {error}", file=sys.stderr)


def cleanup_expired(cwd):
    root = Path(cwd) / ".gemini-advisor"
    if not _is_link_or_reparse(root):
        prune(root / "running")
        prune(root / "receipts", _protected_pending_digests(root / "pending"))


def main():
    data = read_input()
    if data is None or is_subagent(data):
        _emit({})
        return

    try:
        cleanup_expired(resolve_cwd(data))
    except (OSError, ValueError) as error:
        print(f"Cannot prune runner files: {error}", file=sys.stderr)

    try:
        prune(Path.home() / ".gemini-advisor" / "reminded")
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Cannot prune reminder markers: {error}", file=sys.stderr)

    if os.environ.get("GEMINI_ADVISOR_SKIP_CARD") == "1":
        _emit({})
        return

    try:
        plugin_root = Path(os.environ.get("PLUGIN_ROOT") or Path(__file__).resolve().parents[1]).resolve()
        card_path = plugin_root / "skills" / "orchestration" / "delegation-card.md"
        card_template = card_path.read_text(encoding="utf-8")
    except (OSError, RuntimeError, ValueError):
        _emit({})
        return

    if not card_template.strip():
        _emit({})
        return

    card_text = card_template.replace("{plugin_root}", str(plugin_root))
    _emit({"injectSteps": [{"systemMessage": {"systemMessage": card_text}}]})


if __name__ == "__main__":
    main()
