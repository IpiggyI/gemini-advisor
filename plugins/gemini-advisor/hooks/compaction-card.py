"""PreInvocation hook: re-inject delegation card once after each compaction checkpoint."""
import json
import os
from pathlib import Path

from unit_rules import claim_reminder_marker, emit, is_subagent, load_delegation_card, read_input

CARD_HEADER = '# Delegation card'


def _read_rows(transcript_path):
    path = Path(transcript_path)
    candidates = [path, path.with_name('transcript_full.jsonl')]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            with candidate.open(encoding='utf-8') as stream:
                rows = [json.loads(line) for line in stream if line.strip()]
            if all(isinstance(row, dict) for row in rows):
                return rows
        except (OSError, ValueError, UnicodeError):
            continue
    return None


def reinject(data):
    if (not data or is_subagent(data) or not data.get('conversationId')
            or os.environ.get('GEMINI_ADVISOR_SKIP_CARD') == '1'):
        return {}
    path = data.get('transcriptPath')
    if not isinstance(path, str) or not path.strip():
        return {}
    rows = _read_rows(path)
    if not rows:
        return {}
    cp_idx = None
    for index, row in enumerate(rows):
        if row.get('type') == 'CHECKPOINT':
            cp_idx = index
    if cp_idx is None:
        return {}
    for row in rows[cp_idx + 1:]:
        if row.get('type') == 'SYSTEM_MESSAGE' and CARD_HEADER in (row.get('content') or ''):
            return {}
    subject = (cp_idx, rows[cp_idx].get('step_index', cp_idx))
    if not claim_reminder_marker(data['conversationId'], 'compaction-card', subject):
        return {}
    card_text = load_delegation_card()
    if not card_text:
        return {}
    return {'injectSteps': [{'systemMessage': {'systemMessage': card_text}}]}


if __name__ == '__main__':
    try:
        emit(reinject(read_input()))
    except Exception:
        emit({})
