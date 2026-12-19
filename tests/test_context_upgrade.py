import unittest

from core.native_reply import plan
from core.recommend import rank
from core.reply_evidence import analyze


class EvidenceUpgradeTests(unittest.TestCase):
    def test_alias_and_update(self):
        for a, b in [('机动车年检', '验车'), ('返程航班', '回程航班'), ('答辩彩排', '答辩预演')]:
            message = f'林：{a}在周一，聚餐在周二；林：{b}改到周五；夏：{a}是哪天？'
            self.assertEqual(rank(message, ['周一', '周二', '周五'])['allowed'], ['周五'])
            self.assertEqual(analyze(message).target.turn, 2)

    def test_ambiguous_subject(self):
        for message in [
            '林：设备年检在周一，聚餐在周二；夏：验车在哪天？',
            '林：机动车年检在周一，聚餐在周二；夏：验车改到周三；夏：验车在哪天？',
            '林：验车在周一，聚餐在周二；林：改到周三；夏：验车在哪天？',
        ]:
            self.assertTrue(analyze(message).unclear)
            self.assertFalse(rank(message, ['周一', '周二', '周三'])['allowed'])

    def test_update_and_reopen(self):
        message = '林：班会在周一；林：改到周三；夏：班会是哪天？'
        self.assertEqual(rank(message, ['周一', '周三'])['allowed'], ['周三'])
        self.assertTrue(
            analyze('林：班会在周一；林：班会改到周三；林：班会改到周一；夏：班会是哪天？').target
        )

    def test_request_already_answered(self):
        self.assertEqual(
            plan('林：能帮我买杯咖啡吗？；我：买好了；林：谢谢你！')['status'], 'ready'
        )
        self.assertEqual(plan('林：能帮我买杯咖啡吗？；林：拿铁，谢谢你！')['status'], 'decision')
        self.assertEqual(plan('林：愿不愿意跟我去爬山？')['status'], 'decision')
