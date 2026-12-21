"""Replay local group routing and summarize saved, order-swapped model judgments."""

import json
from collections import Counter, defaultdict
from pathlib import Path

from core.group_reply import labelled, route

DATA = Path(__file__).resolve().parents[1] / 'docs/experiments/group-v1/cases.jsonl'
EXPECTED = {
    'direct': '小林',
    'buried': '小林',
    'cross': '小林',
    'others': '-',
    'parallel': '?',
    'answered': '-',
    'partial': '小林',
    'notice': '-',
    'stop': '-',
    'quoted': '-',
}


def decision(focus):
    if not focus:
        return 'unrecognized'
    return focus.target or ('?' if len(focus.pending) > 1 else '-')


def replay(path=DATA):
    stats = defaultdict(Counter)
    cases, dialogs, errors = set(), set(), []
    for line in path.read_text(encoding='utf-8').splitlines():
        sample = json.loads(line)
        key, kind, want = (sample[k] for k in ('id', 'kind', 'want'))
        rows = tuple(map(tuple, sample['rows']))
        if key in cases or rows in dialogs or EXPECTED[kind] != want:
            raise ValueError(f'重复样本或标签错误 {key}')
        cases.add(key)
        dialogs.add(rows)
        counts = stats[kind]
        counts['cases'] += 1
        text = '\n'.join(f'{name or "我"}：{body}' for _, body, name in rows)
        for platform, focus in [
            ('desktop', route(rows, '小禾')),
            ('mobile', labelled(text, '小禾')),
        ]:
            if decision(focus) != want:
                errors.append((key, platform, decision(focus), want))
            elif (not focus.target and focus.rows) or any(
                who != 'me' and name != focus.target for who, _, name in focus.rows
            ):
                errors.append((key, platform, '成员隔离失败'))
            else:
                counts[platform] += 1
        if want == '小林':
            first, second = (sample[k]['winner'] for k in ('paired', 'reverse'))
            if not {first, second} <= {'final', 'before', 'tie'}:
                raise ValueError(f'评审标签无效 {key}')
            counts[first if first == second else 'split'] += 1
            counts['drafts'] += bool(sample['final']['reply'])
    if {k: v['cases'] for k, v in stats.items()} != dict.fromkeys(EXPECTED, 60):
        raise ValueError('每类应恰好有 60 条不同样本')
    return stats, errors


def main():
    stats, errors = replay()
    print('类别\t样本\t桌面命中\t手机标注命中\t新版胜\t旧版胜\t平局\t分歧\t新版有草稿')
    for name, counts in [*stats.items(), ('总计', sum(stats.values(), Counter()))]:
        fields = ('cases', 'desktop', 'mobile', 'final', 'before', 'tie', 'split', 'drafts')
        print(name, *(counts[k] for k in fields), sep='\t')
    if errors:
        raise SystemExit(f'未通过 {len(errors)} 项，前 10 项 {errors[:10]}')
    print('本机重算路由，评审结果读取自归档。未调用模型。')


if __name__ == '__main__':
    main()
