"""Stop hook for pending specs without a complete receipt or active runner."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys
import time

from unit_rules import (as_dict, claim_reminder_marker, collect_workspace_roots, emit,
                        is_subagent, load_transcript_rows, read_input, resolve_cwd)

MARKER_STALE_SEC = 180
ALLOW = {'decision': 'allow'}


def dispatch_root(call, cwd):
    args = as_dict(call.get('args'))
    if call.get('name') == 'call_mcp_tool':
        if (args.get('ServerName') in ('gemini-advisor_codex', 'codex')
                and args.get('ToolName') in ('advisor_dispatch', 'advisor_review')):
            return os.path.join(cwd, as_dict(args.get('Arguments')).get('cwd') or '.')
    elif call.get('name') == 'run_command':
        command = args.get('CommandLine') or ''
        script = re.search(r'''(?:^|[\s/\\"'])(?:dispatch|run-codex)\.mjs["']?(?=\s|$)''', command)
        if script:
            base = os.path.join(cwd, args.get('Cwd') or '.')
            option = re.search(r'''\s--cwd(?:=|\s+)("[^"]*"|'[^']*'|[^\s;&|]+)''', command[script.end():])
            return os.path.join(base, option[1].strip('"\'')) if option else base
    return None


def roots(data):
    paths = collect_workspace_roots(data)
    if data.get('transcriptPath'):
        try:
            rows = load_transcript_rows(data['transcriptPath'])
            for row in rows:
                if row.get('type') == 'PLANNER_RESPONSE':
                    for call in row.get('tool_calls') or []:
                        root = dispatch_root(call, resolve_cwd(data))
                        if root:
                            paths.append(root)
        except (OSError, ValueError, TypeError, AttributeError) as error:
            print(f'Cannot read dispatch roots: {error}', file=sys.stderr)
    return dict.fromkeys(os.path.normcase(os.path.realpath(path)) for path in paths)


def pending_state(directory, digest):
    name = digest + '.json'
    try:
        if time.time() - (directory / 'running' / name).stat().st_mtime < MARKER_STALE_SEC:
            return None
    except FileNotFoundError:
        pass
    try:
        state = as_dict((directory / 'receipts' / name).read_text(encoding='utf-8')).get('error_class')
    except (OSError, UnicodeError):
        return 'no_receipt'
    if state == 'complete':
        return None
    return state if isinstance(state, str) and state else 'no_receipt'


def quoted(path):
    value = str(path)
    if os.name != 'nt' and any(char in value for char in '\\"$`'):
        return shlex.quote(value)
    return f'"{value}"'


def reminder(data):
    if (not data or is_subagent(data) or not data.get('conversationId')
            or data.get('continuationActive') is True
            or data.get('terminationReason') not in (None, '', 'NO_TOOL_CALL')):
        return ALLOW
    plugin = Path(os.environ.get('PLUGIN_ROOT') or Path(__file__).resolve().parents[1])
    runner = plugin / 'scripts' / 'run-codex.mjs'
    items = []
    retryable = False
    for root in roots(data):
        directory = Path(root) / '.gemini-advisor'
        for spec in sorted((directory / 'pending').glob('*.json')):
            try:
                digest = hashlib.sha256(spec.read_bytes()).hexdigest()
                state = pending_state(directory, digest)
            except OSError as error:
                print(f'Cannot check pending spec: {error}', file=sys.stderr)
                continue
            if state and claim_reminder_marker(data['conversationId'], 'receipt', (root, digest, state)):
                if state == 'model_unresolved':
                    receipt = directory / 'receipts' / (digest + '.json')
                    items.append(f'{spec.name} ({state}): Do not rerun this spec, it would fail again. '
                                 f'Follow next_action in {quoted(receipt)}')
                    continue
                retryable = True
                items.append(f'{spec.name} ({state}): node {quoted(runner)} --spec {quoted(spec)} --cwd {quoted(root)}')
    if not items:
        return ALLOW
    reason = ('gemini-advisor receipt reminder: Pending specs need attention. '
              'Do not delete or rerun specs queued by another session. '
              + ('For your own specs, retry below (use --force to override cooldown), '
                 'or delete the pending spec and tell the user if abandoning or re-routing it.\n' if retryable else
                 'For your own specs, delete the pending spec and tell the user if abandoning or re-routing it.\n'))
    return {'decision': 'continue', 'reason': reason + '\n'.join(items)}


if __name__ == '__main__':
    try:
        emit(reminder(read_input()))
    except Exception as error:
        print(f'Cannot check receipts: {error}', file=sys.stderr)
        emit(ALLOW)
