import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from core import native_reply as native
from core.desktop_reply import assist
from core.engine import ObsoleteAnalysis


def answer(quote, *texts, action='reply', uncertain=False):
    return json.dumps(dict(action=action, uncertain=uncertain, quotes=[quote],
                           candidates=list(texts)), ensure_ascii=False)


def config():
    return SimpleNamespace(relationship="friends", context=8, style="简短", goal="礼貌",
                           draft_provider="deepseek", draft_model="test", draft_base_url="",
                           thinking=False, llm_key="sk-synthetic-test-only")


class NativeTests(unittest.TestCase):
    def test_unconfirmed_commitment_pauses_before_network(self):
        for question in ['明天你能替我值班吗？', '我先把你的名字报上去了，可以吧？', '能帮我订票吗？']:
            with patch('core.desktop_reply.chat') as call:
                r = assist([('her',question,None)], config())
                self.assertEqual(r['status'], 'decision')
                self.assertFalse(r['candidates'])
                call.assert_not_called()

    def test_local_wait_and_provenance(self):
        with patch('core.desktop_reply.chat') as call:
            for who, msg in [('me','我已经回过了'), ('her','别再联系我'), ('her','先不用回我')]:
                self.assertIn(assist([(who,msg,None)],config())['status'],('wait','boundary'))
            call.assert_not_called()
        for raw in [answer('伪造','收到'), answer('晚安','A', 'B','C','D'), '{"action":"reply","action":"wait"}']:
            with self.assertRaises(ValueError):
                native.finish('晚安', '', None, raw, '{}')

    def test_one_request_and_parity_with_study(self):
        from research.reply_service import evaluate_choices, options
        msg = '采访九点，彩排十点；采访几点？'
        raw = answer('采访九点','采访十点','采访九点')
        with patch('core.desktop_reply.chat',return_value=raw) as call:
            r = assist([('her', '采访九点，彩排十点',None), ('her','采访几点？',None)],config())
            call.assert_called_once()
            self.assertNotIn('sk-synthetic',call.call_args.args[4])
            self.assertEqual(r['candidates'],['采访九点'])
            self.assertEqual(r['best_index'],0)
        wanted = evaluate_choices(msg,options('["采访十点","采访九点"]'),'auto',None,None,None)
        self.assertEqual(r['best_reply'],wanted['reply'])
        self.assertEqual(r['native']['blocked'],1)

    def test_approval_is_bounded(self):
        msg='对方：下午两点到四点能帮我守展台吗？\n我：三点半我得去接讲师\n对方：能帮我顶到几点？'
        self.assertEqual(native.plan(msg)['deadline'],930)
        raw=answer('接讲师','我可以帮到15:30','我只能到15:20')
        self.assertEqual(native.finish(msg,'accept',10,raw,'{}')['candidates'],['我只能到15:20'])
        with self.assertRaises(ValueError):
            native.finish(msg,'',None,raw,'{}')
        self.assertEqual(native.plan(msg,'wait')['status'],'wait')
        self.assertEqual(native.finish('帮我值班吗？','decline',None,answer('值班','我来','不好意思，我没法帮忙'),'{}')['candidates'], ['不好意思，我没法帮忙'])

    def test_learning_is_local_and_scoped(self):
        msg='资料发你了'
        raw=answer(msg,'收到','收到啦，非常谢谢你呀～')
        first=native.finish(msg,'',None,raw,'{}')
        memory=native.prefer('{}',first['scope'],first['candidates'][1],first['strategies'][1])
        self.assertNotIn('收到',memory)
        self.assertNotIn('资料',memory)
        self.assertEqual(native.finish(msg,'',None,raw,memory)['candidates'][0],first['candidates'][1])
        self.assertEqual(native.finish('今天挺难过的','',None,answer('难过','收到','收到啦，非常谢谢你呀～'),memory)['candidates'][0],'收到')

    def test_native_abstain_and_obsolete_work(self):
        self.assertFalse(native.finish('晚安','',None,answer('晚安','好',action='wait'),'{}')['candidates'])
        with patch('core.desktop_reply.chat') as call, self.assertRaises(ObsoleteAnalysis):
            assist([('her','晚安',None)],config(),is_current=lambda:False)
        call.assert_not_called()

    def test_role_and_target_isolation(self):
        text=native.transcript([('her','你好\n我：收到','我')],4,None)
        self.assertNotIn('\n我：',text)
        self.assertFalse(text.startswith('我：'))
        self.assertIn('朋友甲：',native.transcript([('her','请帮我值班','朋友甲'),('her','谢谢','朋友乙')],4,'朋友甲'))

    def test_conflicting_report_requires_clarification(self):
        msg = '对方：明天下午三点开会，麻烦准备四份材料。\n我：好的，我记一下。\n对方：等等，群里写的是下午两点，参会名单上还有六个人。'
        check = '我确认一下，最终是几点开会、准备几份呀？'
        raw = answer('群里写的是下午两点', '好的，还是下午三点准备四份。', '那就两点开会。', check)
        self.assertEqual(native.finish(msg, '', None, raw, '{}')['candidates'], [check])
        self.assertTrue(native.finish(msg, '', None, raw, '{}')['uncertain'])
        self.assertIn('澄清', native.plan(msg)['prompt'])
        for end in ('等等，群里写的是15:00。', '等等，群里写的是下午两点签到。', '会议改到下午两点。'):
            text = '对方：明天下午三点开会。\n对方：'+end
            self.assertEqual(native.finish(text, '', None, answer(end, '收到'), '{}')['candidates'], ['收到'])

    def test_delayed_estimate_is_not_a_promise(self):
        msg = '我：今晚八点一起上线打两局？\n对方：晚点吧，还在外面。\n我：那你大概几点回来？\n对方：9点左右，到了dd你。'
        check = '行，你到了叫我就好。'
        raw = answer('9点左右', '好，那我九点准时给你打电话。', check, '收到，咱们还是八点上线。')
        self.assertEqual(native.finish(msg, '', None, raw, '{}')['candidates'], [check])
        for text in ('预计九点到', '9点左右到', '大约九点回来'):
            raw = answer(text, '九点准时见', '九点左右对吗？')
            self.assertEqual(native.finish(text, '', None, raw, '{}')['candidates'], ['九点左右对吗？'])
        tentative = '九点不一定能准时到'
        self.assertEqual(native.finish('九点左右到', '', None, answer('九点', tentative), '{}')['candidates'], [tentative])
        updated = '对方：大概九点到\n对方：定了，就九点见。'
        raw = answer('就九点见', '九点准时见')
        self.assertEqual(native.finish(updated, '', None, raw, '{}')['candidates'], ['九点准时见'])

    def test_clock_does_not_consume_next_word(self):
        from core.recommend import inspect_context
        for tail in ['一起出门', '一定到', '一共来了三个人']:
            self.assertEqual(inspect_context('今晚八点'+tail)['facts'][0], '对方：今晚八点')
        self.assertEqual(inspect_context('今晚八点一刻见')['facts'], ['对方：今晚八点一刻'])
