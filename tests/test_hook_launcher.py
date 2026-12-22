#!/usr/bin/env python3
"""Hook manifest, launcher and isolated hook process tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1] / 'plugins' / 'gemini-advisor'
HOOKS = PLUGIN / 'hooks'
EVENTS = {'session-start': ('SessionStart', 20), 'judgment-reminder': ('PostInvocation', 10),
          'receipt-reminder': ('Stop', 20)}


class HookCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.repo = self.home / 'test repo'
        self.repo.mkdir()
        self.markers = self.home / '.gemini-advisor' / 'reminded'
        self.transcript = self.home / 'transcript.jsonl'
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                        PLUGIN_ROOT=str(PLUGIN), GEMINI_ADVISOR_SKIP_CARD='0', PYTHONDONTWRITEBYTECODE='1')
        self.data = dict(conversationId='main', rootConversationId='main', cwd=str(self.repo),
                         workspacePaths=[], initialNumSteps=0)

    def trace(self, *rows):
        self.data['transcriptPath'] = str(self.transcript)
        self.transcript.write_text('\n'.join(json.dumps(dict({'step_index': i}, **row))
                                             for i, row in enumerate(rows)), encoding='utf-8')

    def invoke(self, count=1, expect_error=False, **kwargs):
        payload = json.dumps(dict(self.data, **kwargs)).encode()
        processes = [subprocess.Popen([sys.executable, '-X', 'utf8', str(HOOKS / self.script)],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, env=self.env) for _ in range(count)]
        for process in processes:
            process.stdin.write(payload)
            process.stdin.close()
            process.stdin = None
        results = []
        for process in processes:
            out, err = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, err)
            if expect_error:
                self.assertIn(b'Cannot create reminder marker', err)
            else:
                self.assertEqual(err, b'')
            self.assertNotIn(b'"deny"', out)
            results.append(json.loads(out))
        return results[0] if count == 1 else results


class Launcher(HookCase):
    def test_manifest(self):
        manifest = json.loads((PLUGIN / 'hooks.json').read_text(encoding='utf-8'))
        self.assertEqual(set(manifest), set(EVENTS))
        self.assertNotIn('PreToolUse', json.dumps(manifest))
        for name, (event, timeout) in EVENTS.items():
            command = f"set _='& hooks\\run-hook.cmd {name} & exit /b & '&& exec /bin/sh ./hooks/run-hook.sh {name}"
            self.assertEqual(manifest[name], {event: [dict(type='command', command=command, timeout=timeout)]})
            self.assertTrue((HOOKS / (name + '.py')).is_file())
        for suffix in ('sh', 'cmd'):
            launcher = (HOOKS / ('run-hook.' + suffix)).read_text(encoding='utf-8')
            self.assertIn('-X utf8', launcher)
            for token in ('-gate', 'GEMINI_ADVISOR_BUFFERED', 'findstr', 'deny'):
                self.assertNotIn(token, launcher)

    def launch(self, name, **env):
        run = subprocess.run(['/bin/sh', str(HOOKS / 'run-hook.sh'), name], env=dict(self.env, **env),
                             input=json.dumps(self.data).encode(), capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn(b'"deny"', run.stdout)
        return json.loads(run.stdout)

    def test_routes(self):
        self.assertIn('injectSteps', self.launch('session-start'))
        self.trace(dict(type='PLANNER_RESPONSE', tool_calls=[dict(name='write_file', args={'Path': 'a'})]),
                   dict(type='GENERIC', status='DONE'))
        self.assertIn('injectSteps', self.launch('judgment-reminder'))
        pending = self.repo / '.gemini-advisor' / 'pending'
        pending.mkdir(parents=True)
        (pending / 'a.json').write_bytes(b'{}')
        self.assertEqual(self.launch('receipt-reminder')['decision'], 'continue')

    def test_fallback(self):
        self.assertEqual(self.launch('unknown'), {'decision': 'allow'})
        for name in EVENTS:
            expected = {'decision': 'allow'} if name == 'receipt-reminder' else {}
            self.assertEqual(self.launch(name, PATH=str(self.home)), expected)


if __name__ == '__main__':
    unittest.main()
