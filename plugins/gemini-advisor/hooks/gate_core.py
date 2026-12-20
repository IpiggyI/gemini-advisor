"""Pure assignment, approval and cross-vendor acceptance rules.

prepare lists the files whose byte digests the host must supply in scope_versions.
evaluate rebuilds approval cycles from the same timeline and normalized evidence.
"""
from datetime import datetime
from fnmatch import fnmatchcase
import posixpath
import re


UNIT_LINE_PREFIX_RE = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(`*)Unit:(.*)$")
UNIT_FIELD_RE = re.compile(r"(?<!\S)(who|scene|files|basis)=")
UNIT_WHO_VALUES = ("self", "research", "swarm", "codex")
UNIT_SCENE_VALUES = ("plan", "check", "work", "review")
READONLY_BASIS_RE = re.compile(
    r"(?:只读|仅提交|提交交接|不改动|\bcommit-only\b|\bno edits?\b|排查|诊断|澄清|探查|\breadonly\b|\bread-only\b|\binvestigate\b|\bdiagnose\b)",
    re.IGNORECASE,
)
EXEMPT_DIR_PREFIXES = (
    ".scratch/", ".memory/", ".gemini-advisor/", ".trellis/", "docs/adr/", "docs/agents/",
)
EXEMPT_ROOT_FILES = ("context.md", "agents.md", "gemini.md")
_SHORT_MSG = re.compile(
    r"^(?:[ \t]*\r?\n)*[ ]{0,3}(?:(豁免(?:验收)?)(?:[ \t,，;；、]+(批准)(?:[ \t]*([Pp][0-9]+))?)?"
    r"|(批准)(?:[ \t]*([Pp][0-9]+))?|(撤销)[ \t]*([Pp][0-9]+))[。！!.]?[ \t]*(?:\r?\n[ \t]*)*$"
)
_EXPLICIT_CMD = re.compile(r"(?:(批准|撤销)[ \t]*([Pp][0-9]+)|(豁免验收))")
_EXPLICIT_ATOM = r"(?:(?:批准|撤销)[ \t]*[Pp][0-9]+|豁免验收)"
_LINE_CMDS = re.compile(rf"^{_EXPLICIT_ATOM}(?:[ \t,，;；。！!、]+{_EXPLICIT_ATOM})*[。！!.]?$")
_LEADING_CMDS = re.compile(rf"^({_EXPLICIT_ATOM}(?:[ \t,，;；。！!、]+{_EXPLICIT_ATOM})*)[,，;；。！!、]")
_FENCE_LIST_PREFIX = re.compile(r"^(?:(?:[-*+]|\d+[.)]|#{1,6})\s+)+")
_FENCE_OPEN = re.compile(r"^(`{3,})[^`]*$|^(~{3,}).*$")
_QUOTED_SPAN = re.compile(
    r"(?<!`)(`+)(?!`)[\s\S]*?(?<!`)\1(?!`)|\"(?:\\.|[^\"\\])*\"|(?<!\w)'(?:\\.|[^'\\])*'(?!\w)"
)
_PAIR_QUOTES = {"「": "」", "『": "』", "“": "”", "‘": "’"}


def is_coordination_relpath(path):
    norm = path.replace("\\", "/").lower()
    while norm.startswith("./"):
        norm = norm[2:]
    return norm in EXEMPT_ROOT_FILES or norm.startswith(EXEMPT_DIR_PREFIXES)


def _visible_lines(text):
    fence = None
    for raw in text.splitlines() if isinstance(text, str) else ():
        line = raw.strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]).strip():
                fence = None
            continue
        line = re.sub(r"^(?:(?:[-*+]|\d+[.)]|#{1,6})\s+)+", "", line)
        marker = re.match(r"`{3,}|~{3,}", line)
        if marker:
            fence = marker.group()
            continue
        line = re.sub(r"(?<![/\w])\*\*([^|]+?)\*\*(?!/)", r"\1", line.replace("`", "")).strip()
        yield raw.strip(), re.sub(r"^__(Plan-ID:|Unit:)(.*?)__(?=\s|$)", r"\1\2", line)


