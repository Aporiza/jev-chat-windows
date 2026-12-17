import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from tools.evaluate_mobile import evaluate


def lines(rows):
    return [json.dumps(row) + '\n' for row in rows]


class MobileTest(unittest.TestCase):
    def setUp(self):
        self.rows = []
        self.base = dict(schema='mobile-v1', platform='android', session=str(uuid4()),
                         trial='', case_id='', synthetic=False, condition='C', generation_id=4)
        self.add('session_start', 0)

    def add(self, event, ms, **extra):
        if event == 'session_end':
            self.base.update(trial='', case_id='', synthetic=False)
        self.rows.append(dict(self.base, event=event, elapsed_ms=ms,
                              sequence=len(self.rows) + 1, **extra))

    def begin(self, ms, condition='C', case='SYN-0001'):
        self.base.update(condition=condition, trial=str(uuid4()), case_id=case,
                         synthetic=case.startswith('SYN-'), generation_id=0)
        self.add('trial_start', ms)

    def end(self, ms, result):
        if result != 'aborted':
            self.add('outcome', ms, outcome=result)
        self.add('trial_end', ms, outcome=result)

    def generate(self, result='ok'):
        self.base.update(generation_id=7)
        self.add('generate_start', 11)
        self.add('generate_' + result, 12)

    def test_denominators(self):
        self.begin(1, 'A')
        self.add('manual_edit', 2)
        self.end(3, 'failure')
        self.begin(4, 'B')
        self.end(6, 'unknown')
        self.begin(10)
        self.generate()
        self.add('copy', 13, candidate_index=2)
        self.add('copy', 14, candidate_index=0)
        self.add('correct', 15)
        self.end(20, 'success')
        for start, duration, result in [(20, 20, 'failure'), (40, 30, 'unknown'), (70, 40, 'aborted')]:
            self.begin(start)
            self.end(start + duration, result)
        self.begin(110)
        self.add('manual_edit', 120)
        report = evaluate(lines(self.rows))
        self.assertIs(report['synthetic'], True)
        self.assertEqual(report['qc']['unclosed_sessions'], 1)
        self.assertEqual(report['qc']['unclosed_trials'], 1)
        groups = report['conditions']
        self.assertEqual(groups['A']['success_rate_observed']['value'], 0)
        self.assertIsNone(groups['B']['success_rate_observed']['value'])
        c = groups['C']
        for name, num, den in [('success_rate_observed', 1, 2),
                               ('success_rate_all_started_lower_bound', 1, 5),
                               ('modifications_per_started', 2, 5)]:
            self.assertEqual(c[name], dict(numerator=num, denominator=den, value=num / den))
        for key, mean, n in [('completion_ms', 20, 3), ('duration_ms_all_ended', 25, 4)]:
            self.assertEqual((c[key]['mean'], c[key]['n']), (mean, n))
        self.assertEqual([c[k] for k in ('unknown', 'aborted', 'correct', 'manual_edit', 'copy')],
                         [1, 1, 1, 1, 2])

    def test_prefixes(self):
        report = evaluate(lines(self.rows))
        self.assertIsNone(report['synthetic'])
        a = report['conditions']['A']
        for key in ('success_rate_observed', 'success_rate_all_started_lower_bound',
                    'modifications_per_started'):
            self.assertIsNone(a[key]['value'])
        self.begin(10, 'B', 'CASE-0123')
        self.generate('obsolete')
        self.assertIs(evaluate(lines(self.rows[:-1]))['synthetic'], False)
        self.add('outcome', 20, outcome='success')
        b = evaluate(lines(self.rows))['conditions']['B']
        self.assertEqual(b['success_rate_observed']['value'], 1)
        self.assertIsNone(b['duration_ms_all_ended']['mean'])
        self.assertIsNone(b['completion_ms']['mean'])

    def test_documented_example(self):
        path = Path(__file__).parent / 'fixtures' / 'synthetic-mobile.jsonl'
        with path.open(encoding='utf-8') as stream:
            report = evaluate(stream)
        self.assertTrue(report['synthetic'])
        self.assertEqual(report['qc'], dict(unclosed_sessions=0, unclosed_trials=0))
        a, b, c = (report['conditions'][key] for key in 'ABC')
        self.assertEqual([g['completion_ms']['mean'] for g in (a, b, c)], [8000, 7000, 9000])
        self.assertEqual(b['copy'], 1)
        self.assertEqual(b['success_rate_observed']['value'], 0)
        self.assertEqual(c['duration_ms_all_ended']['mean'], 5800)
        self.assertEqual(c['success_rate_observed']['value'], 1)
        self.assertEqual(c['success_rate_all_started_lower_bound']['value'], .5)
        self.assertEqual(c['modifications_per_started']['value'], .5)

    def test_end_events_match_android_writer(self):
        self.begin(10)
        self.generate()
        self.end(20, 'success')
        self.add('session_end', 30)
        self.invalid_changes(-2, elapsed_ms=25)
        self.invalid_changes(-1, generation_id=0)

    def invalid_changes(self, index, **changes):
        for key, value in changes.items():
            with self.subTest(key=key, index=index), self.assertRaises(ValueError):
                rows = self.rows.copy()
                rows[index] = dict(rows[index], **{key: value})
                evaluate(lines(rows))

    def test_strict_rows_and_order(self):
        self.begin(10)
        self.add('manual_edit', 11)
        self.end(12, 'failure')
        self.add('session_end', 13)
        self.invalid_changes(0, sequence=True, elapsed_ms=1, case_id='SYN-0001', synthetic=True,
                             trial=str(uuid4()), session='private', event='session_end')
        self.invalid_changes(1, condition='D', trial='x', synthetic=1, generation_id=1,
                             case_id='SYN-１２３４', event='manual_edit')
        self.invalid_changes(2, schema=2, platform='windows', extra=None, trial=str(uuid4()),
                             session=str(uuid4()), condition='A', case_id='SYN-0002', sequence=4,
                             event='trial_start', generation_id=False, elapsed_ms=9, outcome=None)
        self.invalid_changes(3, outcome='aborted', event='bogus', sequence=4.0)
        self.invalid_changes(4, outcome='success', event='outcome')
        self.invalid_changes(5, generation_id=-1, candidate_index=0)
        for key in self.rows[4]:
            rows = self.rows.copy()
            rows[4] = self.rows[4].copy()
            del rows[4][key]
            with self.assertRaises(ValueError):
                evaluate(lines(rows))
        self.begin(14)
        with self.assertRaises(ValueError):
            evaluate(lines(self.rows))

    def test_mixed_or_reused_trial(self):
        self.begin(1)
        self.end(2, 'aborted')
        self.begin(3)
        self.invalid_changes(3, trial=self.rows[1]['trial'])
        self.rows[-1].update(case_id='CASE-0001', synthetic=False)
        with self.assertRaises(ValueError):
            evaluate(lines(self.rows))

    def test_generation_ownership(self):
        self.begin(10)
        self.generate()
        self.add('copy', 13, candidate_index=1)
        self.invalid_changes(2, generation_id=0, event='generate_ok')
        self.invalid_changes(3, generation_id=8, event='generate_failed')
        self.invalid_changes(4, generation_id=6, candidate_index=True)
        for index in (-1, 3, 0.0):
            self.invalid_changes(4, candidate_index=index)
        self.add('correct', 14)
        self.add('copy', 15, candidate_index=0)
        with self.assertRaises(ValueError):
            evaluate(lines(self.rows))
        for condition, length in [('A', 3), ('B', 6)]:
            with self.assertRaises(ValueError):
                evaluate(lines([dict(r, condition=condition) for r in self.rows[:length]]))

    def test_cli_privacy(self):
        self.begin(10)
        self.generate('failed')
        self.end(15, 'aborted')
        self.add('session_end', 15)
        text = ''.join(lines(self.rows))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'PRIVATE'
            def run():
                return subprocess.run([sys.executable, '-m', 'tools.evaluate_mobile', '--input', str(path)],
                                      capture_output=True, text=True)
            path.write_text(text, encoding='utf-8')
            result = run()
            self.assertEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout)['qc']['unclosed_sessions'], 0)
            for token in ('SYN-0001', self.base['session'], self.rows[1]['trial'], 'adoption', 'latency'):
                self.assertNotIn(token, result.stdout + result.stderr)
            path.unlink()
            for bad in (None, '', text + '\n', text + '{PRIVATE', text.replace('{', '{"PRIVATE":1,', 1),
                        text.replace('{', '{"sequence":1,', 1),
                        text.replace('"elapsed_ms": 0', '"elapsed_ms": NaN', 1)):
                if bad is not None:
                    path.write_text(bad, encoding='utf-8')
                result = run()
                self.assertEqual((result.returncode, result.stdout), (2, ''))
                self.assertNotIn('PRIVATE', result.stderr)
                self.assertNotIn('Traceback', result.stderr)
