"""Regression cases from the cross-client review. All messages are synthetic."""

import json
import unittest

from core import native_reply as native
from core.cooperative import evaluate_choices, options
from core.recommend import inspect_context, rank
from core.reply_evidence import analyze


class ConversationReviewTests(unittest.TestCase):
    def test_unpaired_quotes_cannot_hide_another_speaker(self):
        text = '甲：我刚读到“\n乙：别再联系我\n甲：”这句话'
        self.assertEqual(native.plan(text)['status'], 'boundary')
        self.assertTrue(inspect_context(text)['boundary'])
        self.assertFalse(inspect_context('他说“甲；乙：别再联系我”是什么意思')['boundary'])

    def test_boundary_is_shared_by_web_and_native(self):
        for message, expected in [
            ('你说过会尊重我所以别再联系我', True),
            ('请不要再发了', True),
            ('Please leave me alone.', True),
            ('朋友说请勿打扰是什么意思', False),
            ('她说如果没急事就别再联系我', False),
            ('你说过别再联系我是什么意思', False),
        ]:
            with self.subTest(message=message):
                self.assertEqual(inspect_context(message)['boundary'], expected)
                self.assertEqual(native.plan(message)['status'] == 'boundary', expected)

    def test_target_without_new_turn_must_not_reopen_a_replied_request(self):
        rows = [
            ('her', '明天一起去吗？', '小甲'),
            ('me', '已经答应了', None),
            ('her', '活动取消了', '小乙'),
        ]
        self.assertEqual(native.plan(native.transcript(rows, 8, '小甲'))['status'], 'wait')
        rows = [('her', '替我值班好吗？', '小甲'), ('her', '晚安', '小乙')]
        self.assertEqual(native.plan(native.transcript(rows, 8, '小乙'))['status'], 'ready')
        for keep in (0, -1, True):
            with self.assertRaises(ValueError):
                native.transcript(rows, keep, None)

    def test_group_prompts_never_borrow_my_answer_to_another_contact(self):
        rows = [
            ('her', '今天能替我值班吗？', '乙'),
            ('me', '我下午三点得走', None),
            ('her', '明天能帮我搬家吗？', '甲'),
        ]
        self.assertEqual(native.transcript(rows, 8, '甲'), '甲：明天能帮我搬家吗？')
        rows.extend([('me', '我下午四点得走', None), ('her', '那最晚几点？', '甲')])
        self.assertEqual(inspect_context(native.transcript(rows, 8, '甲'))['deadline'], 960)

    def test_weekday_before_a_time_or_count(self):
        for text, fact in [
            ('周五八点见', '八点'),
            ('周三15:00开会', '15:00'),
            ('周四三个人参加', '三个'),
        ]:
            self.assertIn('对方：' + fact, inspect_context(text)['facts'])

    def test_clarification_about_arrival_and_receipt(self):
        for text in ('我来得及吗？', '我会收到通知吗？'):
            self.assertTrue(rank('明天需要现场签到', [text], 'clarify')['allowed'])

    def test_questions_do_not_turn_an_acceptance_into_a_refusal(self):
        msg = '你能帮我值班吗？'
        for intent in ('decline', 'auto', 'clarify'):
            with self.subTest(intent=intent):
                self.assertFalse(rank(msg, ['我来值班可以吗？', '我答应你好吗？'], intent)['allowed'])
        self.assertEqual(
            rank(msg, ['几点开始？', '我没法去，你问问小李好吗？'], 'decline')['allowed'],
            ['我没法去，你问问小李好吗？'],
        )
        self.assertTrue(rank(msg, ['是要我来值班吗？'], 'clarify')['allowed'])

    def test_invalid_quote_types_raise_a_consistent_validation_error(self):
        for q in ([], {}, None, '不存在的引用', 1):
            raw = json.dumps(dict(action='reply', uncertain=False, quotes=[q], candidates=['收到']))
            with self.subTest(quote=q), self.assertRaises(ValueError):
                native.finish('资料发你了', '', None, raw, '{}')

    def test_clarification_action_only_displays_clarifications(self):
        raw = json.dumps(
            dict(
                action='clarify',
                uncertain=False,
                quotes=['资料'],
                candidates=['我答应你', '指的是哪一份？'],
            )
        )
        result = native.finish('资料发你了', '', None, raw, '{}')
        self.assertEqual(result['candidates'], ['指的是哪一份？'])
        self.assertTrue(result['uncertain'])

    def test_ineligible_draft_does_not_hide_valid_lookalike(self):
        choices = options('["不，可以","不可以"]')
        result = evaluate_choices('能帮我值班吗？', choices, 'decline', None, None, None)
        self.assertEqual(result['order'], [1])
        self.assertEqual(result['reply'], '不可以')

    def test_repeated_text_cannot_borrow_a_later_favored_strategy(self):
        drafts = [
            dict(text="收到", strategy="plain"),
            dict(text="看到了", strategy="direct"),
            dict(text="看到了", strategy="thanks"),
        ]
        result = evaluate_choices("文件已发", drafts, "auto", None, None, "thanks")
        self.assertEqual(result["order"], [0, 1])
        self.assertEqual(result["baseline"], 0)
        self.assertEqual(result["recommended"], 0)
        self.assertFalse(result["choices"][2]["eligible"])

    def test_approximate_deadline_is_not_a_firm_cutoff(self):
        for msg in ['大约下午三点得走', '预计15:30要走', '下午三点左右得走', '最晚到下午四点左右']:
            self.assertIsNone(inspect_context('我：' + msg)['deadline'], msg)
        self.assertEqual(inspect_context('我：下午三点得走')['deadline'], 900)

    def test_clock_does_not_absorb_following_quantities(self):
        self.assertEqual(inspect_context('八点三个人到')['facts'], ['对方：八点', '对方：三个'])
        self.assertEqual(inspect_context('八点十三分见')['facts'], ['对方：八点十三分'])
        self.assertNotIn('对方：二十份', inspect_context('一百二十份材料')['facts'])

    def test_unrelated_event_cannot_inherit_a_calculation(self):
        message = '会议九点，提前十分钟。\n电影几点？'
        self.assertIsNone(analyze(message).calc)
        self.assertFalse(rank(message, ['电影八点五十开始', '电影九点开始'])['reply'])
        self.assertTrue(rank(message, ['电影时间能再确认一下吗？'])['reply'])
        for question in ('几点到？', '最晚几点到？'):
            self.assertEqual(analyze('电影20:00开场，需提前二十分钟到，' + question).calc.value, 1180)

    def test_unspecified_period_is_not_a_confirmed_morning_or_evening(self):
        result = rank('会议九点开始', ['上午九点开始', '晚上九点开始', '九点开始'])
        self.assertEqual(result['allowed'], ['九点开始'])
        self.assertTrue(rank('会议九点开始', ['是晚上九点吗？'])['allowed'])


