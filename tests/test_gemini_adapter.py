#!/usr/bin/env python3
"""Exercise AGY transcript, runner and byte evidence without a repository."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

from test_edit_gate import APPROVE, HOOKS, SELF, setup, transcript

sys.path.insert(0, str(HOOKS))
import gemini_adapter as adapter


def append(path, kind, content='', **fields):
    row = dict(type=kind, content=content, created_at=datetime.now(timezone.utc).isoformat(), **fields)
    with path.open('a', encoding='utf-8') as stream:
        stream.write('\n' + json.dumps(row) + '\n')


def create_agent(root, prompt='Review: P1 unit=后端 模块, web ui\nFiles: ["a.py"]\n只读', agent='child'):
    parent = root.parent / 'transcript_full.jsonl'
    child = root / (agent + ' 日志') / 'transcript.jsonl'
    child.parent.mkdir()
    append(parent, 'PLANNER_RESPONSE', tool_calls=[dict(name='invoke_subagent', args=dict(Role='review', Prompt=prompt))])
    info = dict(conversationId=agent, logAbsoluteUri=child.as_uri())
    append(parent, 'GENERIC', 'Created At: today\nCreated the following subagent:\n' + json.dumps(info, indent=2))
    return child


def discovery(root, data):
    parent = root.parent / 'transcript_full.jsonl'
    append(parent, 'USER_INPUT', '<USER_REQUEST>批准 P1</USER_REQUEST>', source='USER_EXPLICIT')
    append(parent, 'USER_INPUT', '# Resuming from a compaction', source='USER_EXPLICIT')
    append(parent, 'USER_INPUT', '撤销 P1', source='OTHER')
    child = root / 'Repo B'
    calls = [dict(name='write_file', args=dict(Path=str(root / p))) for p in (
        'Src/Foo', '../outside', '.scratch/log', '.other-advisor/running/' + 'b' * 64 + '.json')]
    calls.append(dict(name='edit_file', args='{"path":"b"}'))
    calls.append(dict(name='call_mcp_tool', args=dict(ServerName='gemini-advisor_codex', ToolName='advisor_review',
                                                     Arguments=json.dumps(dict(cwd=str(child), files=['A'])))))
    calls.append(dict(name='run_command', args=dict(CommandLine='node /p/dispatch.mjs --scene work --cwd "dir c" --files X,Y')))
    append(parent, 'PLANNER_RESPONSE', 'hello', tool_calls=calls)
    for folder in (child, root / 'dir c', root / 'undiscovered'):
        directory = folder / '.gemini-advisor/receipts'
        directory.mkdir(parents=True)
        receipt = dict(spec_hash=('f' if folder.name == 'undiscovered' else 'a') * 64, scene='review',
                       cwd=str(child), spec_files=['A'], review_files=['A'], changed_files=['d\\A'],
                       review_sha256={'A': 'b' * 64}, error_class='complete')
        (directory / 'review.json').write_text(json.dumps(receipt))
    pending = root / 'dir c/.gemini-advisor/pending'
    pending.mkdir()
    (pending / 'job.json').write_bytes(b'{"scene":"work","files":["X"]}\n')
    session = adapter.load_session(data)
    user, assistant, write, edit, mcp, cli = session['timeline']
    assert user['text'] == APPROVE and assistant['text'] == 'hello'
    assert write['path'] == 'Src/Foo' and edit['path'] == 'b'
    with patch.object(tempfile, 'tempdir', str(root)):
        temp_session = adapter.load_session(data)
        assert not any(event['kind'] == 'write' for event in temp_session['timeline'])
    assert mcp['scene'] == 'review' and mcp['cwd'] == str(child)
    assert cli['scene'] == 'work' and cli['files'] == ['X', 'Y']
    receipt, = session['receipts']
    assert receipt['spec_files'] == receipt['review_files'] == ['Repo B/A']
    assert receipt['changed_files'] == ['Repo B/d/A'] and receipt['review_sha256'] == {'Repo B/A': 'b' * 64}
    job, = session['pending']
    assert job['spec_files'] == ['dir c/X'] and job['stale_or_orphaned']
    running = pending.parent / 'running'
    running.mkdir()
    digest = hashlib.sha256((pending / 'job.json').read_bytes()).hexdigest()
    (running / (digest + '.json')).touch()
    live, = adapter.load_session(data)['in_flight']
    assert live == dict(kind='codex', scene='work', id=digest, plan_id=None, spec_files=['dir c/X'])
    (child / '.gemini-advisor/receipts/job.json').write_text(json.dumps(
        dict(spec_hash=digest, scene='work', error_class='complete')))
    assert not adapter.load_session(data)['pending']


def reviews(root, data):
    transcript(root)
    files = json.dumps(['./a.py', str(root / 'b.py')])
    child = create_agent(root, f'Review: P1 unit=后端 模块, web ui  \t\nFiles: {files}\n只读')
    data = dict(data, cwd=str(root / 'src'))
    (root / 'src').mkdir()
    create_agent(root, 'Research this problem', 'research')

    def review():
        result, = adapter.load_session(data)['subreviews']
        return result

    initial = review()
    assert initial['active'] and not initial['finished'] and not initial['parse_error']
    assert initial['unit_names'] == ['后端 模块', 'web ui'] and initial['readonly_declared']
    assert initial['files'] == ['src/a.py', 'b.py']
    event = dict(subagent_id='child', created_at=initial['created_at'],
                 prompt='Review: P1 unit=api  \nFiles: ["./src/app.py"]\nread-only')
    assert adapter._prompt(event)['files'] == ['src/app.py']
    assert adapter.load_session(data)['in_flight'][0]['id'] == 'child'
    full = child.with_name('transcript_full.jsonl')
    full.write_text('{')
    assert review()['active'] and not review()['parse_error']
    assert not adapter.load_session(data)['evidence_errors']
    parent = root.parent / 'transcript_full.jsonl'
    append(parent, 'SYSTEM_MESSAGE', '[Message] timestamp=t sender=child')
    result = review()
    assert result['finished'] and not result['active'] and result['parse_error']
    assert adapter.load_session(data)['evidence_errors'] == [f"subagent child: {result['parse_error']}"]
    full.unlink()
    assert str(child) in adapter.load_session(data)['evidence_errors'][0]
    full.touch()
    assert review()['parse_error']
    for message, expected in [('Verdict: REJECT\nBlocking: 1', 'REJECT'), ('bad', None),
                              ('Verdict: ACCEPT\nBlocking: x', None), ('\nVerdict: ACCEPT\n\nBlocking: 0', 'ACCEPT')]:
        append(full, 'PLANNER_RESPONSE', tool_calls=[dict(name='send_message', args=json.dumps(dict(Message=message)))])
        result = review()
        assert result['verdict'] == expected and bool(result['parse_error']) == (expected is None)
    assert result['blocking_count'] == 0
    transcript(root)
    child = create_agent(root, 'Review: P1 unit=all\nFiles: broken', 'other')
    append(child, 'PLANNER_RESPONSE', tool_calls=[dict(name='send_message', args=dict(Message='Verdict: ACCEPT-WITH-REWORK\nBlocking: 2'))])
    result = review()
    assert result['finished'] and not result['readonly_declared'] and result['parse_error']
    assert result['verdict'] == 'ACCEPT-WITH-REWORK' and result['blocking_count'] == 2
    child.write_text('')
    with patch.object(adapter.time, 'time', return_value=time.time() + 181):
        assert not review()['active']
        assert adapter.load_session(data)['evidence_errors'] == ['subagent other: Missing send_message']


def versions(root, data):
    transcript(root, 'Plan-ID: P1\n' + SELF, APPROVE, stamp='2026-01-01T00:00:00Z')
    raw = '文件'.encode('gbk')
    (root / 'a').write_bytes(raw)
    hashes = {'a': hashlib.sha256(raw).hexdigest(), 'gone': '<deleted>', 'a/sub': '<deleted>'}
    receipt = dict(scene='review', producer='codex', spec_hash='a' * 64, error_class='complete',
                   verdict='ACCEPT', blocking_count=0, review_files=list(hashes), review_sha256=hashes,
                   review_frozen_at='2026-01-02T00:00:00Z', finished_at='2026-01-03T00:00:00Z')
    (root / '.gemini-advisor/receipts/a.json').write_text(json.dumps(receipt))
    assert adapter.load_session(data)['scope_versions'] == {}
    assert adapter.evaluate_session(data)['status'] == 'closed'
    (root / 'a').write_bytes(b'changed')
    assert adapter.evaluate_session(data)['status'] == 'open'
    (root / 'gone').symlink_to(root.parent / 'outside')
    assert 'gone' in adapter.evaluate_session(data)['evidence_errors'][0]
    (root / 'gone').unlink()
    (root / 'gone').mkdir()
    assert 'gone' in adapter.evaluate_session(data)['evidence_errors'][0]


def main():
    for case in (discovery, reviews, versions):
        with tempfile.TemporaryDirectory() as tmp:
            root = setup(tmp)
            case(root, dict(cwd=str(root), workspacePaths=[str(root)], transcriptPath=str(root.parent / 'transcript.jsonl')))
    print('PASS transcript discovery, subagent evidence, GBK versions, deletion and symlink escape')


if __name__ == '__main__':
    main()
