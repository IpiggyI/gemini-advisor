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


def _small_edit_unit(text):
    if not isinstance(text, str) or not text.strip():
        return None
    visible = list(gate_core._visible_lines(text))
    if gate_core.parse_plans(text):
        return None
    if gate_core._COMPLEX.search('\n'.join(line for _, line in visible)):
        return None
    matches = []
    for _, line in visible:
        if '|' in line:
            header = [c.strip().lower() for c in line.strip('|').split('|')]
            if header[:3] in (['单元', '执行方', '依据'], ['unit', 'who', 'basis']):
                return None
        match = gate_core.UNIT_LINE_PREFIX_RE.match(line)
        if match:
            matches.append(match)
    if len(matches) != 1:
        return None
    keys = [m.group(1) for m in gate_core.UNIT_FIELD_RE.finditer(matches[0][2])]
    if len(keys) != len(set(keys)):
        return None
    parsed = gate_core.parse_unit_lines(text)
    if parsed['invalid'] or len(parsed['valid']) != 1:
        return None
    unit = parsed['valid'][0]
    if not gate_core._self(unit) or unit['scene'] is not None:
        return None
    return unit


def _note_small_edit_unit(state, unit):
    if unit is None:
        return
    if state['declared_unit'] is None:
        state['declared_unit'] = unit
    elif (unit['name'], tuple(unit['files'])) != (
        state['declared_unit']['name'], tuple(state['declared_unit']['files'])
    ):
        state['multiple_units'] = True
        state['confirmed_unit'] = None


def _parse_char_class(body):
    neg = body.startswith('!')
    if neg:
        body = body[1:]
    ranges = []
    i, n = 0, len(body)
    while i < n:
        if i + 2 < n and body[i + 1] == '-':
            lo, hi = ord(body[i]), ord(body[i + 2])
            if lo <= hi:
                ranges.append((lo, hi))
            i += 3
        else:
            code = ord(body[i])
            ranges.append((code, code))
            i += 1
    return neg, ranges


def _in_ranges(code, ranges):
    return any(lo <= code <= hi for lo, hi in ranges)


def _classes_intersect(left, right):
    neg_a, ranges_a = left
    neg_b, ranges_b = right
    if neg_a and neg_b:
        return True
    if not neg_a and not neg_b:
        return any(lo_a <= hi_b and lo_b <= hi_a for lo_a, hi_a in ranges_a for lo_b, hi_b in ranges_b)
    pos, exc = (ranges_a, ranges_b) if not neg_a else (ranges_b, ranges_a)
    merged = []
    for lo, hi in sorted(exc):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    for lo, hi in pos:
        cur = lo
        for e_lo, e_hi in merged:
            if e_hi < cur:
                continue
            if e_lo > cur:
                return True
            cur = e_hi + 1
            if cur > hi:
                break
        if cur <= hi:
            return True
    return False


def _glob_tokens(pattern):
    is_glob = '*' in pattern or '?' in pattern
    if not is_glob:
        tokens = [('lit', ch) for ch in pattern]
        if pattern.endswith('/'):
            tokens.append(('*', None))
        return tokens
    tokens, i, n = [], 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if ch in ('*', '?'):
            tokens.append((ch, None))
            i += 1
        elif ch == '[':
            j = i + 1
            if j < n and pattern[j] == '!':
                j += 1
            if j < n and pattern[j] == ']':
                j += 1
            while j < n and pattern[j] != ']':
                j += 1
            if j >= n:
                tokens.append(('lit', '['))
                i += 1
            else:
                tokens.append(('class', _parse_char_class(pattern[i + 1:j])))
                i = j + 1
        else:
            tokens.append(('lit', ch))
            i += 1
    if pattern.endswith('/'):
        tokens.append(('*', None))
    return tokens


