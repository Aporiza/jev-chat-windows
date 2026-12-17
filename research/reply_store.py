"""Local SQLite collection. Only an explicit rating submission is persisted."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3

from .reply_service import INTENT, PROVIDERS, Problem, valid_model

DEFAULT = Path(__file__).resolve().parents[1]/'research-data'/'reply-lab.sqlite3'
UUID = re.compile('[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}')
SECRET = re.compile(r'\bsk-[A-Za-z0-9_-]{12,}|Bearer\s+\S{10,}',re.I)
TAGS = {'切题准确','自然得体','像我说的','事实错误','太啰嗦','语气生硬','太正式','答非所问'}
FIELDS = set('id participant message reply score tags note mode provider model version case_id intent '
             'reserve called action latency_ms input_tokens output_tokens candidates blocked '
             'personalized feedback_used'.split())


def validate(r,remote):
    def check(condition):
        if not condition:
            raise Problem(400,'记录格式无效，请核对评分与内容。')
    check(type(r) is dict and set(r)==FIELDS)
    for key,limit in [('id',36),('participant',36),('message',4000),('reply',12000),('note',500),
                      ('provider',32),('model',160),('mode',12),('intent',12),('case_id',8),('version',20)]:
        check(isinstance(r[key],str) and len(r[key])<=limit)
        if SECRET.search(r[key]):
            raise Problem(400,'内容疑似包含密钥，请移除后提交。')
    check(UUID.fullmatch(r['id']) and UUID.fullmatch(r['participant']))
    check(r['message'].strip() and r['reply'].strip())
    check(r['mode'] in ('reply','assist','chat') and r['version']=='single-v1')
    check(r['provider'] in PROVIDERS and (not remote or r['provider']=='openai'))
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


class Store:
    def __init__(self,path=DEFAULT):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.path.touch(exist_ok=True,mode=0o600)
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS ratings(id TEXT PRIMARY KEY, data TEXT NOT NULL)')
            conn.commit()

    def save(self,row,remote):
        validate(row,remote)
        result=dict(row,source='remote' if remote else 'local',
                    time=datetime.now(timezone.utc).isoformat(timespec='seconds'))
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
