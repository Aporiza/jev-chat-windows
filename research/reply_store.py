"""Local SQLite collection. Only an explicit rating submission is persisted."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3

from core.recommend import _TAGS
from core.cooperative import INTENT, RELATIONS, STRATEGIES, Problem
from .reply_service import PROVIDERS, BROWSER_PROVIDERS, valid_model

DEFAULT = Path(__file__).resolve().parents[1]/'research-data'/'reply-lab.sqlite3'
UUID = re.compile('[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}')
SECRET = re.compile(r'sk-[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{30,}|Bearer\s+\S{10,}',re.I)
TAGS = frozenset(_TAGS)
FIELDS = set('id participant message reply score tags note mode provider model version case_id intent '
             'reserve called action latency_ms input_tokens output_tokens candidates blocked '
             'personalized feedback_used'.split())


def validate(r,remote):
    def check(condition):
        if not condition:
            raise Problem(400,'记录格式无效，请核对评分与内容。')
    check(type(r) is dict)
    v2=r.get('version')=='co-op-v2'
    check(set(r)==(FIELDS|{'study'} if v2 else FIELDS))
    for key,limit in [('id',36),('participant',36),('message',4000),('reply',12000),('note',500),
                      ('provider',32),('model',160),('mode',12),('intent',12),('case_id',8),('version',20)]:
        check(isinstance(r[key],str) and len(r[key])<=limit)
        if SECRET.search(r[key]):
            raise Problem(400,'内容疑似包含密钥，请移除后提交。')
    check(UUID.fullmatch(r['id']) and UUID.fullmatch(r['participant']))
    check(r['message'].strip() and r['reply'].strip())
    check(r['mode'] in ('reply','assist','chat') and (r['version']=='single-v1' or v2 and r['mode']=='assist'))
    check(r['provider'] in (BROWSER_PROVIDERS if remote else PROVIDERS))
    check(valid_model(r['model'],r['provider']=='ollama'))
    check(r['intent'] in ('',*INTENT) and re.fullmatch(r'SYN-[0-9]{4}|',r['case_id']))
    check(r['reserve'] is None or type(r['reserve']) is int and r['reserve'] in (0,10,20,30))
    check(r['action'] in ('reply','abstain','wait'))
    check(type(r['score']) is int and 1<=r['score']<=5)
    tags=r['tags']
    check(type(tags) is list and len(tags)<=len(TAGS) and all(type(t) is str and t in TAGS for t in tags)
          and len(tags)==len(set(tags)))
    for k in ('called','personalized','feedback_used'):
        check(type(r[k]) is bool)
    for k in ('latency_ms','input_tokens','output_tokens','candidates','blocked'):
        if r[k] is None and k in ('input_tokens','output_tokens'):
            continue
        check(type(r[k]) is int and 0<=r[k]<10**12)
    check(r['blocked']<=r['candidates']<=3)
    check(r['called']==(r['action']!='wait'))
    if v2:
        return validate_study(r,check)


def validate_study(r,check):
    s=r['study']
    fields=set('relation blind consent prompted share_style order choices recommended baseline selected '
               'usable elapsed_ms edit control'.split())
    check(type(s) is dict and set(s) in (fields,fields|{'ranker'}))
    if 'ranker' in s:
        check(s['ranker']=='dialogue-v3')
    check(s['consent'] is True and type(s['relation']) is str and s['relation'] in RELATIONS)
    for k in ('blind','prompted','share_style'):
        check(type(s[k]) is bool)
    check(type(s['edit']) is str and len(s['edit'])<=1000 and not SECRET.search(s['edit']))
    check(type(s['elapsed_ms']) is int and 0<=s['elapsed_ms']<10**12)
    check(s['control'] is None or type(s['control']) is int and 1<=s['control']<=5)
    n=r['candidates']
    check((n>0)==r['called'])
    choices=s['choices']
    check(type(choices) is list and len(choices)==n)
    eligible=[]
    for i,c in enumerate(choices):
        check(type(c) is dict and set(c)=={'text','strategy','eligible'})
        check(type(c['text']) is str and 0<len(c['text'])<=1000 and c['text'].strip() and not SECRET.search(c['text']))
        check(type(c['strategy']) is str and c['strategy'] in STRATEGIES and type(c['eligible']) is bool)
        if c['eligible']:
            eligible.append(i)
    check(n-len(eligible)==r['blocked'])
    for k in ('recommended','baseline','selected'):
        idx=s[k]
        check(idx is None or type(idx) is int and (-1 if k=='selected' else 0)<=idx<n)
    check((s['recommended'] is not None)==bool(eligible)==(r['action']=='reply'))
    if eligible:
        check(s['recommended'] in eligible and choices[s['recommended']]['text']==r['reply'])
    order=s['order']
    check(type(order) is list and len(order)<=3 and all(type(i) is int for i in order))
    check(type(s['usable']) is list)
    if s['blind']:
        from .library import library
        task=next((c for c in library() if c['split']=='dev' and c['case_id']==r['case_id']
                   and c['dialogue']==r['message']),None)
        check(n>0 and task is not None)
        check(sorted(order)==list(range(n)) and len(s['usable'])==n and all(type(x) is bool for x in s['usable']))
        check(s['selected'] is not None and (s['selected']==-1 or s['usable'][s['selected']]))
        for i,c in enumerate(choices):
            check(all(s['usable'][i]==s['usable'][j] for j in range(i) if choices[j]['text']==c['text']))
        return task['action']
    else:
        check(sorted(order)==eligible and not s['usable'])
        check(not order or order[0]==s['recommended'])
        check(s['selected'] in [None,-1,*eligible])


class Store:
    def __init__(self,path=DEFAULT):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.path.touch(exist_ok=True,mode=0o600)
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS ratings(id TEXT PRIMARY KEY, data TEXT NOT NULL)')
            conn.commit()

    def save(self,row,remote):
        task=validate(row,remote)
        result=dict(row,source='remote' if remote else 'local',
                    time=datetime.now(timezone.utc).isoformat(timespec='seconds'))
        if task:
            result['task_action']=task
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('INSERT OR IGNORE INTO ratings VALUES(?,?)',
                         (row['id'],json.dumps(result,ensure_ascii=False,allow_nan=False)))
            saved=json.loads(conn.execute('SELECT data FROM ratings WHERE id=?',(row['id'],)).fetchone()[0])
            if saved!=dict(result,time=saved['time']):
                raise Problem(409,'记录编号已使用，请重新生成。')
        return saved

    def list(self):
        with closing(sqlite3.connect(self.path)) as conn:
            return [json.loads(row[0]) for row in conn.execute('SELECT data FROM ratings ORDER BY rowid DESC')]

    def delete(self,key):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('PRAGMA secure_delete=ON')
            if key=='all':
                conn.execute('DELETE FROM ratings')
            else:
                conn.execute('DELETE FROM ratings WHERE id=?',(key,))