def _split_unit_fields(rest):
    starts = {}
    for match in UNIT_FIELD_RE.finditer(rest):
        starts.setdefault(match.group(1), match)
    ordered = list(starts.values())
    fields = {}
    for idx, match in enumerate(ordered):
        end = ordered[idx + 1].start() if idx + 1 < len(ordered) else len(rest)
        fields[match.group(1)] = rest[match.end():end].strip()
    return rest[:ordered[0].start()].strip() if ordered else "", fields


def _files(value):
    if not value:
        return []
    paths = []
    for item in value.split(","):
        path = item.strip().replace("\\", "/")
        norm = posixpath.normpath(path)
        if norm in (".", "..") or norm.startswith(("/", "../")) or re.match(r"^[a-zA-Z]:", norm):
            raise ValueError("files= requires repository-relative paths")
        paths.append(norm + "/" if path.endswith("/") else norm)
    return paths


def _first_token(value):
    return value.split(maxsplit=1)[0] if value else value


def _unit(rest):
    name, fields = _split_unit_fields(rest)
    who = _first_token(fields.get("who"))
    scene = _first_token(fields.get("scene"))
    basis = fields.get("basis", "")
    if (not name or who not in UNIT_WHO_VALUES or not basis
            or (scene is not None and scene not in UNIT_SCENE_VALUES)):
        raise ValueError("malformed Unit line")
    if who == "codex" and scene is None:
        raise ValueError("who=codex requires scene=plan|check|work|review")
    if who != "codex" and scene is not None:
        raise ValueError("scene= is only valid with who=codex")
    if "files" in fields and not fields["files"]:
        raise ValueError("Empty files field")
    return {
        "name": name, "who": who, "scene": scene, "basis": basis,
        "readonly": bool(READONLY_BASIS_RE.search(basis)), "files": _files(fields.get("files")),
    }


def _delegated(unit):
    return unit["who"] == "swarm" or unit["scene"] == "work"


def _self(unit):
    return unit["who"] == "self" and not unit["readonly"]


EXTERNAL_RUNNING_MARKER_RE = re.compile(r"^\.[a-z0-9-]+-advisor/running/[0-9a-f]{64}\.json$")
_PLAN_ID = re.compile(r"^Plan-ID:\s*(P[0-9]+)\b")
_ROLES = {
    label: (who, scene)
    for who, scene, labels in (
        ("self", None, ("主会话", "主控", "self")),
        ("swarm", None, ("蜂群", "swarm")),
        ("research", None, ("调研", "研究", "research")),
        ("codex", "work", ("codex 执行", "codex/work", "codex work", "work")),
        ("codex", "review", ("交叉审查", "codex 审查", "gemini 审查", "审查", "codex/review", "review")),
        ("codex", "plan", ("codex 规划", "规划", "plan")),
        ("codex", "check", ("codex 核查", "核查", "check")),
    ) for label in labels
}


def is_external_running_marker(path):
    return bool(EXTERNAL_RUNNING_MARKER_RE.fullmatch(path))


def _deliverable(path):
    return path and not is_coordination_relpath(path) and not is_external_running_marker(path)


def _row(cells, width):
    if len(cells) != width or not all(cells[:3]) or cells[1].lower() not in _ROLES:
        raise ValueError("Invalid assignment row")
    who, scene = _ROLES[cells[1].lower()]
    return dict(name=cells[0], who=who, scene=scene, basis=cells[2],
                readonly=bool(READONLY_BASIS_RE.search(cells[2])),
                files=_files(cells[3] if width == 4 else None))


def _declarations(lines):
    width = 0
    separator = block = False
    for raw, line in lines:
        if line.startswith("Plan-ID:"):
            block = True
            if not _PLAN_ID.match(line):
                yield raw, None, "Invalid Plan-ID"
        cells = [c.strip() for c in line.strip('|').split('|')]
        header = [c.lower() for c in cells]
        if header[:3] in (["单元", "执行方", "依据"], ["unit", "who", "basis"]):
            if header[3:] not in ([], ["范围"], ["files"]):
                yield raw, None, "Invalid assignment columns"
                width, separator = 0, False
                continue
            width, separator = len(cells), True
        elif width and '|' in line:
            if separator:
                separator = False
                if len(cells) != width or not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    yield raw, None, "Invalid table separator"
            else:
                yield raw, (cells, width), None
        else:
            width = 0
            match = UNIT_LINE_PREFIX_RE.match(line)
            if match and (block or 'who=' in line):
                yield raw, match[2], None


