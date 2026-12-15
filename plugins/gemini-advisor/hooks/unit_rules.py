"""Shared Unit-line parsing, subagent detection, and workspace path rules."""
import os
import re
import tempfile

UNIT_LINE_PREFIX_RE = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(`*)Unit:(.*)$")
UNIT_FIELD_RE = re.compile(r"(?<!\S)(who|scene|basis)=")
UNIT_WHO_VALUES = ("self", "research", "swarm", "codex")
UNIT_SCENE_VALUES = ("plan", "check", "work", "review")
READONLY_BASIS_RE = re.compile(
    r"(?:只读|不改动|排查|诊断|澄清|探查|\breadonly\b|\bread-only\b|\binvestigate\b|\bdiagnose\b)",
    re.IGNORECASE,
)

EXEMPT_DIR_PREFIXES = (
    ".scratch/",
    ".memory/",
    ".gemini-advisor/",
    ".trellis/",
    "docs/adr/",
    "docs/agents/",
)
EXEMPT_ROOT_FILES = ("context.md", "agents.md", "gemini.md")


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


def _split_unit_fields(rest):
    """Split the text after `Unit:` into its name and the first occurrence of each field."""
    starts = {}
    for match in UNIT_FIELD_RE.finditer(rest):
        starts.setdefault(match.group(1), match)
    if not starts:
        return "", {}
    ordered = list(starts.values())
    fields = {}
    for idx, match in enumerate(ordered):
        end = ordered[idx + 1].start() if idx + 1 < len(ordered) else len(rest)
        fields[match.group(1)] = rest[match.end():end].strip()
    return rest[:ordered[0].start()].strip(), fields


def _first_token(value):
    parts = value.split(maxsplit=1) if value else []
    return parts[0] if parts else ""


def parse_unit_lines(text):
    valid = []
    invalid = []
    if not isinstance(text, str) or not text:
        return {"valid": valid, "invalid": invalid}

    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    in_fence = False
    for raw_line in normalized.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        prefix_match = UNIT_LINE_PREFIX_RE.match(raw_line)
        if not prefix_match:
            continue

        ticks, rest = prefix_match.groups()
        rest = rest.strip()
        if ticks and rest.endswith(ticks):
            rest = rest[: -len(ticks)].rstrip()
        name, fields = _split_unit_fields(rest)
        who = _first_token(fields.get("who"))
        scene = _first_token(fields["scene"]) if "scene" in fields else None
        basis = fields.get("basis", "")
        if (
            not name
            or who not in UNIT_WHO_VALUES
            or (scene is not None and scene not in UNIT_SCENE_VALUES)
            or not basis
        ):
            invalid.append({"line": raw_line.strip(), "reason": "malformed Unit line"})
            continue

        if who == "codex" and scene is None:
            invalid.append({
                "line": raw_line.strip(),
                "reason": "who=codex requires scene=plan|check|work|review",
            })
            continue
        if who != "codex" and scene is not None:
            invalid.append({
                "line": raw_line.strip(),
                "reason": "scene= is only valid with who=codex",
            })
            continue

        valid.append({
            "name": name.strip(),
            "who": who,
            "scene": scene,
            "basis": basis.strip(),
            "readonly": bool(READONLY_BASIS_RE.search(basis)),
        })
    return {"valid": valid, "invalid": invalid}


def is_coordination_relpath(rel_posix):
    norm = rel_posix.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    norm = norm.lower()
    if norm in EXEMPT_ROOT_FILES:
        return True
    return any(norm.startswith(prefix) for prefix in EXEMPT_DIR_PREFIXES)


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
