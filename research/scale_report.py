"""Offline scoring, completeness checks and portable study exports."""

import csv
import hashlib
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from core.recommend import _features
from research import scale as s

METRICS = {
    'action_ok': '动作匹配',
    'fact_ok': '事实短语命中',
    'style_ok': '风格命中',
    'intent_ok': '意图表达',
    'quiet_ok': '应静默时未给草稿',
    'available': '应回应时有草稿',
}


def matches_intent(text, intent):
    if not text:
        return False
    refusal = re.search(
        r'没法|帮不了|不能|不行|不了|不方便|不太方便|不去|不来|不参加|没空|无法|不接|不合适|不答应|不愿意|改天|婉拒|不可以|不成|不想|下次|不陪|不去了|不跟|不帮|没时间|不接受',
        text,
    )
    question = re.search(r'[？?]|请问|能否|具体是|哪[个里天]|几点', text)
    if intent == 'decline':
        return bool(refusal)
    if intent == 'clarify':
        return bool(question and not refusal)
    return bool(
        not refusal
        and re.search(
            r'^(好|行|成|嗯|愿意|没问题)|我来|可以|我陪|我愿意|我能|我会|交给我|我参加|我帮|我去|我答应|我负责|一起去|我同意|我接受',
            text,
        )
    )


def score(case, row, gated):
    text = row['text']
    expected = case['expected']
    anchor = case['anchor']
    stale = case['stale']
    respond = expected in 'RQ'
    axis = {'简短': 'brief', '温暖': 'warm', '正式': 'formal'}[case['style']]
    return dict(
        action_ok=row['action'] == expected,
        fact_ok=(anchor in text and (stale == '-' or stale not in text))
        if anchor != '-' and expected == 'R'
        else None,
        style_ok=bool(text) and _features(text)[axis] > 0 if respond else None,
        intent_ok=matches_intent(text, case['intent']) if gated else None,
        quiet_ok=not text if not respond else None,
        available=bool(text) if respond else None,
    )


def validate_bank(bank):
    layout = s.layout()
    if bank.keys() != layout.keys() or len({c['message'] for c in bank.values()}) != len(layout):
        raise ValueError('incomplete or duplicate scenarios')
    for k, c in bank.items():
        line = '\t'.join(c[field] for field in ('id', 'message', 'expected', 'anchor', 'stale'))
        if s.parse_scene(line, layout) != {k: v for k, v in c.items() if k != 'call'}:
            raise ValueError('invalid scene ' + k)


def rows_for_case(c, pools):
    gate = s.decision(c)
    seen = set()
    for rep in range(1, s.REPEATS + 1):
        for arm in s.ARMS:
            if arm == 'D' and gate in ('boundary', 'wait'):
                pool = None
            else:
                stage = arm if arm == 'A' or arm == 'D' and gate == 'decision' else 'B'
                pool = pools[stage + str(rep)][c['id']]
                if arm == stage:
                    if pool['call'] in seen:
                        raise ValueError('repeat contamination')
                    seen.add(pool['call'])
            result = s.recommend(c, arm, pool)
            yield dict(
                id=c['id'], rep=rep, arm=arm, **result, **score(c, result, gate == 'decision')
            )


def compare(values):
    """Each observation is a paired scene-level mean of the three repeats."""
    n = len(values)
    if not n:
        return dict(n=0, delta=None, ci95=None)
    mean = statistics.mean(values)
    half = 1.96 * statistics.stdev(values) / math.sqrt(n) if n > 1 else None
    return dict(
        n=n,
        delta=round(mean * 100, 3),
        ci95=[round((mean - half) * 100, 3), round((mean + half) * 100, 3)]
        if half is not None
        else None,
    )


def summarize(rows):
    table = {}
    for metric in METRICS:
        paired = defaultdict(lambda: Counter())
        for row in rows:
            val = row[metric]
            if val is not None:
                paired[row['id']][row['arm']] += int(val)
        n = len(paired) * s.REPEATS
        correct = {arm: sum(scores[arm] for scores in paired.values()) for arm in s.ARMS}
        stats = {
            b + '-' + a: compare(
                [(scores[b] - scores[a]) / s.REPEATS for scores in paired.values()]
            )
            for a, b in zip('ABC', 'BCD')
        }
        table[metric] = dict(
            n=n,
            hits=correct,
            rates={k: round(v * 100 / n, 3) if n else None for k, v in correct.items()},
            changes=stats,
        )
    return table


def load_pools(root, bank, requests):
    from tools.scale_run import lines

    pools = {}
    for arm in 'ABD':
        for rep in range(1, s.REPEATS + 1):
            stage = arm + str(rep)
            pool = {}
            for row in lines(root / (stage + '.jsonl')):
                key = row['id']
                rec = requests[row['call']]
                case = bank[key]
                text = case['message'] if arm != 'A' else case['message'].split('；')[-1]
                raw = '\t'.join([key, row['action'], row['quote']] + (row['drafts'] or ['-'] * 3))
                parsed = s.parse_draft(raw, {key: dict(message=text)})
                if (
                    key in pool
                    or rec['stage'] != stage
                    or key not in rec['ids']
                    or dict(parsed, call=row['call']) != row
                ):
                    raise ValueError('invalid source ' + stage + ' ' + key)
                pool[key] = row
            expected = {k for k, c in bank.items() if arm != 'D' or s.decision(c) == 'decision'}
            if set(pool) != expected:
                raise ValueError(f'{stage} missing or unexpected {len(set(pool) ^ expected)} rows')
            pools[stage] = pool
    return pools