def _parse(lines):
    valid, invalid, names = [], [], set()
    for raw, declaration, error in _declarations(lines):
        try:
            if error:
                raise ValueError(error)
            unit = _unit(declaration) if isinstance(declaration, str) else _row(*declaration)
            if unit['name'] in names:
                raise ValueError("Duplicate unit name")
            names.add(unit['name'])
            if unit['who'] == 'self' and unit['files'] and all(map(is_coordination_relpath, unit['files'])):
                unit['readonly'] = True
            valid.append(unit)
        except ValueError as exc:
            invalid.append({"line": raw, "reason": str(exc)})
    return {"valid": valid, "invalid": invalid}


def parse_unit_lines(text):
    return _parse(_visible_lines(text))


def parse_plans(text):
    tables = []
    for raw, line in _visible_lines(text):
        match = _PLAN_ID.match(line)
        if line.startswith("Plan-ID:"):
            tables.append((match[1] if match else None, []))
        if tables:
            tables[-1][1].append((raw, line))
    return [{"id": key, **_parse(lines)} for key, lines in tables]


def _strip_quote_prefix(raw, max_depth=None):
    rest, depth = raw, 0
    while max_depth is None or depth < max_depth:
        m = re.match(r"^[ \t]*>[ \t]?", rest)
        if not m:
            break
        rest = rest[m.end():]
        depth += 1
    return depth, rest


def _mask_fences(text):
    out, fence, quote_depth, max_indent = [], None, 0, 3
    for raw in text.splitlines():
        if fence:
            depth, rest = _strip_quote_prefix(raw, quote_depth)
            indent = len(rest) - len(rest.lstrip(" "))
            close = rest[indent:].rstrip(" \t")
            if (depth == quote_depth and indent <= max_indent and not rest.startswith("\t")
                    and close.startswith(fence) and not close.strip(fence[0])):
                fence = None
            out.append("\x00")
            continue
        depth, rest = _strip_quote_prefix(raw)
        opener = _FENCE_LIST_PREFIX.sub("", rest.lstrip(" \t"))
        marker = _FENCE_OPEN.match(opener)
        if marker:
            fence, quote_depth = marker[1] or marker[2], depth
            max_indent = (len(rest) - len(opener)) + 3 if rest.lstrip(" \t") != opener else 3
            out.append("\x00")
        else:
            out.append(raw)
    return "\n".join(out)


def _mask_quotes(text):
    masked = _QUOTED_SPAN.sub(lambda m: "\n".join("\x00" for _ in m[0].split("\n")), text)
    out, stack = [], []
    for ch in masked:
        if ch in _PAIR_QUOTES:
            stack.append(_PAIR_QUOTES[ch])
            out.append("\x00")
        elif stack and ch == stack[-1]:
            stack.pop()
            out.append("\x00")
        elif stack:
            out.append("\n" if ch == "\n" else "\x00")
        else:
            out.append(ch)
    return "".join(out)


def _extract_explicit(segment):
    return [(m[1] or m[3], m[2].upper() if m[2] else None) for m in _EXPLICIT_CMD.finditer(segment)]


def parse_commands(text):
    if not isinstance(text, str):
        return []
    short = _SHORT_MSG.fullmatch(text)
    if short:
        commands = []
        if short[1]:
            commands.append(("豁免验收", None))
        if short[2]:
            commands.append(("批准", short[3].upper() if short[3] else None))
        elif short[4]:
            commands.append(("批准", short[5].upper() if short[5] else None))
        elif short[6]:
            commands.append(("撤销", short[7].upper()))
        return commands
    commands, seen_content = [], False
    for raw in _mask_quotes(_mask_fences(text)).splitlines():
        if not raw.strip():
            continue
        is_first = not seen_content
        seen_content = True
        if raw[0].isspace():
            continue
        line = raw.rstrip()
        if _LINE_CMDS.fullmatch(line):
            commands.extend(_extract_explicit(line))
        elif is_first:
            lead = _LEADING_CMDS.match(line)
            if lead:
                commands.extend(_extract_explicit(lead[1]))
    return commands


