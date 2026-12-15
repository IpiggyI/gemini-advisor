"""Shared Unit-line parsing, subagent detection, and workspace path rules."""
import os
import tempfile


def __getattr__(name):
    if name in (
        "UNIT_LINE_PREFIX_RE", "UNIT_FIELD_RE", "UNIT_WHO_VALUES", "UNIT_SCENE_VALUES",
        "READONLY_BASIS_RE", "EXEMPT_DIR_PREFIXES", "EXEMPT_ROOT_FILES",
    ):
        import gate_core
        return getattr(gate_core, name)
    raise AttributeError(name)


def is_subagent(data):
    if not isinstance(data, dict):
        return False
    conv = data.get("conversationId")
    root = data.get("rootConversationId")
    return (
        isinstance(conv, str)
        and bool(conv.strip())
        and isinstance(root, str)
        and bool(root.strip())
        and conv != root
    )


def resolve_cwd(data):
    if isinstance(data, dict):
        cwd = data.get("cwd")
        if isinstance(cwd, str) and cwd.strip():
            return cwd
        ws = data.get("workspacePaths")
        if isinstance(ws, list):
            for entry in ws:
                if isinstance(entry, str) and entry.strip():
                    return entry
    return os.getcwd()


def collect_workspace_roots(data):
    roots = []
    if isinstance(data, dict):
        ws = data.get("workspacePaths")
        if isinstance(ws, list):
            for entry in ws:
                if isinstance(entry, str) and entry.strip():
                    roots.append(entry)
        cwd = data.get("cwd")
        if isinstance(cwd, str) and cwd.strip() and cwd not in roots:
            roots.append(cwd)
    return roots


def parse_unit_lines(text):
    import gate_core
    return gate_core.parse_unit_lines(text)


def is_coordination_relpath(rel_posix):
    import gate_core
    return gate_core.is_coordination_relpath(rel_posix)


def _norm_slash_lower(path_str):
    return os.path.normcase(os.path.realpath(path_str)).replace("\\", "/").rstrip("/") + "/"


def is_temp_path(target_path):
    if not isinstance(target_path, str) or not target_path.strip():
        return False
    norm = os.path.normcase(os.path.realpath(target_path)).replace("\\", "/")
    if norm.startswith("/tmp/") or norm.startswith("/var/tmp/") or norm in ("/tmp", "/var/tmp"):
        return True
    for env_key in ("TMPDIR", "TEMP", "TMP"):
        raw = os.environ.get(env_key)
        if raw:
            prefix = _norm_slash_lower(raw)
            if norm.startswith(prefix) or (norm + "/") == prefix:
                return True
    sys_tmp = _norm_slash_lower(tempfile.gettempdir())
    if norm.startswith(sys_tmp) or (norm + "/") == sys_tmp:
        return True
    low = norm.lower()
    return "/appdata/local/temp/" in low or "/windows/temp/" in low


def is_bare_temp_root(root_path):
    if not isinstance(root_path, str) or not root_path.strip():
        return False
    norm = os.path.normcase(os.path.realpath(root_path)).replace("\\", "/").rstrip("/")
    bare = {"/tmp", "/var/tmp", _norm_slash_lower(tempfile.gettempdir()).rstrip("/")}
    for env_key in ("TMPDIR", "TEMP", "TMP"):
        raw = os.environ.get(env_key)
        if raw:
            bare.add(_norm_slash_lower(raw).rstrip("/"))
    return norm in bare


def find_workspace_relpath(target_path, roots):
    if not isinstance(target_path, str) or not target_path.strip() or not roots:
        return None, None
    real_target = os.path.normcase(os.path.realpath(target_path))
    candidates = []
    for root in roots:
        if not isinstance(root, str) or not root.strip():
            continue
        real_root = os.path.normcase(os.path.realpath(root))
        try:
            common = os.path.commonpath([real_root, real_target])
        except ValueError:
            continue
        if common == real_root:
            rel = os.path.relpath(real_target, real_root).replace("\\", "/")
            candidates.append((len(real_root), root, rel))
    if not candidates:
        return None, None
    candidates.sort(key=lambda item: item[0], reverse=True)
    _, best_root, rel_posix = candidates[0]
    return best_root, rel_posix
