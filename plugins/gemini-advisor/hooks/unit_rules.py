"""Shared hook input, workspace, transcript and reminder rules."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys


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


def load_transcript_rows(transcript_path):
    path = Path(transcript_path)
    full = path.with_name('transcript_full.jsonl')
    with (full if full.is_file() else path).open(encoding='utf-8') as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError('Expected transcript objects')
    return rows


def load_delegation_card():
    try:
        plugin_root = Path(os.environ.get("PLUGIN_ROOT") or Path(__file__).resolve().parents[1]).resolve()
        card_path = plugin_root / "skills" / "orchestration" / "delegation-card.md"
        card_template = card_path.read_text(encoding="utf-8")
    except (OSError, RuntimeError, ValueError):
        return None
    if not card_template.strip():
        return None
    return card_template.replace("{plugin_root}", str(plugin_root))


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
