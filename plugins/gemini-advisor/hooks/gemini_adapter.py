"""Translate AGY transcripts and runner evidence into gate_core sessions."""
from collections import deque
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlparse

import gate_core
from unit_rules import (collect_workspace_roots, find_workspace_relpath, is_bare_temp_root,
                        is_coordination_relpath, is_external_running_marker, is_subagent,
                        is_temp_path, resolve_cwd)

FRESH_SECONDS = 180


def read_input():
    raw = sys.stdin.buffer.read()
    try:
        # findstr drops a one-byte final line without a newline on piped input.
        try:
            data = json.loads(raw.decode('utf-8'))
        except json.JSONDecodeError:
            if os.environ.get('GEMINI_ADVISOR_BUFFERED') != '1' or not raw.endswith(b'\n'):
                return None
            data = json.loads(raw + b'}')
    except ValueError:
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


def workspace_root(data):
    return Path((collect_workspace_roots(data) or [resolve_cwd(data)])[0]).resolve()


def _relative(path, cwd, root):
    path = path.replace('\\', '/')
    absolute = os.path.normcase(os.path.abspath(os.path.join(cwd, path)))
    try:
        result = os.path.relpath(absolute, os.path.normcase(root))
    except ValueError:  # Separate Windows drives.
        result = absolute
    return result.replace('\\', '/') + ('/' if path.endswith('/') else '')


def write_target(data, args, *, skip_temp=False):
    path = args.get('Path') or args.get('path') or args.get('TargetFile')
    if not isinstance(path, str) or not path.strip():
        return None
    target = os.path.join(resolve_cwd(data), path)
    root, rel = find_workspace_relpath(target, collect_workspace_roots(data))
    if not root or is_coordination_relpath(rel) or is_external_running_marker(rel):
        return None
    if skip_temp and (is_bare_temp_root(root) or (is_temp_path(target) and not is_temp_path(root))):
        return None
    return _relative(os.path.realpath(target), root, workspace_root(data))


def _full(path):
    if path.name == 'transcript.jsonl':
        full = path.with_name('transcript_full.jsonl')
        if full.is_file():
            return full
    return path


def _rows(path):
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError('Expected a transcript object')
                yield row


def _cli_dispatch(command):
    match = re.search(r'''(?:^|[\s/\\"'])dispatch\.mjs["']?(?=\s|$)''', command)
    if not match:
        return None
    options = {'files': []}
    for key, value in re.findall(r'''--(cwd|scene|files|spec-hash)(?:=|\s+)("[^"]*"|'[^']*'|[^\s;&|]+)''',
                                 command[match.end():]):
        value = value.strip('"\'')
        if key == 'files':
            options[key].extend(p.strip() for p in value.split(',') if p.strip())
        else:
            options[key.replace('-', '_')] = value
    return options


def _dispatch(name, args, cwd):
    if name == 'call_mcp_tool' and args.get('ServerName') == 'gemini-advisor_codex':
        tool = args.get('ToolName')
        if tool not in ('advisor_dispatch', 'advisor_review'):
            return None
        options = as_dict(args.get('Arguments'))
        scene = 'review' if tool == 'advisor_review' else options.get('scene')
    elif name == 'run_command':
        options = _cli_dispatch(args.get('CommandLine') or '')
        if options is None:
            return None
        cwd = os.path.join(cwd, args.get('Cwd') or cwd)
        scene = options.get('scene')
    else:
        return None
    return dict(kind='dispatch', scene=scene, cwd=os.path.abspath(os.path.join(cwd, options.get('cwd') or '.')),
                spec_hash=options.get('spec_hash') or args.get('spec_hash'), files=options.get('files') or [])


def _field(content, key):
    value = as_dict(content).get(key)
    if isinstance(value, str):
        return value
    text = content if isinstance(content, str) else json.dumps(content)
    match = re.search(r'"' + key + r'"\s*:\s*("(?:[^"\\]|\\.)*")', text)
    return json.loads(match[1]) if match else None


def _response(row, content, waiting, logs):
    if row.get('type') in ('SYSTEM_MESSAGE', 'INCOMING_MESSAGE', 'MESSAGE') or row.get('sender'):
        sender = row.get('sender') or _field(content, 'sender')
        match = re.search(r'\bsender=([\w.-]+)', str(content))
        sender = sender or (match and match[1])
        if sender in logs:
            return dict(kind='subagent_finished', subagent_id=sender)
    elif waiting:
        agent = _field(content, 'conversationId')
        uri = _field(content, 'logAbsoluteUri')
        if agent and (uri or 'Created the following subagent:' in str(content)):
            args = waiting.popleft()
            logs[agent] = uri
            return dict(kind='subagent_created', subagent_id=agent, role=args.get('Role'),
                        prompt=args.get('Prompt') or '')
    return None


