import unittest
from research.inference import paired, scores, holm


class StatisticsTest(unittest.TestCase):
    def test_paired_sign_flips(self):
        self.assertIsNone(paired([])['delta'])
        self.assertIsNone(paired([1])['p'])
        self.assertEqual(paired([0,0])['p'],1)
        self.assertEqual(paired([1]*6)['p'],2/64)
        self.assertEqual(paired([1]*6)['ci'],[1,1])
        self.assertEqual(paired([1,-1])['delta'],0)
        self.assertEqual(paired(range(20)),paired(range(20)))
        self.assertEqual(holm([.04,.01,.03,None]),[.06,.03,.06,None])

    def test_questionnaires(self):
        self.assertEqual(scores([5,1]*5,[0,10,20,30,40,50]),(100,25))
        self.assertEqual(scores([1,5]*5,[None]*6),(0,None))
        self.assertEqual(scores([None]*10,[50]*6),(None,50))
        for bad in (True,0,6,2.4):
            with self.assertRaises(ValueError):
                scores([bad]*10,[50]*6)
        with self.assertRaises(ValueError):
            scores([1]*10,[float('nan')]*6)