def _time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _order(event):
    return _time(event["created_at"]), event["step_index"]


def _identity(table):
    return [(u['name'], u['who'], u['scene'], _self(u), sorted(u['files'])) for u in table['valid']]


def _fold(path):
    return path.replace("\\", "/").lower()


def _windows_entry(entry):
    result = entry.copy()
    for field in ('files', 'spec_files', 'review_files'):
        if entry.get(field):
            result[field] = list(map(_fold, entry[field]))
    if entry.get('review_sha256'):
        result['review_sha256'] = {_fold(p): v for p, v in entry['review_sha256'].items()}
    return result


def _normalize(session):
    cwd = session.get('cwd') or ''
    if not (re.match(r'^[a-zA-Z]:/', cwd) or '\\' in cwd):
        return session, False
    normalized = session.copy()
    for field in ('receipts', 'subreviews', 'pending', 'in_flight'):
        normalized[field] = list(map(_windows_entry, session.get(field, [])))
    normalized['scope_versions'] = {_fold(p): v for p, v in session.get('scope_versions', {}).items()}
    normalized['timeline'] = [dict(e, path=_fold(e['path'])) if e['kind'] == 'write' else e
                              for e in session['timeline']]
    return normalized, True


def _history(timeline, windows=False):
    seen, conflicts, cycles = {}, set(), []
    current = waiver = None
    for event in timeline:
        if event['kind'] == 'assistant':
            for table in parse_plans(event['text']):
                if windows:
                    table['valid'] = list(map(_windows_entry, table['valid']))
                key, identity = table['id'], _identity(table)
                if seen.setdefault(key, identity) != identity:
                    conflicts.add(key)
                if current and current['id'] == key and key not in conflicts and not (
                        current['invalid'] or table['invalid']):
                    continue
                current = dict(table, duplicate=key in conflicts, shown=event, approval=None)
        if event['kind'] != 'user':
            continue
        for verb, key in parse_commands(event['text']):
            if verb == '豁免验收':
                waiver = event
            elif verb == '撤销':
                cycle = next((c for c in reversed(cycles) if c['id'] == key), None)
                if cycle and 'revoked_event' not in cycle and _order(event) > _order(cycle['approval']):
                    cycle['revoked_event'] = event
                    if current['id'] == key:
                        current['approval'] = None
            elif (verb == '批准' and current and (key is None or current['id'] == key)
                  and not current['duplicate'] and current['valid']
                  and not current['invalid'] and not current['approval'] and _order(event) > _order(current['shown'])):
                current['approval'] = event
                cycles.append(current.copy())
    return current, cycles, waiver


def current_plan(timeline):
    return _history(timeline)[0]


def _matches(path, patterns):
    return any(path == p or (p.endswith('/') and path.startswith(p)) or
               ('*' in p or '?' in p) and fnmatchcase(path, p) for p in patterns)


def _coding(plan):
    return [u for u in plan['valid'] if _self(u) or _delegated(u)]


def _paths(entries, field):
    return {p for entry in entries for p in entry.get(field) or [] if _deliverable(p)}


def _unique(entries, field):
    seen = set()
    for entry in entries:
        key = entry.get(field)
        if not key or key not in seen:
            yield entry
            seen.add(key)


def _belongs(entry, plan, end, field):
    stamp = entry.get(field)
    if not stamp or entry.get('plan_id') not in (None, plan['id']):
        return False
    when = _time(stamp)
    return when > _time(plan['approval']['created_at']) and (not end or when < end)


def _work_names(receipt, assignments):
    names = set(receipt.get('unit_names') or [])
    if names:
        return names if names <= assignments.keys() else set()
    if len(assignments) <= 1:
        return set(assignments)
    files = receipt.get('spec_files') or []
    matched = {name for name, paths in assignments.items()
               if any(_matches(p, [q]) or _matches(q, [p]) for p in files for q in paths)}
    return matched or {name for name, paths in assignments.items() if not paths} or set(assignments)


