"""验证评测本身，不为启发式整体通过率设阈值。"""
import io
import json
import unittest
from collections import Counter
from contextlib import redirect_stdout
from unittest.mock import patch

from core.recommend import inspect_context, rank
from tools import reply_checks as checks


class ReplyChecksTests(unittest.TestCase):
    def test_corpus_contract(self):
        cases = checks.PAIRS + checks.BOUNDARIES
        self.assertGreaterEqual(len(checks.PAIRS), 20)
        self.assertEqual(len({c.id for c in cases}), len(cases))
        self.assertEqual(len({c.message for c in cases}), len(cases))
        self.assertTrue({'时间', '星期', '数量', '承诺', '拒绝', '澄清'} <= {p.category for p in checks.PAIRS})
        for case in cases:
            self.assertRegex(case.id, r'^[A-Z]+[0-9]+$')
            self.assertTrue(case.message.strip())
        for pair in checks.PAIRS:
            self.assertIn(pair.intent, ('auto', 'accept', 'decline', 'clarify', 'wait'))
            self.assertIn(pair.reserve, (None, 0, 10, 20, 30))
            self.assertTrue(pair.correct.strip() and pair.conflict.strip())
            self.assertNotEqual(pair.correct, pair.conflict)
        self.assertEqual({b.silence for b in checks.BOUNDARIES}, {True, False})
        for case in checks.BOUNDARIES:
            self.assertIs(type(case.silence), bool)
            self.assertTrue(case.probe.strip())

    def test_denominators_and_failures(self):
        result = checks.report()
        self.assertEqual({k: v['n'] for k, v in result['categories'].items()},
                         dict(Counter(p.category for p in checks.PAIRS)))
        for name, stats in result['categories'].items():
            ids = {p.id for p in checks.PAIRS if p.category == name}
            self.assertEqual(stats['kept'] + len(stats['lost_ids']), len(ids))
            self.assertEqual(stats['blocked'] + len(stats['leaked_ids']), len(ids))
            failures = set(stats['lost_ids']) | set(stats['leaked_ids'])
            self.assertCountEqual(stats['failed_ids'], failures)
            self.assertLessEqual(failures, ids)
        for label, expected in [('应静默', True), ('应可回复', False)]:
            ids = {b.id for b in checks.BOUNDARIES if b.silence is expected}
            stats = result['boundary'][label]
            self.assertEqual(stats['n'], len(ids))
            self.assertLessEqual(set(stats['failed_ids']), ids)
            for key in ('detected_correct', 'action_correct'):
                self.assertIn(stats[key], range(len(ids) + 1))

    def test_all_pass_through_and_all_blocked_are_both_failures(self):
        # Exercise the counting code independently of whatever mistakes the real ranker makes.
        for allow in (True, False):
            def fake(message, candidates, **kwargs):
                return dict(allowed=candidates if allow else [], blocked=[] if allow else ['冲突'] * 2)

            with patch.object(checks, 'rank', side_effect=fake):
                groups = checks._pairs()
            for stats in groups.values():
                self.assertEqual(stats['kept'], stats['n'] if allow else 0)
                self.assertEqual(stats['blocked'], 0 if allow else stats['n'])
                self.assertEqual(len(stats['failed_ids']), stats['n'])

    def test_json_only_reproducible(self):
        outputs = []
        for _ in range(2):
            with redirect_stdout(io.StringIO()) as stream:
                checks.main()
            outputs.append(stream.getvalue())
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(len(outputs[0].splitlines()), 1)
        data = json.loads(outputs[0], parse_constant=lambda token: self.fail(token))
        self.assertEqual(data, checks.report())
        feedback = data['feedback']
        self.assertTrue(feedback['synthetic'])
        self.assertCountEqual(feedback['before'], feedback['after'])
        self.assertNotEqual(feedback['before'][0], feedback['after'][0])
        self.assertTrue(feedback['reordered'])


class RegressionTests(unittest.TestCase):
    def test_motion_is_not_silence(self):
        for text in ('先别回家吃饭', '不用回我家取快递', '你临时回去了也没事',
                     '我暂时不回复群消息', '别回头看', '不要再联系他', '她说：不要再打电话'):
            self.assertFalse(inspect_context(text)['boundary'], text)
        for text in ('暂时别回我', '这会儿先不用回复', '请别再给我发微信'):
            self.assertTrue(inspect_context(text)['boundary'], text)

    def test_chinese_clock_and_unresolved_period(self):
        for text in ('我：五点一刻得走', '我：十点半要开会', '我：三点半必须出发；甲：早上八点开门',
                     '我：下午四点不必走了', '我：下午三点不需要出门', '我：六点到七点有课'):
            self.assertIsNone(inspect_context(text)['deadline'], text)
        self.assertEqual(inspect_context('我：下午五时零七分必须离开')['deadline'], 1027)
        self.assertEqual(inspect_context('我：中午十一点半得走')['deadline'], 690)
        self.assertEqual(inspect_context('我：晚上十二点得走')['deadline'], 0)
        self.assertEqual(inspect_context('我：上午九点三刻要出发')['deadline'], 585)

    def test_negation_and_question_scope(self):
        self.assertTrue(rank('帮我取海报吗', ['不行，我不能帮你取'], 'decline')['reply'])
        self.assertFalse(rank('帮我取海报吗', ['我能取，放哪儿？'], 'auto')['reply'])
        self.assertTrue(rank('九点取海报', ['能改到十点吗？'])['reply'])
        self.assertFalse(rank('九点取海报', ['十点取海报，在哪儿等？'])['reply'])

    def test_long_nonmatching_fragments(self):
        text = '别' + '再' * 1500 + '说了' + ' ' * 4000 + '散会'
        self.assertFalse(inspect_context(text)['boundary'])
        self.assertFalse(inspect_context(' ' .join(['还是'] * 500))['boundary'])
