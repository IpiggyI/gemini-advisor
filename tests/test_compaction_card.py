#!/usr/bin/env python3
"""PreInvocation compaction card re-injection tests."""
import json
import unittest

from test_hook_launcher import HookCase

USER = dict(type='USER_INPUT', content='hello')
CKPT = dict(type='CHECKPOINT', content='# Resuming from a compaction')
CARD_MSG = dict(type='SYSTEM_MESSAGE', content='injected:\n# Delegation card\nbody')
OTHER_MSG = dict(type='SYSTEM_MESSAGE', content='other system message')


class CompactionCard(HookCase):
    script = 'compaction-card.py'

    def check_card(self, result):
        self.assertEqual(set(result), {'injectSteps'})
        self.assertEqual(len(result['injectSteps']), 1)
        message = result['injectSteps'][0]['systemMessage']['systemMessage']
        self.assertIn('# Delegation card', message)
        self.assertNotIn('{plugin_root}', message)

    def test_no_checkpoint_does_not_inject(self):
        self.trace(USER, OTHER_MSG)
        self.assertEqual(self.invoke(), {})
        self.assertFalse(self.markers.exists())

    def test_injects_once_per_checkpoint_and_again_after_second(self):
        self.trace(USER, CKPT, USER)
        self.check_card(self.invoke())
        self.assertEqual(self.invoke(), {})
        self.assertEqual(len(list(self.markers.glob('main-compaction-card-*'))), 1)
        self.trace(USER, CKPT, CARD_MSG, USER, CKPT, USER)
        self.check_card(self.invoke())
        self.assertEqual(self.invoke(), {})
        self.assertEqual(len(list(self.markers.glob('main-compaction-card-*'))), 2)

    def test_existing_card_after_checkpoint_skips_injection(self):
        self.trace(USER, CKPT, CARD_MSG, USER)
        self.assertEqual(self.invoke(), {})
        self.assertFalse(self.markers.exists())

    def test_exemptions_and_fail_open(self):
        self.trace(USER, CKPT, USER)
        for options in [dict(rootConversationId='parent'), dict(conversationId='../x', rootConversationId='../x'),
                        dict(conversationId=''), dict(transcriptPath='')]:
            self.assertEqual(self.invoke(**options), {})
        old_skip = self.env['GEMINI_ADVISOR_SKIP_CARD']
        self.env['GEMINI_ADVISOR_SKIP_CARD'] = '1'
        try:
            self.assertEqual(self.invoke(), {})
        finally:
            self.env['GEMINI_ADVISOR_SKIP_CARD'] = old_skip
        self.transcript.write_text('{', encoding='utf-8')
        self.assertEqual(self.invoke(), {})
        self.assertFalse(self.markers.exists())

    def test_fallback_to_full_transcript(self):
        full = self.home / 'transcript_full.jsonl'
        full.write_text('\n'.join(json.dumps(dict({'step_index': i}, **row))
                                  for i, row in enumerate((USER, CKPT))), encoding='utf-8')
        self.transcript.write_bytes(b'invalid')
        self.data['transcriptPath'] = str(self.transcript)
        self.check_card(self.invoke())

    def test_concurrent_claim(self):
        self.trace(USER, CKPT, USER)
        self.assertEqual(self.invoke(count=2).count({}), 1)

    def test_unwritable_markers(self):
        self.trace(USER, CKPT, USER)
        self.markers.parent.touch()
        self.assertEqual(self.invoke(expect_error=True), {})


if __name__ == '__main__':
    unittest.main()
