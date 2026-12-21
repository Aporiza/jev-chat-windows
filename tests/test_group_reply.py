"""Role-labelled synthetic chat only."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core import group_reply as group
from core.desktop_reply import assist
from core.native_reply import mobile_finish, mobile_plan


def incoming(who, text):
    return ('her', text, who)


def sent(text):
    return ('me', text, None)


def answer(quote, *choices):
    return json.dumps(
        dict(action='reply', uncertain=False, quotes=[quote], candidates=list(choices)),
        ensure_ascii=False,
    )


class GroupFocusTests(unittest.TestCase):
    def test_synthetic_group_cases_and_archived_pairs(self):
        from tools.group_checks import replay

        stats, errors = replay()
        self.assertEqual(errors, [])
        self.assertEqual(sum(row['cases'] for row in stats.values()), 600)
        paired = ('final', 'before', 'tie', 'split')
        self.assertEqual(sum(row[k] for row in stats.values() for k in paired), 240)

    def test_buried_question_and_interleaved_personal_deadline(self):
        rows = [
            incoming('夏', '@木木 展览几点开始？'),
            incoming('林', '你能帮我值班吗？'),
            sent('@林 我下午三点要走'),
            incoming('林', '好嘞'),
        ]
        focus = group.route(rows, '木木')
        self.assertEqual(focus.target, '夏')
        self.assertEqual(focus.rows, (incoming('夏', '展览几点开始？'),))
        self.assertFalse(group.route(rows + [sent('@夏 还没定')], '木木').target)

    def test_explicit_target_never_falls_back_to_wrong_sender(self):
        rows = [incoming('林', '@木木 你还在吗？'), incoming('夏', '@阿森 你呢？')]
        for selected in ('夏', '消失的人'):
            self.assertFalse(group.route(rows, '木木', selected).target)
        self.assertEqual(group.route(rows, '木木', '林').target, '林')
        self.assertFalse(group.route(rows, '木木', '林', keep=1).target)

    def test_unrelated_requests_stop_before_generation(self):
        for body in [
            '@所有人 明天签到',
            '@木木子 一起来吧？',
            '他说“@木木 去吗？”',
            '来信 user@example.com',
            '＠小林 你好',
            '小明说：@木木 你去不去',
            '@all 快来',
            '@木木 @阿森 帮忙吗？',
        ]:
            with self.subTest(body=body):
                self.assertFalse(group.route([incoming('林', body)], '木木').target)
        self.assertFalse(group.route([incoming('林', '@木木 你好')]).target)
        self.assertEqual(group.route([incoming('林', '＠木木\u2005收到没')], '木木').target, '林')
        self.assertEqual(group.route([incoming('林', '@我，吃什么')]).target, '林')

    def test_choose_one_and_close_only_that_question(self):
        rows = [incoming('林', '@木木 值班吗？'), incoming('夏', '@木木 一起去吗？')]
        focus = group.route(rows, '木木')
        self.assertIsNone(focus.target)
        self.assertEqual(set(focus.pending), {'夏', '林'})
        self.assertEqual(group.route(rows, '木木', '夏').target, '夏')
        self.assertEqual(group.route(rows + [sent('@夏 好的')], '木木').target, '林')
        self.assertFalse(group.route(rows + [sent('好的')], '木木').target)

    def test_manual_target_and_boundary(self):
        plain = [incoming('林', '电影好看吗？'), incoming('杜', '我已经到了')]
        self.assertFalse(group.route(plain, '木木').target)
        self.assertEqual(group.route(plain, '木木', '林').rows, (plain[0],))
        for text in ['不用回复了', '先别联系我', '不用回我了']:
            self.assertFalse(
                group.route(
                    [incoming('林', '@木木 收到吗'), incoming('林', text)], '木木', '林'
                ).target
            )
        self.assertFalse(
            group.route([incoming('林', '@木木 吃饭吗'), incoming(None, '等一下')], '木木').target
        )

    def test_desktop_sends_only_the_selected_thread_and_screens_mentions(self):
        rows = [incoming('林', '@木木 报告看过了吗？'), incoming('乙', '单独约好周三去体育馆')]
        conf = SimpleNamespace(
            relationship='朋友',
            context=8,
            style='',
            goal='',
            draft_provider='deepseek',
            draft_base_url='',
            llm_key='synthetic',
            draft_model='test',
            thinking=False,
        )
        with patch(
            'core.desktop_reply.chat', return_value=answer('报告', '@乙 没看', '我先看一下')
        ) as model:
            result = assist(rows, conf, nickname='木木')
            sent_data = json.loads(model.call_args.args[5][0])
        self.assertEqual(sent_data['reply_to'], '林')
        self.assertNotIn('木木', sent_data['chat'])
        self.assertNotIn('体育馆', sent_data['chat'])
        self.assertEqual(result['candidates'], ['我先看一下'])
        self.assertIn('林', result['native']['note'])
        with patch('core.desktop_reply.chat', side_effect=AssertionError('unexpected call')):
            self.assertEqual(assist(rows, conf, nickname='其他人')['status'], 'wait')

    def test_android_uses_labelled_rows_and_explicit_target(self):
        text = '林：@木木 看电影吗？\n夏：车票要改吗？'
        result = json.loads(mobile_plan(text, '', -1, '木木', ''))
        self.assertEqual(result['target'], '林')
        self.assertNotIn('车票', result['chat'])
        reply = json.loads(
            mobile_finish(
                result['chat'], '', -1, answer('电影', '@夏 去吗', '哪部电影呢？'), '{}', '林'
            )
        )
        self.assertNotIn('@夏 去吗', reply['candidates'])
        self.assertEqual(
            json.loads(mobile_plan('无发言人文本', '', -1, '木木', '林'))['status'], 'wait'
        )
        self.assertEqual(json.loads(mobile_plan(text, '', -1, '木木', '夏'))['target'], '夏')
        self.assertNotIn('target', json.loads(mobile_plan('晚上好', '', -1)))

    def test_followup_updates_are_answered_together(self):
        group_text = '小林：@小禾 周五几点见？\n小雨：我在门口\n小林：改成周六了'
        plan = json.loads(mobile_plan(group_text, 'clarify', -1, '小禾', ''))
        self.assertEqual(plan['chat'], '小林：周五几点见？\n小林：改成周六了')
        self.assertIn('合并回应', plan['prompt'])
        self.assertNotIn('合并回应', json.loads(mobile_plan('我：在吗\n小林：在的', '', -1))['prompt'])
        self.assertEqual(json.loads(mobile_plan('对方：能帮我值班吗？\n对方：是明天', '', -1))['status'], 'decision')

    def test_no_unanswered_revival_or_invented_bubble(self):
        rows = [incoming('林', '@木木 今晚几点？'), incoming('夏', '我到家啦')]
        self.assertIsNone(group.route(rows, '木木', fresh=1).target)
        self.assertFalse(group.route([incoming('林', '@木木')], '木木').target)
        self.assertFalse(group.route([incoming('林', '@木木 你先别回了')], '木木').target)
        self.assertNotIn(
            '新时间', str(group.route([rows[0], incoming('林', '@小雨 新时间是八点')], '木木').rows)
        )

    def test_updates_from_same_author_are_not_hidden(self):
        rows = [
            incoming('林', '@木木 会议原定三点'),
            incoming('林', '会议改到五点'),
            incoming('林', '几点开会？'),
        ]
        self.assertEqual(group.route(rows, '木木').rows[-1], rows[-1])

    def test_turning_to_another_member_cancels_stale_request(self):
        for request in ['@夏 改由你取吧', 'OK@夏 你来吧', '@所有人 已安排', '@木木 @小夏 你俩谁来']:
            msgs = [incoming('林', '@木木 你来取文件吗？'), incoming('林', request)]
            for manual in (None, '林'):
                self.assertFalse(group.route(msgs, '木木', manual).rows)

    def test_unaddressed_answer_never_revives_by_manual_selection(self):
        msgs = [incoming('林', '@木木 文件？'), incoming('夏', '@木木 车票？'), sent('都拿到了')]
        for target in ('林', '夏', None):
            self.assertFalse(group.route(msgs, '木木', target).rows)
        self.assertEqual(
            group.route(msgs + [incoming('夏', '@木木 几点到？')], '木木').target, '夏'
        )

    def test_suffixes_and_ambiguity(self):
        for t in ('别@木木 了', '不要再@我 了', '刚才小林说“@木木 在吗”', '小林说：@木木 在吗？'):
            self.assertIsNone(group.route([incoming('夏', t)], '木木').target)
        self.assertIsNone(
            group.route(
                [incoming('夏', '@木木 你在哪？'), sent('@夏 @冬 已到')], '木木', '夏'
            ).target
        )
        self.assertFalse(
            group.route(
                [incoming('夏', '@木木 哪站？'), incoming('夏', '不用了，已解决')], '木木'
            ).target
        )