def _token_intersects(left, right):
    kind_a, val_a = left
    kind_b, val_b = right
    if kind_a == '?':
        return kind_b != 'class' or _classes_intersect((True, []), val_b)
    if kind_b == '?':
        return kind_a != 'class' or _classes_intersect((True, []), val_a)
    if kind_a == 'lit' and kind_b == 'lit':
        return val_a == val_b
    if kind_a == 'lit' and kind_b == 'class':
        return _in_ranges(ord(val_a), val_b[1]) != val_b[0]
    if kind_a == 'class' and kind_b == 'lit':
        return _in_ranges(ord(val_b), val_a[1]) != val_a[0]
    return _classes_intersect(val_a, val_b)


def _glob_intersects(first, second):
    left, right = _glob_tokens(first), _glob_tokens(second)
    n, m = len(left), len(right)
    if n * m > 100000:
        return True
    dp = [[False] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = True
    for i in range(n + 1):
        for j in range(m + 1):
            if not dp[i][j]:
                continue
            if i < n and left[i][0] == '*':
                dp[i + 1][j] = True
                if j < m and (right[j][0] == '*' or _token_intersects(('?', None), right[j])):
                    dp[i][j + 1] = True
            if j < m and right[j][0] == '*':
                dp[i][j + 1] = True
                if i < n and (left[i][0] == '*' or _token_intersects(('?', None), left[i])):
                    dp[i + 1][j] = True
            if i < n and j < m and left[i][0] != '*' and right[j][0] != '*' and _token_intersects(left[i], right[j]):
                dp[i + 1][j + 1] = True
    return dp[n][m]


def _paths_overlap(first, second):
    if gate_core._matches(first, [second]) or gate_core._matches(second, [first]):
        return True
    if not any(ch in first + second for ch in '*?'):
        return False
    return _glob_intersects(first, second)


def _has_multiple_unit_lines(text):
    if not isinstance(text, str) or not text.strip():
        return False
    return sum(1 for _, line in gate_core._visible_lines(text) if gate_core.UNIT_LINE_PREFIX_RE.match(line)) > 1


def _observe_small_edit_turn(state, row, events, step_index, created_at=None):
    user_events = [event for event in events if event['kind'] == 'user']
    if user_events:
        state['has_plan_table'] = False
        state['confirmed_unit'] = None
        state['declared_unit'] = None
        state['multiple_units'] = False
        state['pending_tools'].clear()
        state['last_user_step'] = step_index
        state['last_user_at'] = created_at
        commands = [cmd for event in user_events for cmd in gate_core.parse_commands(event['text'])]
        state['revoked_in_turn'] = any(verb == '撤销' for verb, _ in commands)
        state['waived_in_turn'] = any(verb == '豁免验收' for verb, _ in commands)
        return
    row_type = row.get('type')
    if row_type == 'PLANNER_RESPONSE':
        content = row.get('content') or ''
        if gate_core.parse_plans(content):
            state['has_plan_table'] = True
        content_unit = None
        if content:
            if _has_multiple_unit_lines(content):
                state['multiple_units'] = True
                state['confirmed_unit'] = None
            content_unit = _small_edit_unit(content)
            _note_small_edit_unit(state, content_unit)
        calls = row.get('tool_calls') or []
        exit_calls = [c for c in calls if isinstance(c, dict) and c.get('name') == 'exit_plan_mode']
        if exit_calls:
            state['pending_tools'].clear()
            for call in calls:
                if isinstance(call, dict) and call.get('name') == 'exit_plan_mode':
                    plan_text = as_dict(call.get('args')).get('plan')
                    if _has_multiple_unit_lines(plan_text):
                        state['multiple_units'] = True
                        state['confirmed_unit'] = None
                    candidate = _small_edit_unit(plan_text)
                    _note_small_edit_unit(state, candidate)
                    state['pending_tools'].append(('exit', candidate))
                else:
                    state['pending_tools'].append(('other', None))
        else:
            state['pending_tools'].clear()
            if content_unit is not None and not state['multiple_units']:
                state['confirmed_unit'] = content_unit
    elif state['pending_tools'] and row_type == 'GENERIC':
        kind, candidate = state['pending_tools'].popleft()
        if kind == 'exit':
            content = str(row.get('content') or row.get('output') or row.get('response') or '')
            succeeded = (
                row.get('status') != 'ERROR'
                and not row.get('error')
                and 'Plan mode is off.' in content
                and 'Encountered error' not in content
            )
            state['confirmed_unit'] = (
                candidate if (succeeded and candidate is not None and not state['multiple_units']) else None
            )


def _timeline(data, logs, small_edit=None):
    if not data.get('transcriptPath'):
        return []
    path = _full(Path(data['transcriptPath']))
    waiting, timeline = deque(), []
    for index, row in enumerate(_rows(path)):
        step_index = int(row.get('step_index', index))
        stamp = datetime.fromisoformat(row['created_at'].replace('Z', '+00:00'))
        created_at = stamp.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
        row_events = list(_events(row, data, waiting, logs))
        if small_edit is not None:
            _observe_small_edit_turn(small_edit, row, row_events, step_index, created_at)
        for event in row_events:
            event.update(step_index=step_index, created_at=created_at)
            timeline.append(event)
    if small_edit is not None:
        small_edit['transcript_ok'] = True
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


def _record_finish_time(store, agent_id, raw_stamp):
    if store is None or not agent_id or not isinstance(raw_stamp, str) or not raw_stamp.strip():
        return
    try:
        stamp = datetime.fromisoformat(raw_stamp.replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        normalized = stamp.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
        prev = store.get(agent_id)
        if prev is None or gate_core._time(normalized) > gate_core._time(prev):
            store[agent_id] = normalized
    except ValueError:
        return


def _read_review(review, uri, finished, finished_times=None):
    recent = time.time() - datetime.fromisoformat(review['created_at'].replace('Z', '+00:00')).timestamp() < FRESH_SECONDS
    last, last_stamp, error = None, None, None
    try:
        path = _log_path(uri)
        recent = recent or time.time() - path.stat().st_mtime < FRESH_SECONDS
        for row in _rows(path):
            for call in row.get('tool_calls') or []:
                if call.get('name') == 'send_message':
                    last = as_dict(call.get('args'))
                    last_stamp = row.get('created_at')
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        error = str(exc)
    if not error and last is not None and last_stamp:
        _record_finish_time(finished_times, review.get('subagent_id'), last_stamp)
    finished = finished or last is not None
    review.update(finished=finished, active=not finished and recent)
    if finished and not error and last is not None:
        _verdict(review, last.get('Message'))
    elif not review['active']:
        review['parse_error'] = error or 'Missing send_message'


def _subreviews(session, logs, root, finished_times=None):
    finished = set()
    for e in session['timeline']:
        if e['kind'] == 'subagent_finished':
            finished.add(e['subagent_id'])
            _record_finish_time(finished_times, e['subagent_id'], e.get('created_at'))
    for event in session['timeline']:
        if event['kind'] != 'subagent_created':
            continue
        review = _prompt(event, session['cwd'], root)
        if review:
            agent = review['subagent_id']
            _read_review(review, logs[agent], agent in finished, finished_times=finished_times)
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


def load_session(data, *, small_edit=None):
    """Collect transcript and runner evidence before hashing candidate review files."""
    if small_edit is not None:
        small_edit.clear()
        small_edit.update(transcript_ok=False, revoked_in_turn=False, waived_in_turn=False,
                          last_user_step=None, last_user_at=None, has_plan_table=False, confirmed_unit=None,
                          declared_unit=None, multiple_units=False,
                          pending_tools=deque(), work_locks=[], pending_error=False,
                          subagent_finished_at={})
    logs = {}
    session = dict(cwd=resolve_cwd(data), timeline=[], receipts=[], pending=[], subreviews=[],
                   in_flight=[], scope_versions={}, evidence_errors=[])
    try:
        session['timeline'] = _timeline(data, logs, small_edit=small_edit)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        if small_edit is not None:
            small_edit['transcript_ok'] = False
        session['evidence_errors'].append(f'Cannot read transcript: {error}')
        print(session['evidence_errors'][-1], file=sys.stderr)
    root = workspace_root(data)
    _subreviews(session, logs, root,
                finished_times=small_edit['subagent_finished_at'] if small_edit is not None else None)
    roots = collect_workspace_roots(data) or [session['cwd']]
    roots.extend(e['cwd'] for e in session['timeline'] if e['kind'] == 'dispatch')
    _runner_evidence(session, roots, root)
    if small_edit is not None:
        small_edit['pending_error'] = any(
            '/pending/' in err or '\\pending\\' in err for err in session['evidence_errors']
        )
        jobs = [r for r in session['in_flight'] if r.get('scene') == 'work']
        jobs.extend(p for p in session['pending'] if p.get('scene') == 'work'
                    and p.get('in_flight') and not p.get('stale_or_orphaned'))
        small_edit['work_locks'] = sorted(gate_core._paths(jobs, 'spec_files'))
    return session


def evaluate_session(data, *, small_edit=None):
    """Hash only the current evidence requested by the gate core."""
    session = load_session(data, small_edit=small_edit)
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
    context = gate_core.evaluate(session)
    if small_edit is not None:
        small_edit['work_locks'] = sorted(set(small_edit['work_locks']) | set(context.get('active_locks', [])))
    return context


def small_edit_allowed(context, small_edit, *, target=None, plan_text=None):
    if (not small_edit or not small_edit.get('transcript_ok') or small_edit.get('pending_error')
            or small_edit.get('revoked_in_turn') or small_edit.get('waived_in_turn')
            or small_edit.get('has_plan_table') or small_edit.get('multiple_units')):
        return False
    closed = (context.get('plan') or {}).get('closed_approval')
    if closed:
        if small_edit.get('last_user_step') is None or small_edit['last_user_step'] <= closed['step_index']:
            return False
        closed_plan_id = (context.get('plan') or {}).get('id')
        approved_at = gate_core._time(closed['created_at'])
        accept_times = [
            gate_core._time(r['finished_at'])
            for r in context.get('receipts', [])
            if r.get('scene') == 'review' and r.get('error_class') == 'complete'
            and r.get('verdict') == 'ACCEPT' and r.get('blocking_count') == 0
            and r.get('plan_id') in (None, closed_plan_id) and r.get('finished_at')
            and gate_core._time(r['finished_at']) > approved_at
        ]
        sub_finished = small_edit.get('subagent_finished_at') or {}
        for s in context.get('subreviews', []):
            if (s.get('finished') and s.get('verdict') == 'ACCEPT' and s.get('blocking_count') == 0
                    and s.get('plan_id') == closed_plan_id):
                candidates = [
                    s.get('created_at'),
                    s.get('finished_at'),
                    sub_finished.get(s.get('subagent_id')),
                ]
                times = [gate_core._time(ts) for ts in candidates if ts]
                if times and max(times) > approved_at:
                    accept_times.append(max(times))
        if accept_times and (
            not small_edit.get('last_user_at')
            or gate_core._time(small_edit['last_user_at']) <= max(accept_times)
        ):
            return False
    if any(err.startswith('Cannot read transcript:') for err in context.get('evidence_errors', [])):
        return False
    fold = gate_core._fold if context.get('windows') else (lambda p: p)
    locks = [fold(p) for p in small_edit.get('work_locks', [])]
    if plan_text is not None:
        unit = _small_edit_unit(plan_text)
        if unit is None:
            return False
        prev = small_edit.get('declared_unit')
        if prev is not None and (unit['name'], tuple(fold(p) for p in unit['files'])) != (
            prev['name'], tuple(fold(p) for p in prev['files'])
        ):
            return False
        if unit['files']:
            for path in unit['files']:
                norm = fold(path)
                if any(_paths_overlap(norm, lock) for lock in locks):
                    return False
        return True
    unit = small_edit.get('confirmed_unit')
    if unit is None or not target:
        return False
    norm_target = fold(target)
    if locks and gate_core._matches(norm_target, locks):
        return False
    if unit['files']:
        return gate_core._matches(norm_target, [fold(p) for p in unit['files']])
    return True