def _work_paths(assignments, work):
    repairs = set()
    for receipt in work:
        assigned = _work_names(receipt, assignments)
        for path in _paths([receipt], 'spec_files'):
            if any(not assignments[name] or _matches(path, assignments[name]) for name in assigned):
                repairs.add(path)
    return repairs


def _cycle_evidence(session, plan, end_event, next_same):
    cutoff = plan.get('revoked_event') or end_event
    if end_event and _order(end_event) < _order(cutoff):
        cutoff = end_event
    end = _time(end_event['created_at']) if end_event else None
    writes = [e for e in session['timeline'] if e['kind'] == 'write' and _deliverable(e['path'])
              and _order(e) > _order(plan['approval']) and (not cutoff or _order(e) < _order(cutoff))]
    receipts = [r for r in _unique(session.get('receipts', []), 'spec_hash')
                if _belongs(r, plan, next_same if r.get('plan_id') else end, 'finished_at')]
    work = [r for r in receipts if r['scene'] == 'work' and r.get('error_class') == 'complete']
    codex = [r for r in receipts if r['scene'] == 'review' and r.get('producer') == 'codex']
    subs = [s for s in _unique(session.get('subreviews', []), 'subagent_id') if s.get('finished')
            and s.get('plan_id') == plan['id'] and _belongs(s, plan, next_same, 'created_at')]
    return dict(plan=plan, end=end, writes=writes, work=work, codex_reviews=codex, subs=subs)


def _coding_cycles(session, cycles, waiver):
    # Walk backwards so a discarded approval never cuts off its predecessor.
    records, following = [], {}
    end_event = None
    for cycle in reversed(cycles):
        approval = cycle['approval']
        if not _coding(cycle) or (waiver and _order(waiver) > _order(approval)):
            continue
        later = following.get(cycle['id'])
        next_same = _time(later['plan']['approval']['created_at']) if later else None
        record = _cycle_evidence(session, cycle, end_event, next_same)
        if cycle.get('revoked_event'):
            if not record['writes'] and not record['work']:
                continue
            if later:
                later['writes'].extend(record['writes'])
                later['work'].extend(record['work'])
                end_event = approval
                continue
        records.append(record)
        following[cycle['id']] = record
        end_event = approval
    return records


def _cycle_scope(record):
    plan, writes, work = record['plan'], record['writes'], record['work']
    units = _coding(plan)
    approved = _time(plan['approval']['created_at'])
    main = [u for u in units if u['scene'] != 'work']
    codex_required = _paths(main, 'files') | {w['path'] for w in writes}
    assignments = {u['name']: u['files'] for u in units if u['scene'] == 'work'}
    gemini_by_unit = {name: set(filter(_deliverable, paths)) for name, paths in assignments.items()}
    needs_work = {name for name, paths in gemini_by_unit.items() if not paths}
    latest_gemini = dict.fromkeys(gemini_by_unit, approved)
    for receipt in work:
        for name in _work_names(receipt, assignments):
            gemini_by_unit[name].update(_paths([receipt], 'spec_files'))
            latest_gemini[name] = max(latest_gemini[name], _time(receipt['finished_at']))
            needs_work.discard(name)
    gemini_required = set().union(*gemini_by_unit.values())
    return dict(units=units, required=codex_required | gemini_required, r3=_work_paths(assignments, work),
                codex=bool(writes or main), codex_required=codex_required,
                latest_codex=max([approved] + [_time(w['created_at']) for w in writes]),
                gemini_by_unit=gemini_by_unit, latest_gemini=latest_gemini, needs_work=needs_work)


def _covers(files, required):
    return bool(files) and all(any(_matches(f, [p]) for f in files) for p in required)


def _accepted(review):
    return review.get('verdict') == 'ACCEPT' and review.get('blocking_count') == 0


def _failed(review):
    return bool(review.get('verdict') and review['verdict'] != 'ACCEPT')


def _candidate(receipt, scope):
    stamp = receipt.get('review_frozen_at')
    if not (scope['codex'] and receipt.get('error_class') == 'complete' and _accepted(receipt)
            and stamp and scope['latest_codex'] < _time(stamp) <= _time(receipt['finished_at'])):
        return False
    files = _paths([receipt], 'review_files')
    versions = receipt.get('review_sha256') or {}
    if receipt.get('no_diff') and '<deleted>' in versions.values():
        return False
    return _covers(files, scope['codex_required']) and all(
        re.fullmatch('[0-9a-fA-F]{64}|<deleted>', versions.get(p) or '') for p in files)


