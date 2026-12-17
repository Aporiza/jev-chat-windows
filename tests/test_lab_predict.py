"""Offline CLI tests. No SDK calls, actual terminal credentials or paid requests."""
import io
import json
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

from research.benchmark import evaluate
from tools import lab_predict as cli


def sample(key, split='dev'):
    return dict(case_id=key, split=split, synthetic=True, dialogue='甲：几点；我：九点；乙：门口见',
                relationship='friends', style='neutral', goal='schedule', action='reply',
                category='类别标记', evidence='标准证据', reference='答案标记', task='任务标记',
                rubric='评分标记', forbidden='禁止标记')


def result(choice='make_plan'):
    return dict(status='complete', answers={'best_action': {'choice': choice}},
                best_reply='九点门口见', candidates=['好', '九点门口见', '行'], best_index=1,
                explanation={'evidence': ['门口见']}, usage={'cost': 99},
                stages={name: {'status': 'ok', 'usage': {'cost': 0.01}}
                        for name in ('judge', 'draft', 'rank')})


class PredictTests(unittest.TestCase):
    def mocked(self, target, **kwargs):
        mocker = patch(target, **kwargs)
        self.addCleanup(mocker.stop)
        return mocker.start()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'out.jsonl'
        self.args = ['--online', '--provider', 'deepseek', '--model', 'mock-model',
                     '--split', 'dev', '--limit', '1', '--out', str(self.path)]
        self.cases = [sample('other', 'test'), sample('first'), sample('second')]
        self.mocked('tools.lab_predict.library', return_value=self.cases)
        self.engine = self.mocked('core.engine.analyze', return_value=result())
        self.tty = self.mocked('sys.stdin.isatty', return_value=True)
        self.key = 'mock-runtime-secret'
        self.prompt = self.mocked('getpass.getpass', return_value=self.key)
        self.err = self.mocked('sys.stderr', new_callable=io.StringIO)
        self.out = self.mocked('sys.stdout', new_callable=io.StringIO)

    def rows(self):
        return [json.loads(line) for line in self.path.read_text(encoding='utf-8').splitlines()]

    def test_required_consent_limits_and_presets(self):
        args = self.args
        bad = [args[1:], ['--on'] + args[1:], args[:3] + args[5:], args[:7] + args[9:],
               args + ['--base-url', 'https://invalid.example'], args + ['--key', self.key]]
        for i, values in [(2, ('custom_openai', 'gemini', 'anthropic', 'unknown')),
                          (4, ('', '  ', 'https://invalid.example', 'model\nname')),
                          (6, ('demo', 'all')), (8, ('0', '-1', '9999', '1.5'))]:
            bad.extend(args[:i] + [value] + args[i+1:] for value in values)
        for n, argv in enumerate(bad):
            with self.subTest(n=n):
                self.assertNotEqual(cli.main(argv), 0)
        self.assertNotIn(self.key, self.err.getvalue() + self.out.getvalue())
        self.prompt.assert_not_called()
        self.engine.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_reject_changed_protocol_or_http(self):
        preset = cli.DRAFT_PROVIDERS['deepseek']
        for spec in (preset._replace(base='http://invalid.example'), preset._replace(protocol='gemini')):
            with patch.dict(cli.DRAFT_PROVIDERS, deepseek=spec):
                self.assertNotEqual(cli.main(self.args), 0)
        self.prompt.assert_not_called()
        self.engine.assert_not_called()

    def test_no_overwrite_or_charge(self):
        self.path.write_bytes(b'original')
        self.assertNotEqual(cli.main(self.args), 0)
        self.assertEqual(self.path.read_bytes(), b'original')
        self.engine.assert_not_called()
        self.prompt.assert_not_called()

    def test_refuse_pipe_blank_and_echo_fallback(self):
        self.tty.return_value = False
        self.assertNotEqual(cli.main(self.args), 0)
        self.prompt.assert_not_called()
        self.tty.return_value = True
        self.prompt.return_value = '  '
        self.assertNotEqual(cli.main(self.args), 0)

        def echo_warning(*args, **kwargs):
            warnings.warn('echo', cli.getpass.GetPassWarning)
            return self.key

        self.prompt.side_effect = echo_warning
        self.assertNotEqual(cli.main(self.args), 0)
        self.engine.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_only_synthetic_cases(self):
        self.cases[1]['synthetic'] = False
        self.assertNotEqual(cli.main(self.args), 0)
        self.engine.assert_not_called()
        self.prompt.assert_not_called()

    def test_scope_notice_and_benchmark_contract(self):
        def consent(*args, **kwargs):
            notice = self.err.getvalue()
            for term in ('https://api.deepseek.com', 'mock-model', '费用', '合成', 'dev'):
                self.assertIn(term, notice)
            return self.key

        self.prompt.side_effect = consent
        with patch.object(cli, 'perf_counter', side_effect=[1.0, 1.125]):
            self.assertEqual(cli.main(self.args), 0)
        self.engine.assert_called_once()
        kwargs = self.engine.call_args.kwargs
        self.assertEqual(kwargs['provider'], 'deepseek')
        self.assertEqual(kwargs['base_url'], 'https://api.deepseek.com')
        self.assertEqual(kwargs['model'], 'mock-model')
        self.assertEqual(kwargs['judge_backend'], 'llm')
        self.assertEqual(kwargs['llm_key'], self.key)
        self.assertEqual(kwargs['messages'], [('her', '几点', '甲'), ('me', '九点'), ('her', '门口见', '乙')])
        for marker in ('类别标记', '标准证据', '答案标记', '任务标记', '评分标记', '禁止标记'):
            self.assertNotIn(marker, str(self.engine.call_args))
        self.assertNotIn(self.key, self.path.read_text(encoding='utf-8') + self.err.getvalue() + self.out.getvalue())
        rows = self.rows()
        self.assertEqual(rows, [dict(case_id='first', action='reply', reply='九点门口见',
                                     evidence='门口见', latency_ms=125, cost_usd=None, ocr=None, quality=None)])
        self.assertEqual(evaluate(self.cases, rows)['all']['valid'], 1)

    def test_test_split_and_single_judge_cost(self):
        answer = result('respect_boundary')
        answer.update(status='boundary', stages={'judge': answer['stages']['judge']})
        self.engine.return_value = answer
        self.args[6] = 'test'
        self.assertEqual(cli.main(self.args), 0)
        row, = self.rows()
        self.assertEqual((row['case_id'], row['action'], row['reply']), ('other', 'respect_boundary', ''))
        self.assertEqual(row['cost_usd'], 0.01)

    def test_unverifiable_cost(self):
        for cost in (None, True, -1, float('nan'), float('inf'), '0.1'):
            answer = result('respect_boundary')
            answer.update(status='boundary', stages={'judge': {'status': 'ok', 'usage': {'cost': cost}}})
            self.assertIsNone(cli._cost(answer))
        self.assertIsNone(cli._cost({'usage': {'cost': 1}}))
        self.assertIsNone(cli._cost(result()))

    def test_mapping_and_first_candidate_fallback(self):
        for choice, expected in [('check_history', 'wait'), ('say_less', 'wait'),
                                 ('clarify', 'clarify'), ('explain', 'reply'), ('unknown', 'failed')]:
            answer = result(choice)
            answer.update(best_reply=None, best_index=None)
            action, reply = cli._decision(answer)
            self.assertEqual(action, expected)
            self.assertEqual(reply, '好' if action in ('reply', 'clarify') else '')
        answer = result()
        answer['answers']['true_intent'] = {'choice': 'set_boundary'}
        self.assertEqual(cli._decision(answer), ('respect_boundary', ''))

    def test_failures_are_redacted_and_counted(self):
        self.args[8] = '2'
        self.engine.side_effect = [RuntimeError('private-error ' + self.key), dict(result(), best_reply=self.key)]
        self.assertNotEqual(cli.main(self.args), 0)
        rows = self.rows()
        self.assertEqual(evaluate(self.cases, rows)['all']['failed'], 2)
        for row in rows:
            self.assertEqual((row['reply'], row['evidence'], row['cost_usd']), ('', '', None))
            self.assertGreaterEqual(row['latency_ms'], 0)
        output = self.path.read_text(encoding='utf-8') + self.err.getvalue() + self.out.getvalue()
        for marker in ('private-error', self.key):
            self.assertNotIn(marker, output)

class IntegrationTest(unittest.TestCase):
    def test_desktop_pipeline_mocking_only_the_network(self):
        from types import SimpleNamespace
        from research.library import library
        args = SimpleNamespace(model='mock', provider='deepseek', split='dev', limit=30)
        selected = dict(cli._select(args))
        cases = library()
        with patch('core.judge.chat') as judge, patch('core.draft.chat') as draft:
            for case in (cases[0], cases[60]):
                action = 'respect_boundary' if case['action']=='respect_boundary' else 'make_plan'
                text = case['dialogue'].split('；')[0].split('：',1)[1]
                judge.return_value = json.dumps(dict(
                    action=action, uncertain=False, best_index=None,
                    evidence=[dict(message=1,quote=text)]))
                draft.return_value = json.dumps(['明早见呀','那就明天碰面','好啦时间记下了'])
                key = case['case_id']
                row = cli._predict(key,selected[key],args,'https://example.invalid','fake-unit-key')
                self.assertEqual(row['action'],case['action'])
                self.assertEqual(row['evidence'],text)
                self.assertEqual(evaluate(cases,[row])['all']['valid'],1)
            self.assertEqual(draft.call_count,1)
