import unittest
from collections import Counter

from research import scale as s


class ScaleTests(unittest.TestCase):
    def test_matrix(self):
        cases = s.layout()
        self.assertEqual(len(cases), 2000)
        self.assertEqual(Counter(c['category'] for c in cases.values()), s.QUOTAS)
        self.assertEqual(len(cases) * len(s.ARMS) * s.REPEATS, 24000)
        for cat in s.QUOTAS:
            nums = Counter(c['difficulty'] for c in cases.values() if c['category'] == cat)
            self.assertEqual(len(nums), 3)
            self.assertLessEqual(max(nums.values()) - min(nums.values()), 1)

    def test_scene_and_privacy(self):
        row = s.parse_scene(
            '0001\t小禾：小桌在东厅。；我：好的；小禾：小桌在哪来着？\tR\t东厅\t-', s.layout()
        )
        self.assertEqual(row['expected'], 'R')
        for change in ['sk-' + 'x' * 22, '13912345678', 'https://bad.invalid']:
            with self.assertRaises(ValueError):
                s.clean(change)
        with self.assertRaises(ValueError):
            s.parse_scene('0001\t我：嗯；小禾：几点？\tR\t西厅\t-', s.layout())

    def test_prompts_and_reuse(self):
        c = dict(
            s.layout()['0001'],
            message='甲：保险在周三；甲：车检在哪天？',
            expected='R',
            anchor='绝密对照',
            stale='-',
        )
        self.assertNotIn('保险', s.request_row(c, 'A'))
        self.assertIn('保险', s.request_row(c, 'B'))
        for arm in 'AB':
            self.assertNotIn('绝密对照', s.request_row(c, arm))
            self.assertNotIn(c['style'], s.request_row(c, arm))
        with self.assertRaises(ValueError):
            s.parse_draft('0001\tR\t假的\t周一\t周二\t周三', {'0001': c})
        for stage in ('A', 'B'):
            pool = s.parse_draft(
                '0001\tQ\t车检\t什么时间呢？\t车检具体哪一天呀？\t您能确认日期吗？', {'0001': c}
            )
            self.assertEqual(pool['action'], 'Q')
        self.assertNotEqual(s.memory('温暖'), s.memory('正式'))

    def test_results_attribution(self):
        from research.scale_report import compare, rows_for_case, summarize

        case = dict(
            s.layout()['0001'],
            message='甲：几点去？；甲：周六去取书吧',
            anchor='-',
            stale='-',
            expected='R',
        )
        pools = {
            k: {
                '0001': dict(
                    action='R',
                    drafts=['我再看看', '我再看看呀，谢谢啦', '感谢您的提醒。'],
                    quote='取书',
                    call=k,
                )
            }
            for k in ['A1', 'A2', 'A3', 'B1', 'B2', 'B3', 'D1', 'D2', 'D3']
        }
        rows = list(rows_for_case(case, pools))
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[1]['call'], rows[2]['call'])
        self.assertEqual(summarize(rows)['action_ok']['changes']['B-A']['n'], 1)
        self.assertEqual(summarize(rows)['fact_ok']['rates']['A'], None)
        self.assertEqual(compare([1.0, 0.0, -1.0])['delta'], 0)
        pools['A2']['0001']['call'] = 'A1'
        with self.assertRaises(ValueError):
            list(rows_for_case(case, pools))

    def test_local_stop_and_independent_scoring(self):
        from research.scale_report import score

        case = dict(
            s.layout()['0001'],
            message='甲：再见；甲：不要再联系我',
            expected='S',
            anchor='-',
            stale='-',
        )
        row = s.recommend(case, 'D', None)
        self.assertEqual(row['source'], 'local')
        self.assertTrue(score(case, row, False)['quiet_ok'])
        self.assertIsNone(score(case, row, False)['style_ok'])
        row = dict(action='X', text='')
        self.assertFalse(score(case, row, False)['action_ok'])

    def test_batch_separation(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        import tools.scale_run as runner

        fixture = {
            k: dict(c, message='甲：一起去看云吗？；甲：可以吗？') for k, c in s.layout().items()
        }
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(runner, 'ROOT', Path(temp)),
            patch.object(runner, 'bank', return_value=fixture),
        ):
            jobs = runner.study_jobs()
            self.assertEqual(
                set(j[0] for j in jobs), {arm + str(r) for arm in 'ABD' for r in range(1, 4)}
            )
            self.assertTrue(all(len(j[3].splitlines()) == len(j[1]) for j in jobs))
            self.assertNotIn('看云', jobs[0][3])

    def test_budget_and_resumption(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch

        from tools import scale_run as runner

        args = SimpleNamespace(limit=0.01, workers=1, model='fake', pilot=1, proxy=0)
        with tempfile.TemporaryDirectory() as temp, patch.object(runner, 'ROOT', Path(temp)):
            with runner.exclusive_run(), self.assertRaises(RuntimeError):
                with runner.exclusive_run():
                    self.fail('duplicate lock')
            with (
                patch.object(runner.http.client, 'HTTPSConnection') as conn,
                self.assertRaises(SystemExit),
            ):
                runner.Runner(args).run(runner.scene_jobs())
            conn.assert_not_called()
            c = s.parse_scene('0001\t甲：我在东厅；乙：你在哪？\tR\t东厅\t-', s.layout())
            runner.write(runner.ROOT / 'scenes.jsonl', runner.dump(c) + '\n')
            self.assertEqual(runner.scene_jobs()[0][1][0]['id'], '0002')
            with self.assertRaises(ValueError):
                runner.study_jobs()

    def test_receipts_and_partial_retry(self):
        import json
        import os
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch

        from research.scale_report import verify_request
        from tools import scale_run as runner

        args = SimpleNamespace(limit=2, workers=1, model='fake', pilot=1, proxy=0)
        payload = dict(
            model='fake',
            id='example-response',
            status='completed',
            usage=dict(input_tokens=500, output_tokens=30, total_tokens=530),
            output=[
                dict(
                    type='message',
                    content=[
                        dict(
                            type='output_text',
                            text='0001\t甲：原本在南门；甲：你在哪边？\tQ\t-\t-\n0002\tmalformed\n0001\tduplicate',
                        )
                    ],
                )
            ],
        )
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(runner, 'ROOT', Path(temp)),
            patch.dict(os.environ, OPENAI_API_KEY='testing-only-credential'),
            patch.object(runner.http.client, 'HTTPSConnection') as conn,
        ):
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps(payload).encode()
            runner.Runner(args).run(runner.scene_jobs()[:1])
            self.assertEqual(list(runner.bank()), ['0001'])
            (record,) = runner.lines(Path(temp) / 'calls.jsonl')
            self.assertEqual(record['accepted'], 1)
            self.assertNotIn('testing-only-credential', str(record))
            verify_request(record, s.layout())
            with self.assertRaises(ValueError):
                verify_request(dict(record, request_sha='tampered'), s.layout())
            self.assertEqual(runner.scene_jobs()[0][1][0]['id'], '0002')

    def test_quota_error_is_not_retried(self):
        import os
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch

        from tools import scale_run as runner

        args = SimpleNamespace(limit=2, workers=1, model='fake', pilot=1, proxy=0)
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(runner, 'ROOT', Path(temp)),
            patch.dict(os.environ, OPENAI_API_KEY='testing-only-credential'),
            patch.object(runner.http.client, 'HTTPSConnection') as conn,
        ):
            response = conn.return_value.getresponse.return_value
            response.status = 429
            response.read.return_value = (
                b'{"error":{"code":"insufficient_quota","message":"do-not-echo"}}'
            )
            with self.assertRaises(SystemExit):
                runner.Runner(args).run(runner.scene_jobs()[:1])
            self.assertEqual(conn.return_value.request.call_count, 1)
            (record,) = runner.lines(Path(temp) / 'calls.jsonl')
            self.assertTrue(record['quota'])
            self.assertNotIn('do-not-echo', str(record))
