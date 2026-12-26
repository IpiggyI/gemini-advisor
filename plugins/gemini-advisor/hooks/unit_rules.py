"""Shared hook input, workspace, transcript and reminder rules."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile


def read_input():
    try:
        data = json.loads(sys.stdin.buffer.read().decode('utf-8'))
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def emit(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + '\n')


def as_dict(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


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


def is_coordination_relpath(path):
    norm = path.replace('\\', '/').lower()
    while norm.startswith('./'):
        norm = norm[2:]
    return norm in ('context.md', 'agents.md', 'gemini.md') or norm.startswith((
        '.scratch/', '.memory/', '.gemini-advisor/', '.trellis/', '.agent-discuss/',
        'docs/adr/', 'docs/agents/',
    ))


def is_external_running_marker(path):
    return bool(re.fullmatch(r'\.[a-z0-9-]+-advisor/running/[0-9a-f]{64}\.json', path))


def write_target(data, args, skip_temp=True):
    path = args.get('Path') or args.get('path') or args.get('TargetFile')
    if not isinstance(path, str) or not path.strip():
        return None
    target = os.path.join(resolve_cwd(data), path)
    root, rel = find_workspace_relpath(target, collect_workspace_roots(data))
    if not root or is_coordination_relpath(rel) or is_external_running_marker(rel):
        return None
    if skip_temp and (is_bare_temp_root(root) or (is_temp_path(target) and not is_temp_path(root))):
        return None
    return rel


def load_transcript_rows(transcript_path):
    path = Path(transcript_path)
    full = path.with_name('transcript_full.jsonl')
    with (full if full.is_file() else path).open(encoding='utf-8') as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError('Expected transcript objects')
    return rows


_ROLES = {
    alias: role for role, aliases in {
        'self': ('主会话', '主控', '本会话', 'self'),
        'worker': ('可写子代理', '子代理', 'worker'),
        'swarm': ('蜂群', 'swarm'),
        'research': ('调研', '研究', 'research'),
        'codex': ('codex',),
        'work': ('codex 执行', 'codex/work', 'codex work', 'work'),
        'review': ('交叉审查', 'codex 审查', 'gemini 审查', '审查', 'codex/review', 'review'),
        'plan': ('codex 规划', '规划', 'plan'),
    }.items() for alias in aliases
}


def _normalize_role_cell(cell):
    text = cell.strip()
    match = re.fullmatch(r'(`+)([^`]+)\1', text)
    if match:
        text = match[2].strip()
    text = re.sub(r'(?:\s*(?:\([^()]*\)|（[^（）]*）))+$', '', text).strip()
    match = re.fullmatch(r'(`+)([^`]+)\1', text)
    if match:
        text = match[2].strip()
    return text.lower()


def _judgments(text):
    fence = None
    width = 0
    for raw in text.splitlines():
        line = raw.strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = None
            continue
        line = re.sub(r'^(?:[-*+]|\d+[.)])\s+', '', line)
        opening = re.match(r'(`{3,}|~{3,})', line)
        if opening:
            fence = opening[1]
            width = 0
            continue
        if line.startswith('>'):
            width = 0
            continue
        raw_cells = [cell.strip() for cell in line.strip('|').split('|')]
        cells = [cell.strip('`').lower() for cell in raw_cells]
        if cells[:3] in (['单元', '执行方', '依据'], ['unit', 'who', 'basis']):
            width = len(cells) if cells[3:] in ([], ['范围'], ['files']) else 0
        elif cells[:4] in (['单元', '执行方', '评审方', '依据'], ['unit', 'who', 'reviewer', 'basis']):
            width = len(cells) if cells[4:] in ([], ['范围'], ['files']) else 0
        elif len(cells) == width:
            role = _normalize_role_cell(raw_cells[1])
            if cells[0] and role in _ROLES:
                yield _ROLES[role], raw
        else:
            width = 0
            match = re.match(r'Unit:.*?\swho=(.+?)(?=\s+\w+=|$)', line.strip('`'), re.I)
            if match and match[1].strip().lower() in _ROLES:
                yield _ROLES[match[1].strip().lower()], raw


def extract_latest_judgment(rows):
    latest = None
    for index, row in enumerate(rows):
        if row.get('type') == 'PLANNER_RESPONSE':
            for who, raw in _judgments(row.get('content') or ''):
                latest = who, row.get('step_index', index), raw
    return latest


def claim_reminder_marker(session_id, kind, subject):
    if not isinstance(session_id, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+', session_id):
        return False
    digest = hashlib.sha256(json.dumps(subject, sort_keys=True).encode()).hexdigest()
    try:
        directory = Path.home() / '.gemini-advisor' / 'reminded'
        directory.mkdir(parents=True, exist_ok=True)
        try:
            with (directory / f'{session_id}-{kind}-{digest}').open('x'):
                return True
        except FileExistsError:
            return False
    except (OSError, RuntimeError) as error:
        print(f'Cannot create reminder marker: {error}', file=sys.stderr)
        return False