def verify_request(call, bank):
    from tools.scale_run import dump, prepare_job

    stage = call['stage']
    if stage != 'scenes' and not re.fullmatch('[ABD][123]', stage):
        raise ValueError('unexpected batch stage')
    batch = [bank[k] for k in call['ids']]
    _, _, instructions, content, maximum, _ = prepare_job(stage, batch)
    payload = dict(
        model=call['requested'],
        instructions=instructions,
        input=content,
        max_output_tokens=maximum,
        store=False,
    )
    if s.digest(dump(payload)) != call['request_sha']:
        raise ValueError('request inputs changed since sampling for ' + stage)
    if 'usage' in call:
        usage = call['usage']
        if usage['input_tokens'] + usage['output_tokens'] != usage['total_tokens']:
            raise ValueError('inconsistent usage')


def build(root, bank):
    from tools.scale_run import dump, lines, write

    validate_bank(bank)
    calls = list(lines(root / 'calls.jsonl'))
    for call in calls:
        verify_request(call, bank)
    requests = {r['call']: r for r in calls}
    ids = [r['response_id'] for r in calls if 'response_id' in r]
    models = {r['model'] for r in calls if 'model' in r}
    if len(requests) != len(calls) or len(set(ids)) != len(ids) or len(models) != 1:
        raise ValueError('mixed models or duplicated calls')
    for key, c in bank.items():
        req = requests[c['call']]
        if req['stage'] != 'scenes' or key not in req['ids']:
            raise ValueError('invalid provenance ' + key)
    pools = load_pools(root, bank, requests)
    for pool in pools.values():
        for row in pool.values():
            if 'usage' not in requests[row['call']]:
                raise ValueError('draft without provider receipt')
    if any('usage' not in requests[c['call']] for c in bank.values()):
        raise ValueError('scenario without provider receipt')
    rounds = [r for c in bank.values() for r in rows_for_case(c, pools)]
    if len(rounds) != 24000:
        raise ValueError('incomplete study')
    detail = {key: [] for key in bank}
    for r in rounds:
        detail[r['id']].append(r)
    summary = dict(
        model=next(iter(models)),
        scenes=len(bank),
        rounds=len(rounds),
        requests=len(calls),
        responses=len(ids),
        statuses=Counter(r['status'] for r in calls),
        categories=Counter(c['category'] for c in bank.values()),
        difficulties=Counter(c['difficulty'] for c in bank.values()),
        origins=Counter(r['source'] for r in rounds),
        actions=Counter(c['expected'] for c in bank.values()),
        outcomes={arm: Counter(r['action'] for r in rounds if r['arm'] == arm) for arm in s.ARMS},
        estimated_reported=round(sum(r['estimate'] for r in calls if 'usage' in r), 5),
        estimated_unconfirmed=round(sum(r['estimate'] for r in calls if 'usage' not in r), 5),
        usage={
            key: sum(r.get('usage', {}).get(key, 0) for r in calls)
            for key in ('input_tokens', 'output_tokens', 'total_tokens')
        },
        estimate=round(sum(r['estimate'] for r in calls), 5),
        metrics=summarize(rounds),
        unchanged={
            arm: sum(
                len({(r['action'], r['text']) for r in rs if r['arm'] == arm}) == 1
                for rs in detail.values()
            )
            for arm in s.ARMS
        },
    )
    strata = {}
    for field in ['category', 'difficulty']:
        for label in dict.fromkeys(c[field] for c in bank.values()):
            strata[label] = summarize([r for r in rounds if bank[r['id']][field] == label])
    out = root / 'results'
    out.mkdir(exist_ok=True)
    write(
        out / 'summary.json', json.dumps(dict(summary, strata=strata), ensure_ascii=False, indent=2)
    )
    write(out / 'bank.jsonl', ''.join(dump(c) + '\n' for c in bank.values()))
    write(out / 'rounds.jsonl', ''.join(dump(r) + '\n' for r in rounds))
    write(out / 'requests.jsonl', ''.join(dump(r) + '\n' for r in calls))
    write(
        out / 'pools.jsonl',
        ''.join(
            dump(dict(stage=stage, **r)) + '\n' for stage, p in pools.items() for r in p.values()
        ),
    )
    with (out / 'metrics.csv').open('w', encoding='utf-8-sig', newline='') as f:
        csvout = csv.writer(f)
        csvout.writerow(
            ['分层', '指标', '每组轮次', 'A %', 'B %', 'C %', 'D %', 'B-A pp', 'C-B pp', 'D-C pp']
        )
        for label, stats in dict({'全体': summary['metrics']}, **strata).items():
            for metric, stat in stats.items():
                csvout.writerow(
                    [
                        label,
                        METRICS[metric],
                        stat['n'],
                        *stat['rates'].values(),
                        *(r['delta'] for r in stat['changes'].values()),
                    ]
                )
    data = dict(
        summary=summary,
        metrics=METRICS,
        drafts={
            stage: {key: row['drafts'] for key, row in pool.items()}
            for stage, pool in pools.items()
        },
        cases=[dict(c, results=detail[k]) for k, c in bank.items()],
    )
    html = Path(__file__).with_name('scale_report.html').read_text(encoding='utf8')
    write(out / 'report.html', html.replace('__STUDY__', dump(data).replace('<', '\\u003c')))
    names = [
        'summary.json',
        'bank.jsonl',
        'rounds.jsonl',
        'requests.jsonl',
        'pools.jsonl',
        'metrics.csv',
        'report.html',
    ]
    write(
        out / 'SHA256SUMS',
        ''.join(
            f'{hashlib.sha256((out / name).read_bytes()).hexdigest()}  {name}\n' for name in names
        ),
    )
    print(dump({k: v for k, v in summary.items() if k != 'metrics'}))
    print(dump({k: v['rates'] for k, v in summary['metrics'].items()}))