def _sub_acceptance(reviews, scope):
    covered = set()
    assignments = scope['gemini_by_unit']
    for review in sorted(reviews, key=lambda r: (_time(r['created_at']), _failed(r))):
        names = set(review.get('unit_names') or [])
        if names == {'all'}:
            names = set(assignments)
        if _failed(review):
            covered.difference_update(names)
            continue
        if not names or not names <= assignments.keys() or names & scope['needs_work']:
            continue
        required = set().union(*(assignments[name] for name in names))
        latest = max(scope['latest_gemini'][name] for name in names)
        if (_accepted(review) and not review.get('parse_error') and review.get('readonly_declared') is not False
                and _time(review['created_at']) > latest and _covers(_paths([review], 'files'), required)):
            covered.update(names)
    return covered


def _prior_coverage(session, record, scope):
    if not record['end'] or not scope['gemini_by_unit']:
        return bool(record['end'])
    finished = {e['subagent_id']: _time(e['created_at']) for e in session['timeline']
                if e['kind'] == 'subagent_finished'}
    prior = [s for s in record['subs'] if finished.get(s['subagent_id'], _time(s['created_at'])) < record['end']]
    return scope['gemini_by_unit'].keys() <= _sub_acceptance(prior, scope)


def _reviews(session, record):
    scope = _cycle_scope(record)
    codex, subs = record['codex_reviews'], record['subs']
    failed = max(sum(map(_failed, codex)), sum(map(_failed, subs)))
    last_failure = max((_time(r['finished_at']) for r in codex if _failed(r)), default=scope['latest_codex'])
    candidates = [r for r in codex if _candidate(r, scope) and _time(r['review_frozen_at']) > last_failure]
    if record['end'] and _prior_coverage(session, record, scope) and (
            not scope['codex'] or any(_time(r['finished_at']) < record['end'] for r in candidates)):
        return None
    versions = session.get('scope_versions', {})
    accepted = any(all(versions.get(p) == r['review_sha256'][p] for p in _paths([r], 'review_files'))
                   for r in candidates)
    missing = sorted(scope['gemini_by_unit'].keys() - _sub_acceptance(subs, scope))
    if scope['codex'] and not accepted:
        missing.append('advisor_review')
    return dict(scope, missing=missing, failed=failed, candidates=candidates)


def _cycles(session, windows):
    plan, cycles, waiver = _history(session['timeline'], windows)
    valid = [c for c in cycles if not _plan_error(c['shown']['text'], c, session.get('receipts', []))]
    if plan and plan['approval'] and (not valid or valid[-1]['approval'] != plan['approval']):
        plan['approval'] = None
    opened, candidates, required = {}, [], set()
    for record in _coding_cycles(session, valid, waiver):
        cycle = record['plan']
        result = _reviews(session, record)
        if result is None:
            continue
        candidates.extend(result['candidates'])
        pending = result['missing'] or result['failed'] >= 2
        if not record['end'] or pending:
            required.update(result['required'])
        if pending:
            opened[cycle['id'], cycle['approval']['step_index']] = result
    if plan and plan['approval'] and _coding(plan) and (plan['id'], plan['approval']['step_index']) not in opened:
        plan['closed_approval'] = plan['approval']
        plan['approval'] = None
    return plan, dict(reversed(opened.items())), candidates, sorted(required)


def prepare(session):
    session, windows = _normalize(session)
    plan, opened, candidates, required = _cycles(session, windows)
    return dict(plan=plan, approval=plan and plan['approval'], open_approvals=list(opened),
                required_paths=required, candidate_codex_reviews=candidates,
                scope_files_to_hash=sorted(_paths(candidates, 'review_files')))


