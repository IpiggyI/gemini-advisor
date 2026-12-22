"""PostInvocation hook for successful deliverable writes."""
import re

from unit_rules import (as_dict, claim_reminder_marker, emit, extract_latest_judgment,
                        is_subagent, load_transcript_rows, read_input, write_target)


def succeeded(row):
    if (row.get('error') or row.get('denied') or row.get('is_error') or row.get('success') is False
            or row.get('status') not in (None, 'DONE', 'SUCCESS', 'COMPLETED')):
        return False
    content = row.get('content') or row.get('output') or row.get('response') or ''
    return bool(content or row.get('status')) and not re.search(
        r'Encountered error|\b(?:denied|rejected|cancelled|canceled|failed)\b(?![./_-]\w)|^\s*error\b',
        content, re.I)


def written_units(data, rows, initial):
    latest = None
    for index, row in enumerate(rows):
        if row.get('type') != 'PLANNER_RESPONSE':
            continue
        step = row['step_index']
        latest = extract_latest_judgment([row]) or latest
        if step < initial or (latest and latest[0] != 'self'):
            continue
        for offset, call in enumerate(row.get('tool_calls') or [], 1):
            if index + offset >= len(rows) or rows[index + offset].get('type') != 'GENERIC':
                break
            if call.get('name') not in ('write_file', 'edit_file'):
                continue
            if succeeded(rows[index + offset]) and write_target(data, as_dict(call.get('args'))):
                yield latest[1:] if latest else 'missing'
                break


def reminder(data):
    if not data or is_subagent(data) or not data.get('conversationId'):
        return {}
    path = data.get('transcriptPath')
    if not isinstance(path, str) or not path.strip():
        return {}
    initial = data.get('initialNumSteps')
    if type(initial) is not int or initial < 0:
        return {}
    rows = load_transcript_rows(path)
    subjects = dict.fromkeys(written_units(data, rows, initial))
    facts = []
    for subject in subjects:
        if claim_reminder_marker(data['conversationId'], 'judgment', subject):
            facts.append('no judgment' if subject == 'missing' else 'who=self')
    if not facts:
        return {}
    message = (
        'gemini-advisor judgment reminder: A deliverable write succeeded with '
        + ' or '.join(dict.fromkeys(facts)) + '. Follow explicit user instructions and waivers. '
        'Re-route if a delegation default or user declaration assigns the unit elsewhere. '
        'Otherwise carry on. Explain any skipped applicable default in one sentence. '
        'No need to add or rewrite a judgment line.'
    )
    return {'injectSteps': [{'systemMessage': {'systemMessage': message}}], 'terminationBehavior': ''}


if __name__ == '__main__':
    try:
        emit(reminder(read_input()))
    except Exception:
        emit({})
