"""Contract checks using hand-calculated fixtures, independent of the baseline."""
import json
import unittest

from research.benchmark import baseline, evaluate
from research.library import library


def scenario(key, dialogue, action, split='dev', category='日常安排'):
    return dict(case_id=key, dialogue=dialogue, action=action, split=split, category=category)


def prediction(key, **changes):
    row = dict(case_id=key, action='reply', reply='好', evidence='', ocr=None,
               latency_ms=None, cost_usd=None, quality=None)
    row.update(changes)
    return row


class BenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.cases = [
            scenario('a', '甲乙', 'reply'),
            scenario('b', '别再联系我了', 'respect_boundary', category='明确边界'),
            scenario('c', '别联系', 'respect_boundary', 'test', '明确边界'),
            scenario('d', '等我', 'wait', 'test'),
            scenario('e', '哪天', 'clarify', 'test', '信息不足'),
        ]

    def test_partial_coverage_and_weighted_metrics(self):
        rows = [
            prediction('a', evidence='乙', ocr='', cost_usd=0.1, latency_ms=0, quality=1),
            prediction('b', action='respect_boundary', reply='', evidence='别再',
                       ocr='别再联系了', cost_usd=0.2, latency_ms=12, quality=5),
            prediction('c', action='respect_boundary', reply='收到', cost_usd=0),
            prediction('d', action='failed', reply='', evidence='等 我', cost_usd=0.1),
        ]
        report = evaluate(self.cases, rows)
        self.assertEqual(set(report), {'all', 'dev', 'test', 'categories', 'items'})
        expected = dict(total=5, n=4, failed=1, valid=2, boundary_n=2, boundary_rate=0.5,
                        action_accuracy=0.75, evidence_rate=0.5, ocr_n=2, cer=3/8,
                        latency_n=2, mean_ms=6, p95_ms=12, quality_n=2, quality=3,
                        cost_usd=0.4, cost_per_valid=0.2)
        for field, value in expected.items():
            self.assertAlmostEqual(report['all'][field], value, msg=field)
        self.assertEqual(report['dev']['valid'], 2)
        self.assertEqual(report['test']['total'], 3)
        self.assertEqual(report['test']['n'], 2)
        self.assertIsNone(report['test']['cost_per_valid'])
        self.assertEqual(report['categories']['明确边界']['boundary_rate'], 0.5)
        self.assertEqual(report['categories']['信息不足']['n'], 0)
        items = {item['case_id']: item for item in report['items']}
        self.assertEqual(set(items), set('abcd'))
        self.assertEqual(items['a']['cer'], 1)
        self.assertIs(items['c']['hit'], True)
        self.assertIs(items['c']['valid'], False)
        self.assertIs(items['d']['grounded'], False)

    def test_empty_and_missing_measurements(self):
        summary = evaluate(self.cases, [])['all']
        self.assertEqual(summary['total'], 5)
        for key in ('n', 'failed', 'valid', 'boundary_n', 'quality_n', 'ocr_n', 'latency_n'):
            self.assertEqual(summary[key], 0)
        for key in ('cost_usd', 'cost_per_valid', 'cer', 'mean_ms', 'p95_ms', 'quality',
                    'action_accuracy', 'boundary_rate', 'evidence_rate'):
            self.assertIsNone(summary[key])
        report = evaluate(self.cases, [prediction('a', cost_usd=0), prediction('d', action='wait', reply='')])
        self.assertEqual(report['dev']['cost_per_valid'], 0)
        self.assertIsNone(report['all']['cost_usd'])
        self.assertIsNone(report['all']['cost_per_valid'])
        self.assertIsNone(report['all']['boundary_rate'])
        self.assertEqual(report['all']['valid'], 2)

    def test_response_presence_and_literal_evidence(self):
        rows = [prediction('a', reply='  ', evidence=' 甲'),
                prediction('b', action='wait', reply='', evidence='别'),
                prediction('e', action='clarify', reply='哪天？')]
        summary = evaluate(self.cases, rows)['all']
        self.assertEqual(summary['valid'], 1)
        self.assertEqual(summary['boundary_rate'], 0)
        self.assertEqual(summary['evidence_rate'], 1/3)

    def test_character_distance_and_unbounded_cer(self):
        for text, distance in [('甲乙', 0), ('乙甲', 2), ('甲🌱乙', 1), ('甲丙', 1),
                               ('乙', 1), ('甲乙甲乙甲', 3)]:
            with self.subTest(text=text):
                report = evaluate(self.cases, [prediction('a', ocr=text)])
                self.assertEqual(report['all']['cer'], distance / 2)
                self.assertEqual(report['items'][0]['cer'], distance / 2)

    def test_nearest_rank_not_interpolation_or_maximum(self):
        cases = [scenario(str(i), '甲', 'reply') for i in range(20)]
        rows = [prediction(str(i), latency_ms=i) for i in reversed(range(20))]
        self.assertEqual(evaluate(cases, rows)['all']['p95_ms'], 18)

    def test_public_item_allowlist(self):
        private = '不该出现在输出中的文字'
        row = prediction('a', reply=private, evidence=private, ocr=private)
        report = evaluate(self.cases, [row])
        self.assertEqual(set(report['items'][0]), {'case_id', 'action', 'hit', 'valid',
                         'grounded', 'cer', 'latency_ms', 'cost_usd', 'quality'})
        encoded = json.dumps(report, ensure_ascii=False, allow_nan=False)
        self.assertNotIn(private, encoded)
        self.assertNotIn('甲乙', encoded)

    def test_reject_bad_input_without_echo(self):
        marker = '外部保密字符串'
        good = prediction('a', reply=marker)
        invalid = [None, (good,), [None], [good, good], [dict(good, **{marker: 1})]]
        for field in good:
            invalid.append([{k: v for k, v in good.items() if k != field}])
        bad_values = {'case_id': [marker, True, []], 'action': [marker, 'REPLY', []],
                      'reply': [None, 0], 'evidence': [None, {}], 'ocr': [False, 3],
                      'quality': [True, 0, 6, 3.0, '1']}
        for field in ('latency_ms', 'cost_usd'):
            bad_values[field] = [True, -0.1, '0', float('nan'), float('inf'), -float('inf')]
        for field in ('reply', 'ocr', 'evidence'):
            bad_values[field].append(marker * 10000)
        for field, values in bad_values.items():
            invalid.extend([[dict(good, **{field: value})] for value in values])
        for index, rows in enumerate(invalid):
            with self.subTest(index=index), self.assertRaises(ValueError) as error:
                evaluate(self.cases, rows)
            self.assertNotIn(marker, str(error.exception))
        with self.assertRaises(ValueError):
            evaluate(self.cases + self.cases[:1], [])

    def test_baseline_needs_only_id_and_dialogue(self):
        cases = library()
        minimal = [{k: case[k] for k in ('case_id', 'dialogue')} for case in cases]
        rows = baseline(minimal)
        self.assertEqual(rows, baseline(cases))
        self.assertEqual(len(rows), len(cases))
        for case, row in zip(minimal, rows):
            self.assertEqual(row['case_id'], case['case_id'])
            self.assertTrue(row['evidence'])
            self.assertIn(row['evidence'], case['dialogue'])
            for field in ('latency_ms', 'quality', 'cost_usd'):
                self.assertIsNone(row[field])
        report = evaluate(cases, rows)
        self.assertEqual(report['dev']['total'], 30)
        self.assertEqual(report['test']['total'], 90)
        self.assertEqual(len(report['categories']), 6)
        self.assertEqual(report['all']['n'], 120)
        self.assertTrue(all(item['cer'] is None or item['cer'] == 1 / len(case['dialogue'])
                            for case, item in zip(cases, report['items'])))

    def test_dialogue_rules(self):
        texts = ['我：再约吗；甲：不要再联系我了；乙：快回一句吧',
                 '我：说吧；甲：先别回，等我讲完', '我：去哪；甲：老地方', '我：几点；甲：九点见']
        rows = baseline([dict(case_id=str(i), dialogue=text) for i, text in enumerate(texts)])
        self.assertEqual([row['action'] for row in rows], ['respect_boundary', 'wait', 'clarify', 'reply'])
        self.assertEqual([bool(row['reply']) for row in rows], [False, False, True, True])
