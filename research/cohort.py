"""Combine one validated log per participant, never mix platforms or profiles."""
import csv
import json
from collections import Counter
from statistics import mean
from core.evaluation import load_events, validate, metrics
from core.study import load_task_set
from tools.evaluate_mobile import evaluate as mobile
from .inference import scores, paired, holm

SUS = [f'sus{i+1}' for i in range(10)]
TLX = ['mental','physical','temporal','poor_performance','effort','frustration']
FORM = ['session','condition',*SUS,*TLX,'control','trust']
KEYS = ['success','all','time','edits','error','sus','tlx','control','trust',*TLX]


def read_forms(path):
    forms = {}
    if path is None:
        return forms
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FORM:
            raise ValueError('问卷列不符合模板')
        for row in reader:
            key = row['session'],row['condition']
            if (None in row or None in row.values() or key in forms or key[1] not in ('A','B','C')):
                raise ValueError('问卷行不完整或重复')
            def number(name):
                return None if not row[name].strip() else int(row[name])
            sus,tlx = scores(list(map(number,SUS)),list(map(number,TLX)))
            control,trust = number('control'),number('trust')
            if any(x is not None and not 1 <= x <= 7 for x in (control,trust)):
                raise ValueError('评分超出范围')
            forms[key] = dict(sus=sus,tlx=tlx,control=control,trust=trust,
                              **{name:number(name) for name in TLX})
    return forms


def summary(values):
    v = [x for x in values if x is not None]
    return dict(n=len(v),mean=mean(v) if v else None,missing=len(values)-len(v))


def aggregate(subjects, platform, synthetic, qc):
    groups = {}
    for a in 'ABC':
        rows = [person[a] for person in subjects]
        groups[a] = {key:summary([row.get(key) for row in rows]) for key in KEYS}
        groups[a].update({key:sum(row[key] for row in rows) for key in
                          ('started','aborted','unknown','observed','successful','ended','edits_total','error_eligible','error_adopted')})
    comparisons = {}
    for pair in ('C-B','B-A','C-A'):
        a,b = pair.split('-')
        results = {}
        for key in KEYS:
            differences = [p[a][key]-p[b][key] for p in subjects
                           if p[a].get(key) is not None and p[b].get(key) is not None]
            results[key] = paired(differences)
        comparisons[pair] = results
    tests = [test for results in comparisons.values() for test in results.values()]
    for test,adj in zip(tests,holm([t['p'] for t in tests])):
        test['holm'] = adj
    return dict(platform=platform,synthetic=synthetic,n=len(subjects),groups=groups,
                started=sum(g['started'] for g in groups.values()),qc=dict(qc),comparisons=comparisons)


def analyse(paths, forms_path=None, task_path=None):
    forms = read_forms(forms_path)
    tasks = load_task_set(task_path) if task_path else None
    sessions, people, subjects, cohorts = set(),set(),[],set()
    qc = Counter()
    for path in paths:
        if path.stat().st_size > 16_000_000:
            raise ValueError('日志过大')
        with path.open(encoding='utf-8') as f:
            first = json.loads(f.readline())
        if not isinstance(first,dict):
            raise ValueError('缺少首行')
        sid = first.get('session')
        if first.get('schema') == 'mobile-v1':
            if tasks:
                raise ValueError('Android 无 Windows 清单')
            with path.open(encoding='utf-8') as f:
                report = mobile(f)
            platform,person = 'Android',sid
            cohort = (platform,report['synthetic'])
        else:
            rows = load_events(path)
            validate(rows,tasks)
            if any(r['session'] != sid for r in rows):
                raise ValueError('请按会话分文件')
            splits = {r['split'] for r in rows if r['trial']}
            if len(splits) != 1:
                raise ValueError('不同数据分区须分会话分析')
            report = metrics(rows)
            platform,person = 'Windows',first['participant']
            cohort = (platform,report['synthetic'],first['profile'],first['task_set_hash'],splits.pop())
            qc['order_deviation'] += report['qc']['order_deviation']
            qc['unclosed_generations'] += report['qc']['unclosed_generations']
        cohorts.add(cohort)
        if len(cohorts)>1 or sid in sessions or person in people:
            raise ValueError('重复参与者、会话或不可混合的数据')
        sessions.add(sid)
        people.add(person)
        for key in ('unclosed_sessions','unclosed_trials'):
            qc[key] += report['qc'][key]
        subject = {}
        for a,g in report['conditions'].items():
            obs = g['success_rate_observed']
            t = g['completion_ms']
            errors = g.get('self_reported_error_adoption_rate',{})
            subject[a] = dict(error_eligible=errors.get('denominator',0),
                              error_adopted=errors.get('numerator',0),started=g['started'],aborted=g['aborted'],
                              unknown=g['started']-obs['denominator']-g['aborted'],
                              observed=obs['denominator'], successful=obs['numerator'],
                              ended=t['n'],edits_total=g['modifications_per_started']['numerator'],
                              success=obs['value'],all=g['success_rate_all_started_lower_bound']['value'],
                              time=None if t['mean'] is None else t['mean']/1000,
                              edits=g['modifications_per_started']['value'],
                              error=errors.get('value'))
            if g['started']:
                subject[a].update(forms.pop((sid,a),{}))
        if not any(s['started'] for s in subject.values()):
            raise ValueError('空会话')
        subjects.append(subject)
    if not subjects or forms:
        raise ValueError('缺失日志或问卷归属不匹配')
    qc['manifest_verified'] = bool(tasks)
    qc['split'] = cohort[-1] if platform=='Windows' else None
    return aggregate(subjects,platform,report['synthetic'],qc)
