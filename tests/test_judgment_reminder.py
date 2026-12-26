#!/usr/bin/env python3
"""PostInvocation write correlation and judgment reminders."""
import json
import sys
import tempfile
import unittest

from test_hook_launcher import HookCase, HOOKS

sys.path.insert(0, str(HOOKS))
from unit_rules import extract_latest_judgment

SELF = 'Unit: fix who=self basis=small patch'
WORK = 'Unit: fix who=codex scene=work basis=backend'
TABLE_HEADER = '| 单元 | 执行方 | 依据 |\n|---|---|---|\n'
WRITE = dict(name='write_file', args=json.dumps({'Path': 'src/a.py'}))
EDIT = dict(name='edit_file', args={'TargetFile': 'b.py'})
READ = dict(name='read_file', args={'Path': 'c.py'})
DONE = dict(type='GENERIC', status='DONE', content='File written')


def planner(text='', *calls):
    return dict(type='PLANNER_RESPONSE', content=text, tool_calls=calls)


class Judgment(HookCase):
    script = 'judgment-reminder.py'

    def check_message(self, result, fact):
        self.assertEqual(set(result), {'injectSteps', 'terminationBehavior'})
        self.assertEqual(result['terminationBehavior'], '')
        self.assertEqual(len(result['injectSteps']), 1)
        message = result['injectSteps'][0]['systemMessage']['systemMessage']
        self.assertTrue(message.startswith('gemini-advisor judgment reminder:'))
        self.assertIn(fact, message)

    def test_same_text_distinct_steps_and_merged_writes(self):
        self.trace(planner(SELF, WRITE, EDIT), DONE, DONE)
        self.check_message(self.invoke(), 'who=self')
        self.assertEqual(self.invoke(), {})
        self.trace(planner(SELF, WRITE, EDIT), DONE, DONE, planner(SELF), planner('', EDIT), DONE)
        self.check_message(self.invoke(initialNumSteps=4), 'who=self')
        self.assertEqual(self.invoke(), {})
        self.assertEqual(len(list(self.markers.glob('main-judgment-*'))), 2)

    def test_missing_and_later_declaration(self):
        self.trace(planner('', WRITE), DONE, planner(WORK))
        self.check_message(self.invoke(), 'no judgment')
        self.trace(planner(), planner('', EDIT), DONE)
        self.assertEqual(self.invoke(), {})
        self.trace(planner(WORK), planner('', EDIT), DONE)
        self.assertEqual(self.invoke(conversationId='other', rootConversationId='other'), {})

    def test_non_writes_and_results(self):
        self.trace(planner(SELF, WRITE), DONE, planner('', READ), DONE)
        self.assertEqual(self.invoke(initialNumSteps=2), {})
        for result in ([], [dict(DONE, status='ERROR')], [dict(DONE, error='failed')],
                       [dict(DONE, denied=True)], [dict(DONE, success=False)],
                       [dict(DONE, content='Permission denied')], [dict(DONE, status='RUNNING')],
                       [dict(DONE, content='Encountered error in step execution')], [planner(), DONE]):
            self.trace(planner(SELF, READ, WRITE), DONE, *result)
            self.assertEqual(self.invoke(), {}, result)
        self.trace(planner(SELF, READ, EDIT), dict(DONE, status='ERROR'), DONE)
        self.check_message(self.invoke(), 'who=self')

    def test_exemptions_and_invalid_input(self):
        paths = ['.scratch/x', '.agent-discuss/x', '.memory/x', '.gemini-advisor/x', '.trellis/x',
                 'docs/adr/a', 'docs/agents/a', 'AGENTS.md', 'GEMINI.md', 'CONTEXT.md', '../outside',
                 '.other-advisor/running/' + 'a' * 64 + '.json']
        calls = [dict(name='write_file', args={'Path': p}) for p in paths]
        self.trace(planner('', *calls), *([DONE] * len(paths)))
        self.assertEqual(self.invoke(), {})
        self.trace(planner(SELF, WRITE), DONE)
        for options in [dict(cwd=tempfile.gettempdir()), dict(rootConversationId='parent'),
                        dict(conversationId='../x', rootConversationId='../x'), dict(conversationId=''),
                        dict(transcriptPath=''), dict(initialNumSteps=None)]:
            self.assertEqual(self.invoke(**options), {})
        self.transcript.write_text('{', encoding='utf-8')
        self.assertEqual(self.invoke(), {})
        self.assertFalse(self.markers.exists())

    def test_full_transcript_and_visible_text(self):
        self.trace(planner(SELF), planner('```text\n' + WORK + '\n```\n> ' + WORK),
                   dict(type='USER_INPUT', content=WORK), dict(type='SYSTEM_MESSAGE', content=WORK),
                   planner('', WRITE), DONE)
        self.transcript.rename(self.home / 'transcript_full.jsonl')
        self.transcript.write_bytes(b'invalid')
        self.check_message(self.invoke(), 'who=self')

    def test_roles_and_tables(self):
        for who, aliases in [('self', ['主会话', '主控', '本会话', '本会话（`self`）', '`本会话`（`self`）',
                                       '`本会话（self）`', 'self (inline)', '`self` (inline)', '`self (inline)`']),
                             ('codex', ['`codex`（Wave 1 异步）', 'Codex（`work`）', 'codex (Wave 1)（异步）',
                                        '``codex``', '``codex``（Wave 1）']),
                             ('worker', ['worker', '子代理', '可写子代理', 'worker（self 子代理）']),
                             ('research', ['调研', '研究']),
                             ('work', ['codex 执行', 'codex/work', 'work', 'codex/work (Wave 2)']),
                             ('swarm', ['蜂群']),
                             ('plan', ['codex 规划', '规划', 'plan']),
                             ('review', ['交叉审查', 'codex 审查', 'gemini 审查', '审查', 'codex/review', 'review'])]:
            for alias in aliases:
                raw = f'| 修复 | {alias} | 小改 |'
                text = TABLE_HEADER + raw
                self.assertEqual(extract_latest_judgment([planner(SELF), planner(text)]), (who, 1, raw))
        unit = 'Unit: fix who=本会话 basis=patch'
        self.assertEqual(extract_latest_judgment([planner(unit)]), ('self', 0, unit))
        worker_unit = 'Unit: stats who=worker basis=isolation'
        self.assertEqual(extract_latest_judgment([planner(worker_unit)]), ('worker', 0, worker_unit))
        table = '| Unit | Who | Basis | Files |\n|---|---|---|---|\n| fix | work | patch | a |'
        self.trace(planner(SELF), planner(table, WRITE), DONE)
        self.assertEqual(self.invoke(), {})
        self.trace(planner(table), planner('Unit: fix who=主控 basis=patch', EDIT), DONE)
        self.check_message(self.invoke(), 'who=self')

    def test_reviewer_tables(self):
        cases = [
            ('| 单元 | 执行方 | 评审方 | 依据 |\n|---|---|---|---|\n', 4),
            ('| Unit | Who | Reviewer | Basis |\n|---|---|---|---|\n', 4),
            ('| 单元 | 执行方 | 评审方 | 依据 | 范围 |\n|---|---|---|---|---|\n', 5),
            ('| Unit | Who | Reviewer | Basis | Files |\n|---|---|---|---|---|\n', 5),
        ]
        for header, width in cases:
            extra = ' | a.py' if width == 5 else ''
            for role in ('worker', 'codex'):
                with self.subTest(header=header.splitlines()[0], role=role):
                    table = header + f'| u1 | {role} | review | reason{extra} |'
                    self.trace(planner(SELF), planner(table, WRITE), DONE)
                    self.assertEqual(self.invoke(), {})
            with self.subTest(header=header.splitlines()[0], role='self'):
                table = header + f'| u1 | worker | codex | iso{extra} |\n| u2 | self | none | ui{extra} |'
                self.trace(planner(table, WRITE), DONE)
                self.check_message(self.invoke(conversationId=f'self-{width}-{len(header)}',
                                               rootConversationId=f'self-{width}-{len(header)}'), 'who=self')

    def test_last_annotated_role_controls_reminder(self):
        for role in ['`codex`（Wave 1 异步）', 'Codex（`work`）']:
            with self.subTest(role=role):
                table = TABLE_HEADER + f'| 规划 | self | 小改 |\n| 修复 | {role} | 后端 |'
                self.trace(planner(table, WRITE), DONE)
                self.assertEqual(self.invoke(), {})
        for role in ['本会话（`self`）', 'self (inline)']:
            with self.subTest(role=role):
                table = TABLE_HEADER + f'| 规划 | codex | 后端 |\n| 修复 | {role} | 小改 |'
                self.trace(planner(table, WRITE), DONE)
                self.check_message(self.invoke(), 'who=self')

    def test_invalid_role_cells_preserve_previous_judgment(self):
        for role in ['委托给 codex（异步）', '待定（self）', '(self)', 'self (unclosed',
                     'self (inline) extra', 'self（错配)', '`self` and `codex`', 'self (a (b))', '``self`']:
            with self.subTest(role=role):
                table = TABLE_HEADER + f'| 修复 | {role} | 小改 |'
                self.assertEqual(extract_latest_judgment([planner(SELF), planner(table)]), ('self', 0, SELF))

    def test_concurrent_claim(self):
        self.trace(planner(SELF, WRITE), DONE)
        self.assertEqual(self.invoke(count=2).count({}), 1)

    def test_unwritable(self):
        self.trace(planner(SELF, WRITE), DONE)
        self.markers.parent.touch()
        self.assertEqual(self.invoke(expect_error=True), {})


if __name__ == '__main__':
    unittest.main()
