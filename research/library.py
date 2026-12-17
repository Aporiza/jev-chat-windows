"""Versioned synthetic scenarios. Study manifests intentionally retain split=demo."""
from collections import defaultdict
from pathlib import Path
from core.research import ORDERS
from core.study import parse_task_set

ROOT = Path(__file__).parent
CATEGORIES = [
    ('schedule', '日常安排', 'schedule', 'friends'),
    ('work', '工作协调', 'coordinate', 'colleagues'),
    ('repair', '误解澄清', 'clarify', 'unspecified'),
    ('boundary', '明确边界', 'boundary', 'unspecified'),
    ('ambiguity', '信息不足', 'clarify', 'unspecified'),
    ('group', '群聊与干扰', 'coordinate', 'unspecified'),
]
FIELDS = ('title', 'dialogue', 'task', 'action', 'evidence', 'rubric', 'forbidden', 'reference')
ACTIONS = ('reply', 'clarify', 'wait', 'respect_boundary')


def library():
    cases = []
    for k, (name, label, goal, relation) in enumerate(CATEGORIES):
        lines = (ROOT / 'scenarios' / (name + '.txt')).read_text(encoding='utf-8').splitlines()
        if len(lines) != 20:
            raise ValueError(name + ' 需要 20 条')
        block = []
        for i, line in enumerate(lines):
            parts = [s.strip() for s in line.split('|')]
            case = dict(zip(FIELDS, parts))
            if (len(parts) != len(FIELDS) or not all(parts) or case['action'] not in ACTIONS
                    or case['evidence'] not in case['dialogue']
                    or (case['action'] in ('wait', 'respect_boundary')) != (case['reference'] == '【不回复】')
                    or len(case['dialogue'].split('；')) < 2):
                raise ValueError(f'{name} 第 {i+1} 条不符合场景约定')
            case.update(case_id=f'SYN-{1001+20*k+i:04}', category=label,
                        split='dev' if i < 5 else 'test', goal=goal, relationship=relation,
                        style='neutral', synthetic=True)
            block.append(case)
        # Proxy for reading load only. Balance the three length bands across groups.
        for subset in (block[:5], block[5:]):
            for rank, case in enumerate(sorted(subset, key=lambda c: len(c['dialogue']))):
                level = 3 * rank // len(subset)
                case.update(difficulty=('low','medium','high')[level], task_group='XYZ'[(level-k)%3])
        cases.extend(block)
    if any(len({c[field] for c in cases}) != 120 for field in ('title','dialogue')):
        raise ValueError('标题或对话重复')
    return cases


def manifest(cases):
    fields = ('case_id','goal','style','relationship','task_group','difficulty')
    tasks = [dict({key:c[key] for key in fields}, split='demo') for c in cases]
    data = dict(schema=1, task_set_version='TS-0120', kind='synthetic', synthetic=True, tasks=tasks)
    parse_task_set(data)
    return data


def allocation(cases):
    """Demonstration schedule. Each block draws one case from each category."""
    pools = defaultdict(list)
    for c in cases:
        if c['split'] == 'test':
            pools[c['task_group'], c['category']].append(c)
    rows = []
    for i in range(24):
        order = ORDERS[i%6]
        for b, condition in enumerate(order):
            group = 'XYZ'[('ABC'.index(condition) + i%6 + i//6) % 3]
            for p in range(6):
                category_index = (p+i+b)%6
                category = CATEGORIES[category_index][1]
                pool = pools[group, category]
                case = pool[(i+category_index)%len(pool)]
                rows.append(dict(slot=f'D{i+1:02}', order=order, block=b+1, position=p+1,
                                 condition=condition, **{key:case[key] for key in
                                 ('case_id','category','task_group','difficulty')}))
    return rows
