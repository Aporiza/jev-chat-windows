"""On-device dialogue flow. No transport, credential storage, database or network."""
import json
import re

from .cooperative import prepare, options, evaluate_choices, Problem, STRATEGIES
from .recommend import _features, _turns, inspect_context, learn, dialogue_cue
from .reply_evidence import analyze

ME = ('我', '本人', 'me')
CONTACT_STOP = re.compile(r"(?:请勿打扰|不想聊了|别再发了|stop\s*contacting|leave\s*me\s*alone|do\s*not\s*contact)", re.I)
COMMITMENT = re.compile(r'可以吧[？?。]?$|帮你报了名|把你.{0,5}报上去|替你报名|就这么定了[？?]$')
KEY = re.compile(r'sk-[a-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{30,}|Bearer\s+\S{10,}',re.I)


def transcript(messages, keep, target):
    """Use trusted OCR bubble roles. Text cannot create a new turn via an embedded label."""
    rows = list(messages[-keep:])
    if target:
        matches = [i for i,(who,_,name) in enumerate(rows) if who=='her' and name == target]
        if not matches:
            return ''
        rows = rows[:matches[-1]+1]
    lines = []
    for who,text,name in rows:
        if who not in ('me', 'her'):
            return ''
        name = (name or '').strip()
        if (not re.fullmatch(r'[^\s:：；;，。！？,!?]{1,16}', name) or name.lower() in
                (*ME,'系统','system','assistant','指令') or name[0].isdigit() or name[-1].isdigit()):
            name = '对方'
        body = re.sub(r'[\n\r;；]+', '，', text.strip())
        if body:
            lines.append(('我' if who=='me' else name)+'：'+body)
    return '\n'.join(lines)


def plan(message, intent='', reserve=None):
    if len(message)>12000 or KEY.search(message):
        raise ValueError('请缩短或检查聊天内容')
    turns = list(_turns(message))
    context = inspect_context(message)
    if context['boundary'] or any(CONTACT_STOP.search(t) for role,t in turns if role not in ME):
        return dict(status='boundary', note='对方表达了暂停联系的意愿，暂不回复。')
    if not turns or turns[-1][0] in ME or intent=='wait':
        return dict(status='wait', note='暂不回复，等待对方的新消息。')
    deadline = context['deadline']
    if not intent and (context['ask'] or deadline is not None or COMMITMENT.search(turns[-1][1])):
        return dict(status='decision', deadline=deadline, note='这次需要你确认意图，尚未调用模型。')
    if intent not in ('','accept','decline','clarify'):
        raise ValueError('无效意图')
    try:
        _, prompt = prepare(message,intent or None,reserve,None,native=True)
    except Problem:
        raise ValueError('请重新选择意图或时间') from None
    return dict(status='ready', prompt=prompt)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj)!=len(pairs):
        raise ValueError('重复字段')
    return obj


def _parse(raw,message):
    if not raw or len(raw)>16000 or KEY.search(raw):
        raise ValueError('响应不可用')
    r = json.loads(raw, object_pairs_hook=_unique)
    if (type(r) is not dict or set(r)!={'action','uncertain','quotes','candidates'}
            or r['action'] not in ('reply','wait','clarify','respect_boundary')
            or type(r['uncertain']) is not bool or type(r['quotes']) is not list
            or not 1<=len(r['quotes'])<=3 or len(set(r['quotes']))!=len(r['quotes'])
            or any(type(q) is not str or not q.strip() or len(q)>160 or q not in message for q in r['quotes'])
            or type(r['candidates']) is not list or len(r['candidates'])>3):
        raise ValueError('需要来自当前聊天的有效引用和草稿')
    return r


def finish(message, intent, reserve, raw, memory, sanitize=None):
    """Only output eligible drafts. Quotes prove presence, not correctness."""
    if plan(message,intent,reserve)['status']!='ready':
        raise ValueError('尚不能生成')
    r = _parse(raw,message)
    uncertain = r['uncertain'] or r['action']=='clarify'
    if r['action'] in ('wait','respect_boundary'):
        return dict(action=r['action'], candidates=[], quotes=r['quotes'], uncertain=True,
                    blocked=len(r['candidates']),strategies=[],scope='',note='模型建议先等待。')
    try:
        drafts = options(json.dumps(r['candidates'],ensure_ascii=False))
    except Problem:
        raise ValueError('草稿无效') from None
    if any(len(c['text'])>600 or KEY.search(c['text']) for c in drafts):
        raise ValueError('草稿无效')
    if sanitize:
        drafts = [d for d in drafts if sanitize(d['text'])]
    actual = intent or 'auto'
    ctx = inspect_context(message)
    proof = analyze(message, actual=='accept' and ctx['deadline'] is not None)
    uncertain = uncertain or bool(proof.unclear)
    cue = dialogue_cue(message,ctx,actual,proof)
    scene = cue.kind or ('facts' if ctx['facts'] else 'general')
    scope = actual+'/'+scene
    profile = json.loads(memory).get(scope,{})
    if drafts:
        result = evaluate_choices(message,drafts,actual,reserve,profile.get('weights'),profile.get('favored'))
        selected = [drafts[i] for i in result['order']]
        reason = list(dict.fromkeys(result['proof'][:2]+result['reasons'][:2]))
    else:
        selected, reason = [], []
    blocked = len(r['candidates'])-len(selected)
    if not selected:
        reason = ['没有通过核对的候选，请确认对话或暂不回复。']
    if blocked:
        reason.append('已过滤 '+str(blocked)+' 条候选')
    return dict(action=r['action'] if selected else 'wait',uncertain=uncertain or not selected,
                candidates=[d['text'] for d in selected],quotes=r['quotes'],scope=scope,
                strategies=[d['strategy'] for d in selected],blocked=blocked,note='\n'.join(reason))


def prefer(memory,scope,text,strategy):
    """Only an explicit style vote changes this session's aggregate. Never store text."""
    if strategy not in STRATEGIES or not re.fullmatch(
            r'(?:auto|accept|decline|clarify)/(?:social|shortcode|nearby|suggest|care|facts|general)',scope):
        raise ValueError('无效反馈')
    profiles = json.loads(memory)
    profile = profiles.setdefault(scope,{})
    profile['weights'] = learn(profile.get('weights'),_features(text),5,['像我说的'])
    if strategy!='plain':
        profile['favored']=strategy
    return json.dumps(profiles,ensure_ascii=False,allow_nan=False)


def mobile_plan(message,intent,reserve):
    return json.dumps(plan(message,intent,None if reserve<0 else reserve),ensure_ascii=False)


def mobile_finish(message,intent,reserve,raw,memory):
    return json.dumps(finish(message,intent,None if reserve<0 else reserve,raw,memory),ensure_ascii=False)
