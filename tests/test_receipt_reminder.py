#!/usr/bin/env python3
"""Stop hook discovery, state transitions and exclusive claims."""
import hashlib
import json
import os
import time
import unittest

from test_hook_launcher import HookCase, PLUGIN

ALLOW = {'decision': 'allow'}


class Receipt(HookCase):
    script = 'receipt-reminder.py'

    def pending(self, root, name='unit.json', content=b'{"scene":"work"}\n'):
        directory = root / '.gemini-advisor'
        for subdir in ('pending', 'receipts', 'running'):
            (directory / subdir).mkdir(parents=True, exist_ok=True)
        (directory / 'pending' / name).write_bytes(content)
        return directory / 'receipts' / (hashlib.sha256(content).hexdigest() + '.json')

    def reason(self, **options):
        result = self.invoke(**options)
        self.assertEqual(set(result), {'decision', 'reason'})
        self.assertEqual(result['decision'], 'continue')
        self.assertTrue(result['reason'].startswith('gemini-advisor receipt reminder:'))
        return result['reason']

    def test_stop_guards(self):
        self.assertEqual(self.invoke(), ALLOW)
        self.trace(dict(type='PLANNER_RESPONSE', content='Verdict: REJECT',
                        tool_calls=[dict(name='write_file', args={'Path': 'x'})]),
                   dict(type='GENERIC', status='DONE'))
        self.assertEqual(self.invoke(), ALLOW)
        self.pending(self.repo)
        for guard in (dict(continuationActive=True), dict(terminationReason='ERROR'),
                      dict(rootConversationId='parent'), dict(conversationId=''),
                      dict(conversationId='..\\x', rootConversationId='..\\x')):
            self.assertEqual(self.invoke(**guard), ALLOW)
        self.assertFalse(self.markers.exists())
        self.reason(terminationReason='NO_TOOL_CALL')

    def test_running_and_complete(self):
        receipt = self.pending(self.repo)
        receipt.write_bytes(b'{"error_class":"complete","verdict":"REJECT"}')
        self.assertEqual(self.invoke(), ALLOW)
        receipt.unlink()
        running = receipt.parents[1] / 'running' / receipt.name
        running.touch()
        self.assertEqual(self.invoke(), ALLOW)
        stale = time.time() - 181
        os.utime(running, (stale, stale))
        self.assertIn('no_receipt', self.reason())

    def test_state_changes(self):
        receipt = self.pending(self.repo)
        self.assertIn('unit.json (no_receipt)', self.reason())
        self.assertEqual(self.invoke(), ALLOW)
        receipt.write_bytes(b'{')
        self.assertEqual(self.invoke(), ALLOW)
        for state in ('timeout', 'verification_failed', 'cooldown'):
            receipt.write_text(json.dumps({'error_class': state}), encoding='utf-8')
            reason = self.reason()
            self.assertIn(f'unit.json ({state})', reason)
            self.assertIn('--force', reason)
            self.assertEqual(self.invoke(), ALLOW)
        self.assertEqual(len(list(self.markers.glob('main-receipt-*'))), 4)

    def test_model_unresolved(self):
        receipt = self.pending(self.repo)
        receipt.write_text(json.dumps({'error_class': 'model_unresolved'}), encoding='utf-8')
        reason = self.reason()
        self.assertIn(f'unit.json (model_unresolved): Do not rerun this spec, it would fail again. '
                      f'Follow next_action in "{receipt}"', reason)
        for word in ('run-codex.mjs', '--force', 'retry below'):
            self.assertNotIn(word, reason)
        self.assertEqual(self.invoke(), ALLOW)
        self.pending(self.repo, 'other.json', b'{}')
        other = receipt.with_name(hashlib.sha256(b'{"n":1}').hexdigest() + '.json')
        self.pending(self.repo, 'again.json', b'{"n":1}')
        other.write_text(json.dumps({'error_class': 'model_unresolved'}), encoding='utf-8')
        reason = self.reason()
        self.assertEqual(reason.count('run-codex.mjs'), 1)
        self.assertIn('retry below', reason)
        self.assertIn('again.json (model_unresolved): Do not rerun', reason)

    def test_merged_roots_and_commands(self):
        roots = [self.repo, self.home / 'workspace', self.home / 'cli dispatch',
                 self.home / 'cli run', self.home / 'mcp']
        for root in roots:
            self.pending(root)
        self.pending(self.repo, 'second.json', b'{}')
        self.trace(dict(type='PLANNER_RESPONSE', tool_calls=[
            dict(name='run_command', args={'CommandLine': f'node "plugin/dispatch.mjs" --cwd "{roots[2]}"'}),
            dict(name='run_command', args={'CommandLine': "node run-codex.mjs --cwd='cli run'", 'Cwd': str(self.home)}),
            dict(name='call_mcp_tool', args=json.dumps(dict(ServerName='gemini-advisor_codex',
                 ToolName='advisor_dispatch', Arguments=json.dumps(dict(cwd=str(roots[4]))))))]))
        self.data['workspacePaths'] = [str(roots[1]), str(self.repo / '..' / self.repo.name)]
        reason = self.reason()
        self.assertEqual(reason.count('run-codex.mjs'), 6)
        self.assertIn('second.json', reason)
        self.assertIn('Do not delete or rerun specs queued by another session', reason)
        self.assertIn('tell the user', reason)
        for root in roots:
            spec = root / '.gemini-advisor' / 'pending' / 'unit.json'
            runner = PLUGIN / 'scripts' / 'run-codex.mjs'
            self.assertIn(f'node "{runner}" --spec "{spec}" --cwd "{root}"', reason)
        self.assertEqual(self.invoke(), ALLOW)

    def test_concurrent_claim(self):
        self.pending(self.repo)
        self.assertCountEqual([out['decision'] for out in self.invoke(count=2)], ['continue', 'allow'])

    def test_unwritable(self):
        self.pending(self.repo)
        self.markers.parent.touch()
        self.assertEqual(self.invoke(expect_error=True), ALLOW)


if __name__ == '__main__':
    unittest.main()
