"""Offline tests only. No personal chats, SDK requests or real observations."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from core.study import parse_task_set
from research.library import library, manifest, allocation
from research.cohort import analyse
from tools.lab import build

FIX = Path(__file__).parent / 'fixtures'


class LabTest(unittest.TestCase):
    def test_library(self):
        cases = library()
        self.assertEqual(len(cases), 120)
        self.assertEqual(len({c['dialogue'] for c in cases}), 120)
        self.assertEqual(len(parse_task_set(manifest(cases)).tasks), 120)
        self.assertTrue(manifest(cases)['synthetic'])
        self.assertEqual(sum(c['split'] == 'test' for c in cases), 90)
        for c in cases:
            self.assertIn(c['evidence'], c['dialogue'])
        plan = allocation(cases)
        self.assertEqual(len(plan), 432)
        for i in range(24):
            rows = plan[18*i:18*(i+1)]
            self.assertEqual(len({r['case_id'] for r in rows}), 18)
            for a in 'ABC':
                block = [r for r in rows if r['condition'] == a]
                self.assertEqual(len({r['category'] for r in block}), 6)
                self.assertEqual(sorted(r['difficulty'] for r in block), ['high']*2+['low']*2+['medium']*2)

    def test_validated_sessions(self):
        w = FIX / 'synthetic-events.jsonl'
        m = FIX / 'synthetic-mobile.jsonl'
        for path in (w, m):
            result = analyse([path])
            self.assertEqual(result['n'], 1)
            self.assertTrue(result['synthetic'])
            self.assertEqual(result['groups']['C']['all']['mean'], .5)
            self.assertIsNone(result['comparisons']['C-B']['success']['p'])
            with self.assertRaises(ValueError):
                analyse([path, path])
        with self.assertRaises(ValueError):
            analyse([w,m])
        self.assertEqual(analyse([m])['groups']['C']['time']['mean'],9)
        self.assertIsNone(analyse([m])['groups']['C']['error']['mean'])

    def test_demo_offline(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / 'result'
            build(out)
            data = json.loads((out/'report.json').read_text(encoding='utf-8'))
            self.assertTrue(data['study']['synthetic'])
            self.assertEqual(data['study']['n'], 24)
            self.assertEqual(data['study']['started'], 432)
            self.assertEqual(data['study']['comparisons']['C-B']['success']['n'],24)
            self.assertEqual(len(data['cases']),120)
            page = (out/'index.html').read_text(encoding='utf-8')
            self.assertIn('模拟', page)
            for name in ('conditions','statistics','benchmarks','items','allocation'):
                with (out/(name+'.csv')).open(encoding='utf-8-sig',newline='') as f:
                    first = next(csv.DictReader(f))
                    self.assertEqual(first['synthetic'],'True')
                    self.assertTrue(first['source'])
            self.assertNotIn('<script src=',page)
            with self.assertRaises(FileExistsError):
                build(out)

    def test_reject_bad_input(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/'test.jsonl'
            p.write_text('{"private":"SECRET"}', encoding='utf-8')
            with self.assertRaises(ValueError):
                analyse([p])
            self.assertFalse((Path(tmp)/'index.html').exists())

    def test_external_data_and_privacy(self):
        from research.benchmark import baseline
        from research.cohort import FORM
        with TemporaryDirectory() as tmp:
            logs = Path(tmp)/'sessions'
            logs.mkdir()
            sample = (FIX/'synthetic-mobile.jsonl').read_text(encoding='utf-8')
            sid = json.loads(sample.splitlines()[0])['session']
            (logs/'session.jsonl').write_text(sample,encoding='utf-8')
            forms = Path(tmp)/'forms.csv'
            with forms.open('w',newline='',encoding='utf-8') as f:
                w = csv.writer(f)
                w.writerow(FORM)
                w.writerow([sid,'C']+[5,1]*5+[10,20,30,40,50,'',6,4])
            inputs = Path(tmp)/'external.jsonl'
            row = baseline(library())[0]
            row.update(reply='</script>PRIVATE',ocr=None)
            inputs.write_text(json.dumps(row),encoding='utf-8')
            out = Path(tmp)/'out'
            data = build(out, logs, forms, predictions=inputs)
            self.assertFalse(data['demo'])
            with (out/'benchmarks.csv').open(encoding='utf-8-sig',newline='') as f:
                self.assertEqual(next(csv.DictReader(f))['source'],'import')
            self.assertFalse((out/'simulated').exists())
            self.assertEqual(data['study']['groups']['C']['sus']['mean'],100)
            self.assertIsNone(data['study']['groups']['C']['tlx']['mean'])
            self.assertEqual(data['study']['groups']['C']['mental']['mean'],10)
            self.assertEqual(data['benchmark']['all']['n'],1)
            self.assertEqual(data['benchmark']['test']['n'],0)
            self.assertEqual(data['benchmark']['reference']['dev'],1)
            for file in out.iterdir():
                content = file.read_text(encoding='utf-8-sig')
                self.assertNotIn(sid,content)
                self.assertNotIn('PRIVATE',content)
            inputs.write_text('{"case_id":"X",'+json.dumps(row)[1:],encoding='utf-8')
            with self.assertRaises(ValueError):
                build(out.parent/'bad', logs, forms, predictions=inputs)
            self.assertFalse((out.parent/'bad').exists())
            with forms.open('a',newline='',encoding='utf-8') as f:
                csv.writer(f).writerow([sid,'C']+['']*18)
            with self.assertRaises(ValueError):
                analyse([logs/'session.jsonl'],forms)

    def test_plan_balance_and_full_model_input(self):
        from collections import Counter
        from types import SimpleNamespace
        from tools.lab_predict import _select, MAX_CASES
        self.assertGreaterEqual(MAX_CASES,90)
        self.assertEqual(len(_select(SimpleNamespace(split='test',limit=90))),90)
        plan = allocation(library())
        self.assertEqual(len(set(r['case_id'] for r in plan)),90)
        self.assertEqual(Counter(r['order'] for r in plan).most_common()[0][1],72)
        self.assertEqual(set(Counter((r['condition'],r['task_group']) for r in plan).values()),{48})

    def test_ocr_probe_without_network_or_models(self):
        from unittest.mock import patch
        from research.ocr_probe import probe
        from research.benchmark import baseline
        from types import SimpleNamespace
        cases=library()[:1]
        rows=baseline(cases)

        def engine(array, use_cls):
            return [([[4, 55]], '乙', 1), ([[1, 12]], '甲', 1)], None

        with patch.dict('sys.modules',{'numpy':SimpleNamespace(asarray=lambda x:x),
                                       'PIL':unittest.mock.MagicMock(),
                                       'app.ocr':SimpleNamespace(_engine=lambda:engine)}), \
                patch('research.ocr_probe.version',return_value='test'):
            self.assertEqual(probe(cases,rows,Path('font.ttf'))['n'],1)
        self.assertEqual(rows[0]['ocr'],'甲乙')
