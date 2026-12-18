"""Behavioral checks use different messages than the model-generated evaluation set."""
import unittest

from core.recommend import learn, rank
from research.reply_service import run


def request(message, **extra):
    return run(dict(mode='assist', provider='deepseek', model='mock', message=message, **extra),
               '', browser=True)


def prompt(message, **extra):
    return request(message, **extra)['request']['messages'][0]['content']


class DialogueTests(unittest.TestCase):
    def test_reply_goal_precedes_style_and_strategy(self):
        cases = [
            ('早上好', '你才刚起吗', '早上好，睡得好吗'),
            ('这附近有什么好吃的', '推荐你去老店吧', '你现在在哪个区？'),
            ('QZ', '你说的是张三吗', '没太懂，能给点提示吗'),
            ('唉，好难受', '你肯定又生病了', '听着就不好受，抱抱'),
            ('zzk', '你能把事情再详细说明一下吗？', 'zzk 是什么意思呀？'),
            ('hello', '请问发生了什么事？', '你好呀！'),
            ('谢谢你呀', '还有什么想问的吗？', '不用谢～'),
            ('早安！', '你才起床吗？', '早上好！'),
            ('知道了', '你确定弄明白了吗？', '好～'),
            ('明天去哪儿逛比较好', '你想去哪呀？', '要不去逛博物馆？'),
            ('晚饭吃什么', '你比较想吃什么？', '番茄面怎么样？'),
            ('今天好难过', '你是不是做错事了？', '抱抱你，想聊聊吗？'),
        ]
        for message, weak, good in cases:
            with self.subTest(message=message):
                self.assertEqual(rank(message, [weak, good], preferred=[weak],
                                      prefs=dict(warm=1, brief=-1, formal=1))['reply'], good)

    def test_no_automatic_expansion_and_no_extra_calls(self):
        self.assertIn('缩写', prompt('wkz'))
        self.assertNotIn('wkz', prompt('wkz'))
        self.assertNotIn('缩写', prompt('我：这里的 WKZ 指文控组；小周：WKZ'))
        self.assertNotIn('缩写', prompt('thanks'))
        self.assertIn('具体建议', prompt('晚饭吃啥'))
        self.assertIn('大致区域', prompt('附近有啥好吃的'))
        self.assertNotIn('大致区域', prompt('我：在杭州东站；同学：附近有啥好吃的'))
        self.assertNotIn('缩写', prompt('test'))
        self.assertNotIn('具体建议', prompt('你昨天吃什么了？'))
        self.assertNotIn('具体建议', prompt('感冒了吃什么药好？'))
        self.assertNotIn('共情', prompt('小李：好难过；我：抱抱你；小李：晚安'))
        self.assertNotIn('共情', prompt('我不难过'))
        self.assertIn('共情', prompt('最近有点烦'))
        self.assertNotIn('具体建议', prompt('晚饭吃啥', intent='clarify'))
        self.assertIn('decision', request('周末一起去哪玩好吗？'))
        self.assertFalse(request('别再联系我；zdp')['called'])

    def test_conservative_ranking_and_legacy_baseline(self):
        pair=['晚安，好梦', '你明天几点起来呀？']
        self.assertEqual(rank('晚安', pair, verify=False)['reply'], pair[1])
        self.assertEqual(rank('晚安', pair)['reply'], pair[0])
        self.assertEqual(rank('晚安', pair, 'clarify')['reply'], pair[1])
        self.assertEqual(rank('晚安', pair, 'wait')['reply'], '')
        self.assertEqual(rank('老地方', ['行', '老地方指哪里？'])['reply'], '老地方指哪里？')
        self.assertEqual(rank('能帮我拿一下吗', ['好的', '拿什么？'])['allowed'], ['拿什么？'])
        self.assertEqual(rank('zzk', ['ZZK 就是咱周考。'])['reply'], '')
        self.assertEqual(rank('晚上喝什么好', ['我已经替你下单了。'])['reply'], '')
        self.assertEqual(rank('晚安', ['明早八点我叫你', '晚安呀'])['reply'], '晚安呀')
        self.assertEqual(rank('周末去哪玩', ['别去了吧', '去看展怎么样？'])['reply'], '去看展怎么样？')
        self.assertEqual(rank('朋友：晚安', ['晚安呀'])['allowed'], ['晚安呀'])

    def test_feedback_on_content_does_not_teach_style(self):
        prefs=dict(brief=0, warm=0, formal=0)
        for tag in ('过度追问','缺少建议'):
            self.assertEqual(learn(prefs, dict(brief=1,warm=.5,formal=-.5), 1, [tag]), prefs)

class ReplayTests(unittest.TestCase):
    def test_disjoint_replay_sets_and_permutation_counts(self):
        from tools.dialogue_checks import replay
        seen = set()
        for split, size in [('dev', 16), ('challenge', 12), ('holdout', 16)]:
            report = replay(split)
            self.assertEqual(report['messages'], size)
            for row in report['rows']:
                self.assertNotIn(row['message'], seen)
                seen.add(row['message'])
                for method in ['baseline','current']:
                    self.assertLessEqual(row[method]['matches'] + row[method]['abstained'], 6)
            self.assertGreater(report['current']['matches'], report['baseline']['matches'])
