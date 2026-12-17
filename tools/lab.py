"""Build an offline, shareable HCI report. See docs/LAB.md."""
import argparse
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from core.study import digest, parse_task_set
from research import library as bank
from research.benchmark import baseline, evaluate
from research.cohort import FORM, KEYS, analyse
from research.demo import demo_inputs
from research.ocr_probe import probe
from tools.evaluate_mobile import unique


def dump(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def table(path, rows, names=None, **provenance):
    if provenance:
        rows = [dict(**provenance, **row) for row in rows]
    with path.open('w', encoding='utf-8-sig', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=names or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def predictions_from(path):
    if path.stat().st_size > 8_000_000:
        raise ValueError('文件过大')
    with path.open(encoding='utf-8-sig') as f:
        rows = [json.loads(line, object_pairs_hook=unique) for line in f]
    if not rows:
        raise ValueError('预测为空')
    return rows


def configure_benchmark(folder, cases, predictions, ocr_font):
    examples = baseline(cases)
    info = None
    if ocr_font:
        info = probe(cases, examples, ocr_font)
    (folder/'predictions-example.jsonl').write_text(
        ''.join(dump(r)+'\n' for r in examples), encoding='utf-8')
    rows = predictions_from(predictions) if predictions else examples
    result = evaluate(cases, rows)
    result['source'] = 'import' if predictions else 'rules'
    result['probe'] = info
    for split in ('all','dev','test'):
        subset = [c for c in cases if split == 'all' or c['split'] == split]
        ids = {c['case_id'] for c in subset}
        measured = [row for row in rows if row['case_id'] in ids]
        groups = evaluate(subset, measured)['categories'] if split != 'all' else result['categories']
        result[split]['groups'] = groups
    if predictions:
        ids = {r['case_id'] for r in rows}
        matched = [r for r in examples if r['case_id'] in ids]
        comparison = evaluate(cases, matched)
        result['reference'] = {k:comparison[k]['action_accuracy'] for k in ('all','dev','test')}
    return result


def write_benchmarks(folder, result):
    scores = []
    for split in ('all','dev','test'):
        summary = result[split]
        for group, values in [('全部',summary), *summary['groups'].items()]:
            scores.append(dict(split=split, category=group,
                               **{k:v for k,v in values.items() if k != 'groups'}))
    source = result['source']
    ocr = 'rapidocr' if result['probe'] else 'import' if source == 'import' else 'simulated'
    provenance = dict(synthetic=True, source=source, ocr_source=ocr)
    table(folder/'benchmarks.csv', scores, **provenance)
    table(folder/'items.csv', result['items'], **provenance)


def write_statistics(folder, study):
    rows = []
    for pair, tests in study['comparisons'].items():
        for key,test in tests.items():
            low,high = test['ci'] or (None,None)
            rows.append(dict(pair=pair,metric=key,ci_low=low,ci_high=high,
                             **{k:v for k,v in test.items() if k != 'ci'}))
    origin = dict(synthetic=study['synthetic'], source=study['platform'])
    table(folder/'statistics.csv', rows, **origin)
    table(folder/'conditions.csv', [dict(condition=a,metric=k,**g[k])
                                    for a,g in study['groups'].items() for k in KEYS], **origin)


def build(out, logs=None, forms=None, tasks=None, predictions=None, ocr_font=None):
    if out.exists() or out.is_symlink():
        raise FileExistsError('输出目录已存在')
    if not logs and (forms or tasks):
        raise ValueError('问卷和清单必须配合日志')
    if predictions and ocr_font:
        raise ValueError('不能替换外部预测的 OCR')
    cases = bank.library()
    manifest = bank.manifest(cases)
    plan = bank.allocation(cases)
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp)/'report'
        folder.mkdir()
        sample = folder/'tasks.json'
        sample.write_text(dump(manifest), encoding='utf-8')
        table(folder/'scenarios.csv', cases)
        table(folder/'allocation.csv', plan, synthetic=True, source='plan')
        table(folder/'forms-template.csv', [], FORM)
        if logs:
            paths = sorted(logs.glob('*.jsonl'))
        else:
            paths,forms = demo_inputs(folder/'simulated',plan,parse_task_set(manifest))
            tasks = sample
        study = analyse(paths,forms,tasks)
        write_statistics(folder, study)
        bench = configure_benchmark(folder, cases, predictions, ocr_font)
        write_benchmarks(folder, bench)
        data = dict(schema=1, study=study, demo=not logs, cases=cases, sha256=digest(cases),
                    plan=plan, benchmark=bench)
        payload = dump(data)
        (folder/'report.json').write_text(payload, encoding='utf-8')
        html = (bank.ROOT/'dashboard.html').read_text(encoding='utf-8')
        (folder/'index.html').write_text(html.replace('__PAYLOAD__',payload.replace('<',r'\u003c')),
                                         encoding='utf-8')
        folder.rename(out)
    return data


def main():
    parser = argparse.ArgumentParser(description='本地生成实验报告，未提供日志时只模拟实验。')
    parser.add_argument('--out', type=Path, required=True, help='新的输出目录')
    parser.add_argument('--logs', type=Path, help='同一平台的 JSONL 日志目录，每人一份')
    parser.add_argument('--forms', type=Path, help='配套问卷 CSV')
    parser.add_argument('--tasks', type=Path, help='Windows 任务清单 JSON')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--predictions', type=Path, help='合成场景预测 JSONL')
    group.add_argument('--ocr-font', type=Path, help='启用本地 RapidOCR 并指定中文字体文件')
    args = parser.parse_args()
    try:
        data = build(**vars(args))
    except FileExistsError:
        parser.error('输出目录已存在，请换一个新目录')
    except ImportError:
        parser.error('启用 OCR 需安装 RapidOCR、Pillow 和 NumPy')
    except (ValueError, TypeError, KeyError, OSError, ArithmeticError, csv.Error, RecursionError):
        parser.error('无法生成报告，请检查文件权限、数据格式、分组、问卷和重复记录。见 docs/LAB.md')
    print('模拟实验' if data['study']['synthetic'] else '导入实验',
          data['study']['n'], '个会话。打开', args.out/'index.html')


if __name__ == '__main__':
    main()