def _running(session, plan, opened):
    ids = {key for key, _ in opened}
    if plan and plan['approval']:
        ids.add(plan['id'])
    jobs = [r for r in session.get('in_flight', []) if r.get('plan_id') in ids | {None}]
    jobs.extend(p for p in session.get('pending', []) if p.get('plan_id') in ids | {None}
                and p.get('in_flight') and not p.get('stale_or_orphaned'))
    active = any(r.get('active') and not r.get('finished') and r.get('plan_id') in ids
                 for r in session.get('subreviews', []))
    locks = _paths([r for r in jobs if r.get('scene') == 'work'], 'spec_files')
    return locks, 'subagent' if active else 'runner' if jobs else ''


def evaluate(session):
    session, windows = _normalize(session)
    plan, opened, _, required = _cycles(session, windows)
    approval = plan and plan['approval']
    current = opened.get((plan['id'], approval['step_index']), {}) if approval else {}
    units, repairs = current.get('units', []), current.get('r3', set())
    locks, reason = _running(session, plan, opened)
    delegated = {p for u in units if _delegated(u) for p in u['files'] if p not in repairs}
    context = {k: session.get(k, []) for k in ('receipts', 'pending', 'subreviews', 'evidence_errors')}
    failures = max((r['failed'] for r in opened.values()), default=0)
    context.update(plan=plan, approval=approval, open_approvals=list(opened), windows=windows,
                   status='open' if opened else 'closed' if plan and plan.get('closed_approval') else 'idle',
                   coding_units=units, delegated=sorted(delegated | locks), self_units=[u for u in units if _self(u)],
                   r3=sorted(repairs), required_paths=required,
                   missing_reviews=[m for r in opened.values() for m in r['missing']],
                   failed_reviews=current.get('failed', 0) if approval else failures,
                   review_in_flight=bool(reason), in_flight_reason=reason, active_locks=sorted(locks))
    return context


def _decision(decision='allow', code='allowed', reason=''):
    return {'decision': decision, 'reason_code': code, 'reason': reason}


def _limit(decision='deny'):
    return _decision(decision, 'review_limit', 'Stop patching. Ask the user to decide on rework or 豁免验收.')


def _unapproved(context):
    plan = context['plan']
    if plan and plan['duplicate']:
        return _decision('deny', 'duplicate_plan_id', 'Use a new Plan-ID for a different assignment table.')
    if plan and plan.get('closed_approval'):
        hint = '' if context['open_approvals'] else ' For a commit, run git commit directly.'
        return _decision('deny', 'no_approved_plan',
                         f"{plan['id']} closed.{hint} Obtain a new approval before edits.")
    return _decision('deny', 'no_approved_plan', 'Show the assignment table with Plan-ID: P<number>, '
                     'end the turn, and wait for the user to reply with 批准 <编号>.')


def edit_gate(context, path, *, subagent=False, temporary=False):
    if path and context.get('windows'):
        path = _fold(path)
    if subagent or temporary or not _deliverable(path):
        return _decision()
    if context['failed_reviews'] >= 2:
        return _limit()
    if not context['approval']:
        return _unapproved(context)
    if _matches(path, context['r3']) and not _matches(path, context['active_locks']):
        return _decision(code='returned_file')
    if _matches(path, context['delegated']):
        return _decision('deny', 'delegated_file', f'{path} belongs to a delegated unit.')
    if not context['self_units']:
        return _decision('deny', 'no_self_unit', 'The approved table has no main-session coding unit.')
    return _decision()


_COMPLEX = re.compile(
    r'^(?:Plan:[ \t]*complex\b|Plan-ID:[ \t]*P[0-9]+\b[ \t]*[（(][^()（）\n]*复杂方案[^()（）\n]*[）)]'
    r'|复杂方案[ \t]*[：:。.!！?？,，;；]?$)', re.IGNORECASE | re.MULTILINE,
)
_CODEX_HASH = re.compile(r'\bCodex:\s*([0-9a-fA-F]{12,64})\b')
_SECTIONS = (
    r"一致结论|agreed\s+conclusions", r"采纳增量|adopted\s+additions",
    r"代码核验排除项|excluded\s+after\s+code\s+check", r"待拍板分歧|open\s+disagreements",
)
_EXAMPLE = ('\nPlan-ID: P1\n| 单元 | 执行方 | 依据 |\n| --- | --- | --- |\n| fix | self | local edit |'
            '\nSee skills/orchestration/plan-gate.md.')