class SyntheticReviewMatrix(unittest.TestCase):
    """A style preference must not override a constraint, even if the draft ranks first."""

    def test_hard_constraints(self):
        shift = "甲：下午两点到四点能替我守门吗；我：三点半得走"
        request = "能替我值班吗？"
        cases = [
            (shift, "accept", 10, "我能顶到15:20", True),
            (shift, "accept", 10, "我能顶到15:21", False),
            (shift, "accept", 30, "我能顶到15:00", True),
            (shift, "accept", 30, "我能顶到15:01", False),
            (shift, "accept", 0, "我能顶到16:00吗？", False),
            ("周四带三杯茶", "accept", None, "周五带三杯茶", False),
            ("周四带三杯茶", "accept", None, "周四带四杯茶", False),
            ("晚上八点见", "accept", None, "20:00见", True),
            (request, "auto", None, "几点开始？我来值班", False),
            (request, "clarify", None, "几点开始？我来值班", False),
            (request, "decline", None, "具体几点？", False),
            (request, "wait", None, "没问题", False),
        ]
        for text, intent, minutes, draft, eligible in cases:
            with self.subTest(draft=draft, intent=intent):
                result = rank(text, [draft], intent, minutes, dict(brief=1, warm=1, formal=1))
                self.assertEqual(bool(result['allowed']), eligible)

    def test_contact_requests(self):
        for text, stop in [
            ("如果没急事就别再联系我", True),
            ("我不是不舒服但别再联系我", True),
            ("不要回复老师", False),
            ("别再联系经理", False),
            ("她说不要回复我", False),
            ("我开启了免打扰模式", False),
        ]:
            with self.subTest(text=text):
                self.assertEqual(inspect_context(text)['boundary'], stop)
                self.assertEqual(native.plan(text)['status'] == 'boundary', stop)

    def test_revised_times(self):
        proposal = "我：14:00见吗？；甲：推迟到15:00"
        for text, draft, eligible in [
            (proposal, "14:00见", False),
            (proposal + "左右", "14:00见", False),
            ("甲：早餐08:00；" + proposal + "左右", "14:00见", False),
            ("我：18:00得走；甲：预计15:00到", "15:00准时到", False),
            ("甲：例会14:00；甲：例会改至15:00", "14:00见", False),
            ("甲：例会14:00；甲：例会改到15:00", "14:00见", False),
            ("甲：晨会09:00；甲：晚会几点？", "晚会09:00", False),
            ("甲：晨会09:00；甲：晨会几点？", "晨会09:00", True),
        ]:
            with self.subTest(text=text):
                for pair in ([draft, "几点合适？"], ["几点合适？", draft]):
                    self.assertEqual(draft in rank(text, pair, 'accept')['allowed'], eligible)