def _events(row, data, waiting, logs):
    kind = row.get('type')
    content = row.get('content') or row.get('output') or row.get('response') or ''
    if kind == 'USER_INPUT':
        if row.get('source') != 'USER_EXPLICIT' or content.lstrip().startswith('# Resuming from a compaction'):
            return
        match = re.search(r'<USER_REQUEST>(.*?)</USER_REQUEST>', content, re.S)
        text = match[1].strip() if match else content
        if not text.lstrip().startswith('# Resuming from a compaction'):
            yield dict(kind='user', text=text)
    elif kind == 'PLANNER_RESPONSE':
        if content:
            yield dict(kind='assistant', text=content)
        for call in row.get('tool_calls') or []:
            name, args = call.get('name'), as_dict(call.get('args'))
            if name in ('write_file', 'edit_file'):
                path = write_target(data, args, skip_temp=True)
                if path:
                    yield dict(kind='write', path=path)
            elif name == 'invoke_subagent':
                waiting.append(args)
            else:
                dispatch = _dispatch(name, args, resolve_cwd(data))
                if dispatch:
                    yield dispatch
    else:
        response = _response(row, content, waiting, logs)
        if response:
            yield response


def _timeline(data, logs):
    if not data.get('transcriptPath'):
        return []
    path = _full(Path(data['transcriptPath']))
    waiting, timeline = deque(), []
    for index, row in enumerate(_rows(path)):
        for event in _events(row, data, waiting, logs):
            stamp = datetime.fromisoformat(row['created_at'].replace('Z', '+00:00'))
            event.update(step_index=int(row.get('step_index', index)),
                         created_at=stamp.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z'))
            timeline.append(event)
    return timeline


def _log_path(uri):
    from urllib.request import url2pathname

    parsed = urlparse(uri or '')
    if parsed.scheme != 'file' or parsed.netloc not in ('', 'localhost'):
        raise ValueError('Expected a local file URI')
    return _full(Path(url2pathname(parsed.path)))


def _prompt(event, cwd=None, root=None):
    if not isinstance(event['prompt'], str):
        return None
    text = event['prompt'].strip()
    lines = text.splitlines()
    match = re.fullmatch(r'Review:\s*(P\d+)\s+unit=(.+)', lines[0].strip() if lines else '')
    if not match:
        return None
    names = [name.strip() for name in match[2].split(',')]
    instructions = '\n'.join(s for s in lines[1:] if not s.strip().startswith('Files:'))
    readonly = re.search(r'只读|\b(?:read-?only|do not modify|no edits?)\b', instructions, re.I)
    review = dict(subagent_id=event['subagent_id'], created_at=event['created_at'], plan_id=match[1],
                  unit_names=names, files=[], readonly_declared=bool(readonly), verdict=None,
                  blocking_count=None, parse_error=None)
    try:
        declaration = next((s.strip()[6:] for s in lines if s.strip().startswith('Files:')), None)
        if not declaration:
            raise ValueError('Missing Files declaration')
        files = json.loads(declaration)
        if not all(names) or not isinstance(files, list) or not all(isinstance(p, str) and p.strip() for p in files):
            raise ValueError('Invalid review units or Files')
        review['files'] = _paths(files, cwd or os.getcwd(), root or Path.cwd().resolve())
    except ValueError as error:
        review['parse_error'] = str(error)
    return review


def _verdict(review, message):
    lines = [line.strip() for line in message.splitlines() if line.strip()] if isinstance(message, str) else []
    verdict = re.fullmatch(r'Verdict:\s*([A-Z][A-Z_-]*)', lines[0]) if lines else None
    count = re.fullmatch(r'Blocking:\s*([0-9]+)', lines[1]) if len(lines) > 1 else None
    if not verdict or not count:
        review['parse_error'] = 'Expected Verdict and Blocking in the final send_message'
    else:
        try:
            review.update(verdict=verdict[1], blocking_count=int(count[1]))
        except ValueError as error:
            review['parse_error'] = str(error)


def _read_review(review, uri, finished):
    recent = time.time() - datetime.fromisoformat(review['created_at'].replace('Z', '+00:00')).timestamp() < FRESH_SECONDS
    last, error = None, None
    try:
        path = _log_path(uri)
        recent = recent or time.time() - path.stat().st_mtime < FRESH_SECONDS
        for row in _rows(path):
            for call in row.get('tool_calls') or []:
                if call.get('name') == 'send_message':
                    last = as_dict(call.get('args'))
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        error = str(exc)
    finished = finished or last is not None
    review.update(finished=finished, active=not finished and recent)
    if finished and not error and last is not None:
        _verdict(review, last.get('Message'))
    elif not review['active']:
        review['parse_error'] = error or 'Missing send_message'


def _subreviews(session, logs, root):
    finished = {e['subagent_id'] for e in session['timeline'] if e['kind'] == 'subagent_finished'}
    for event in session['timeline']:
        if event['kind'] != 'subagent_created':
            continue
        review = _prompt(event, session['cwd'], root)
        if review:
            agent = review['subagent_id']
            _read_review(review, logs[agent], agent in finished)
            session['subreviews'].append(review)
            if review['active']:
                session['in_flight'].append(dict(kind='subagent', id=agent, scene='review',
                                                 plan_id=review['plan_id'], spec_files=review['files']))
            elif review.get('parse_error'):
                session['evidence_errors'].append(f"subagent {agent}: {review['parse_error']}")


def _paths(files, cwd, root):
    if not isinstance(files, list) or any(not isinstance(p, str) or not p for p in files):
        raise ValueError('Invalid file list')
    return [_relative(p, cwd, root) for p in files]


def _validate_binding(record):
    names = record.get('unit_names') or []
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ValueError('Invalid unit names')
    if record.get('plan_id') is not None and not isinstance(record['plan_id'], str):
        raise ValueError('Invalid plan identifier')


def _receipt(path, root):
    receipt = json.loads(path.read_bytes())
    if not isinstance(receipt, dict) or not re.fullmatch('[0-9a-fA-F]{64}', receipt.get('spec_hash') or ''):
        raise ValueError('Invalid receipt digest')
    cwd = receipt.get('cwd') or str(path.parents[2])
    receipt.update(cwd=cwd, spec_hash=receipt['spec_hash'].lower())
    for key in ('spec_files', 'changed_files', 'review_files'):
        receipt[key] = _paths(receipt.get(key) or [], cwd, root)
    versions = receipt.get('review_sha256') or {}
    if not isinstance(versions, dict) or not all(isinstance(v, str) for v in versions.values()):
        raise ValueError('Invalid review digests')
    receipt['review_sha256'] = {_relative(p, cwd, root): v for p, v in versions.items()}
    for key in ('finished_at', 'review_frozen_at'):
        if receipt.get(key):
            stamp = datetime.fromisoformat(receipt[key].replace('Z', '+00:00'))
            receipt[key] = stamp.astimezone(timezone.utc).isoformat()
    if not receipt.get('scene'):
        raise ValueError('Missing receipt scene')
    _validate_binding(receipt)
    return receipt


def _pending(path, root, complete):
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest in complete:
        return None
    spec = json.loads(raw)
    _validate_binding(spec)
    marker = path.parents[1] / 'running' / (digest + '.json')
    live = marker.is_file() and time.time() - marker.stat().st_mtime < FRESH_SECONDS
    cwd = str(path.parents[2])
    return dict(spec_hash=digest, filename=path.name, cwd=cwd, scene=spec.get('scene'),
                spec_files=_paths(spec.get('files') or spec.get('spec_files') or [], cwd, root),
                plan_id=spec.get('plan_id'), unit_names=spec.get('unit_names') or [],
                in_flight=live, stale_or_orphaned=not live)


def _runner_evidence(session, roots, primary):
    receipts = {}
    directories = dict.fromkeys(Path(p).resolve() / '.gemini-advisor' for p in roots)
    for directory in directories:
        for path in sorted((directory / 'receipts').glob('*.json')):
            try:
                receipt = _receipt(path, primary)
                digest = receipt['spec_hash']
                if digest not in receipts or receipt.get('error_class') == 'complete':
                    receipts[digest] = receipt
            except (OSError, ValueError, TypeError, AttributeError) as error:
                session['evidence_errors'].append(f'{path}: {error}')
    session['receipts'] = list(receipts.values())
    complete = {k for k, r in receipts.items() if r.get('error_class') == 'complete'}
    for directory in directories:
        for path in sorted((directory / 'pending').glob('*.json')):
            try:
                pending = _pending(path, primary, complete)
            except (OSError, ValueError, TypeError, AttributeError) as error:
                session['evidence_errors'].append(f'{path}: {error}')
                continue
            if pending:
                session['pending'].append(pending)
                if pending['in_flight']:
                    session['in_flight'].append(dict(kind='codex', id=pending['spec_hash'], scene=pending['scene'],
                                                     plan_id=pending['plan_id'], spec_files=pending['spec_files']))


def load_session(data):
    """Collect transcript and runner evidence before hashing candidate review files."""
    logs = {}
    session = dict(cwd=resolve_cwd(data), timeline=[], receipts=[], pending=[], subreviews=[],
                   in_flight=[], scope_versions={}, evidence_errors=[])
    try:
        session['timeline'] = _timeline(data, logs)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        session['evidence_errors'].append(f'Cannot read transcript: {error}')
        print(session['evidence_errors'][-1], file=sys.stderr)
    root = workspace_root(data)
    _subreviews(session, logs, root)
    roots = collect_workspace_roots(data) or [session['cwd']]
    roots.extend(e['cwd'] for e in session['timeline'] if e['kind'] == 'dispatch')
    _runner_evidence(session, roots, root)
    return session


def evaluate_session(data):
    """Hash only the current evidence requested by the gate core."""
    session = load_session(data)
    root = workspace_root(data)
    prepared = gate_core.prepare(session)
    for rel in prepared['scope_files_to_hash']:
        try:
            path = (root / rel).resolve()
            path.relative_to(root)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except (FileNotFoundError, NotADirectoryError):
            digest = '<deleted>'
        except (OSError, RuntimeError, ValueError) as error:
            session['evidence_errors'].append(f'{rel}: {error}')
            continue
        session['scope_versions'][rel] = digest
    return gate_core.evaluate(session)