def _plan_error(text, parsed, receipts):
    visible = '\n'.join(line for _, line in _visible_lines(text))
    if parsed['invalid']:
        error = parsed['invalid'][0]['reason']
    elif not parsed['valid']:
        error = 'Declare at least one assignment.'
    elif not _COMPLEX.search(visible):
        return None
    elif any(not re.search(pattern, visible, re.IGNORECASE) for pattern in _SECTIONS):
        error = 'Include all four merge sections for Plan: complex.'
    else:
        match = _CODEX_HASH.search(visible)
        hashes = {r.get('spec_hash') for r in receipts if r.get('scene') == 'plan'
                  and r.get('error_class') == 'complete' and re.fullmatch('[a-fA-F0-9]{64}', r.get('spec_hash') or '')}
        if match and sum(h.lower().startswith(match[1].lower()) for h in hashes) == 1:
            return None
        error = 'Cite a unique Codex: <12-64 hex> from a complete scene=plan receipt.'
    if re.search(r'`{3,}|~{3,}', text or ''):
        error += ' Keep declarations outside code fences.'
    return error + _EXAMPLE


def _conflict(context, unit):
    if context.get('windows'):
        unit = _windows_entry(unit)
    if _self(unit):
        return not context['self_units'] or any(_matches(p, [q]) or _matches(q, [p])
                                                for p in unit['files'] for q in context['delegated'])
    return _delegated(unit) and not any(
        u['who'] == unit['who'] and u['scene'] == unit['scene'] and u['name'] == unit['name']
        for u in context['coding_units'])


def plan_gate(context, text, *, subagent=False):
    if subagent:
        return _decision()
    if context['failed_reviews'] >= 2:
        return _limit()
    parsed = parse_unit_lines(text)
    error = _plan_error(text, parsed, context['receipts'])
    if error:
        return _decision('deny', 'invalid_plan', error)
    if not context['approval']:
        if _coding(parsed):
            return _unapproved(context)
    elif any(_conflict(context, u) for u in parsed['valid']):
        return _decision('deny', 'plan_conflict', 'Use the delegated files and unit names in the approved table.')
    return _decision()


_VALUE = r"""(?:[^\s"']*"[^"]*"|[^\s"']*'[^']*'|[^\s"']+)"""
_GIT = re.compile(
    r"""(?<![\w.-])git(?:\.exe)?["']?\s+"""
    rf"""(?:(?:-c\s*{_VALUE}|--(?:git-dir|work-tree|namespace|config-env)\s+{_VALUE}"""
    rf"""|--(?!(?:git-dir|work-tree|namespace|config-env)\s)[\w-]+(?:={_VALUE})?|-(?!c)\w+)\s+)*"""
    r"""["']?(?:commit|push)(?=$|[\s"')])""", re.IGNORECASE,
)


def is_commit_attempt(command):
    return any(_GIT.search(part) for part in re.split(r"[\r\n;&|]", command))


def _obligation(context, decision):
    if context['failed_reviews'] >= 2:
        return _limit(decision)
    if context['evidence_errors']:
        return _decision(decision, 'evidence_errors', 'Resolve unreadable review evidence before closing.')
    if any(p.get('stale_or_orphaned') or not p.get('in_flight') for p in context['pending']):
        return _decision(decision, 'pending_contracts', 'Resolve unfinished pending contracts before closing.')
    if decision == 'continue' and context['review_in_flight']:
        return _decision()
    if context['open_approvals'] or context['review_in_flight']:
        paths = context['required_paths']
        suffix = f' ({len(paths)} total)' if len(paths) > 20 else ''
        return _decision(decision, 'unreviewed_changes', 'Obtain the required cross-vendor ACCEPT review '
                         'or ask the user for 豁免验收. Files: ' + ', '.join(paths[:20]) + suffix)
    return _decision()


def command_gate(context, command='', *, mcp_server=None, mcp_tool=None):
    if mcp_server == 'gemini-advisor_codex' and mcp_tool == 'advisor_review' and context['failed_reviews'] >= 2:
        return _limit()
    return _obligation(context, 'deny') if is_commit_attempt(command) else _decision()


def stop_gate(context, *, continuation_active=False):
    return _decision() if continuation_active else _obligation(context, 'continue')
