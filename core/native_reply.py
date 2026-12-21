"""On-device dialogue flow. No transport, credential storage, database or network."""

import json
import re

from . import group_reply
from .cooperative import (
    STRATEGIES,
    Problem,
    evaluate_choices,
    normalize_drafts,
    prepare,
)
from .recommend import _features, _turns, dialogue_cue, inspect_context, learn
from .reply_evidence import analyze

ME = ('我', '本人', 'me')
COMMITMENT = re.compile(r'可以吧[？?。]?$|帮你报了名|把你.{0,5}报上去|替你报名|就这么定了[？?]$')
KEY = re.compile(r'sk-[a-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{30,}|Bearer\s+\S{10,}', re.I)


def transcript(messages, keep, target):
    """Use trusted OCR bubble roles. Text cannot create a new turn via an embedded label."""
    if type(keep) is not int or keep <= 0:
        raise ValueError('上下文条数必须为正整数')
    rows = list(messages[-keep:])
    if target:
        matches = [i for i, (who, _, name) in enumerate(rows) if who == 'her' and name == target]
        if not matches:
            return ''
        # A later outgoing bubble means the selected turn may already be answered.
        if any(who != 'her' for who, _, _ in rows[matches[-1] + 1 :]):
            return ''
        # Keep my answers only when the preceding incoming bubble was from this target.
        # Otherwise a deadline I gave someone else could survive the speaker filter.
        selected = []
        speaker = None
        for row in rows:
            if row[0] == 'her':
                speaker = row[2]
            elif row[0] != 'me':
                return ''
            if speaker == target:
                selected.append(row)
        rows = selected
    lines = []
    for who, text, name in rows:
        if who not in ('me', 'her'):
            return ''
        name = (name or '').strip()
        if (
            not re.fullmatch(r'[^\s:：；;，。！？,!?]{1,16}', name)
            or name.lower() in (*ME, '系统', 'system', 'assistant', '指令')
            or name[0].isdigit()
            or name[-1].isdigit()
        ):
            name = '对方'
        body = re.sub(r'[\n\r;；]+', '，', text.strip())
        if body:
            lines.append(('我' if who == 'me' else name) + '：' + body)
    return '\n'.join(lines)


def plan(message, intent='', reserve=None):
    if len(message) > 12000 or KEY.search(message):
        raise ValueError('请缩短或检查聊天内容')
    turns = list(_turns(message))
    context = inspect_context(message)
    if context['boundary']:
        return dict(status='boundary', note='对方表达了暂停联系的意愿，暂不回复。')
    if not turns or turns[-1][0] in ME or intent == 'wait':
        return dict(status='wait', note='暂不回复，等待对方的新消息。')
    deadline = context['deadline']
    if not intent and (context['ask'] or deadline is not None or COMMITMENT.search(turns[-1][1])):
        return dict(status='decision', deadline=deadline, note='这次需要你确认意图，尚未调用模型。')
    if intent not in ('', 'accept', 'decline', 'clarify'):
        raise ValueError('无效意图')
    try:
        _, prompt = prepare(message, intent or None, reserve, None, native=True)
    except Problem:
        raise ValueError('请重新选择意图或时间') from None
    if len(turns) >= 2 and turns[-2][0] == turns[-1][0]:
        prompt += (
            '同一成员连续发言时，请结合前面的提问和后续补充，合并回应仍未解决的问题。'
            '明确更正以最新消息为准，已撤销的请求不要继续答应。'
        )
    return dict(status='ready', prompt=prompt)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('重复字段')
    return obj


def _valid_quotes(quotes, message):
    """Check types before deduplication so malformed lists fail validation cleanly."""
    if type(quotes) is not list or not 1 <= len(quotes) <= 3:
        return False
    seen = set()
    for quote in quotes:
        if (
            type(quote) is not str
            or not quote.strip()
            or len(quote) > 160
            or quote not in message
            or quote in seen
        ):
            return False
        seen.add(quote)
    return True


def _parse(raw, message):
    if type(raw) is not str or not raw or len(raw) > 16000 or KEY.search(raw):
        raise ValueError('响应不可用')
    try:
        result = json.loads(raw, object_pairs_hook=_unique)
    except RecursionError:
        raise ValueError('响应层级过深') from None
    if (
        type(result) is not dict
        or set(result) != {'action', 'uncertain', 'quotes', 'candidates'}
        or result['action'] not in ('reply', 'wait', 'clarify', 'respect_boundary')
        or type(result['uncertain']) is not bool
        or not _valid_quotes(result['quotes'], message)
        or type(result['candidates']) is not list
        or len(result['candidates']) > 3
    ):
        raise ValueError('需要来自当前聊天的有效引用和草稿')
    return result


def finish(message, intent, reserve, raw, memory, sanitize=None):
    """Only output eligible drafts. Quotes prove presence, not correctness."""
    if plan(message, intent, reserve)['status'] != 'ready':
        raise ValueError('尚不能生成')
    r = _parse(raw, message)
    uncertain = r['uncertain'] or r['action'] == 'clarify'
    if r['action'] in ('wait', 'respect_boundary'):
        return dict(
            action=r['action'],
            candidates=[],
            quotes=r['quotes'],
            uncertain=True,
            blocked=len(r['candidates']),
            strategies=[],
            scope='',
            note='模型建议先等待。',
        )
    try:
        drafts = normalize_drafts(r['candidates'])
    except Problem:
        raise ValueError('草稿无效') from None
    if any(len(c['text']) > 600 or KEY.search(c['text']) for c in drafts):
        raise ValueError('草稿无效')
    if sanitize:
        drafts = [d for d in drafts if sanitize(d['text'])]
    # The model may narrow an automatic reply to a question, never override a user decision.
    actual = intent or ('clarify' if r['action'] == 'clarify' else 'auto')
    ctx = inspect_context(message)
    proof = analyze(message, actual == 'accept' and ctx['deadline'] is not None)
    uncertain = uncertain or bool(proof.unclear)
    cue = dialogue_cue(message, ctx, actual, proof)
    scene = cue.kind or ('facts' if ctx['facts'] else 'general')
    scope = actual + '/' + scene
    profile = json.loads(memory).get(scope, {})
    if drafts:
        result = evaluate_choices(
            message, drafts, actual, reserve, profile.get('weights'), profile.get('favored')
        )
        selected = [drafts[i] for i in result['order']]
        priority = [s for s in result['proof'] if s.startswith(('本轮依据', '本机计算'))]
        if proof.unclear:
            priority.insert(0, proof.unclear)
        reason = list(dict.fromkeys((priority + result['proof'])[:2] + result['reasons'][:2]))
    else:
        selected, reason = [], []
    blocked = len(r['candidates']) - len(selected)
    if not selected:
        reason = ['没有通过核对的候选，请确认对话或暂不回复。']
    if blocked:
        reason.append('已过滤 ' + str(blocked) + ' 条候选')
    return dict(
        action=r['action'] if selected else 'wait',
        uncertain=uncertain or not selected,
        candidates=[d['text'] for d in selected],
        quotes=r['quotes'],
        scope=scope,
        strategies=[d['strategy'] for d in selected],
        blocked=blocked,
        note='\n'.join(reason),
    )


def prefer(memory, scope, text, strategy):
    """Only an explicit style vote changes this session's aggregate. Never store text."""
    if strategy not in STRATEGIES or not re.fullmatch(
        r'(?:auto|accept|decline|clarify)/(?:social|shortcode|nearby|suggest|care|facts|general)',
        scope,
    ):
        raise ValueError('无效反馈')
    profiles = json.loads(memory)
    profile = profiles.setdefault(scope, {})
    profile['weights'] = learn(profile.get('weights'), _features(text), 5, ['像我说的'])
    if strategy != 'plain':
        profile['favored'] = strategy
    return json.dumps(profiles, ensure_ascii=False, allow_nan=False)


def focused_plan(message, intent, reserve, focus):
    if focus and not focus.target:
        return dict(status='wait', note=focus.note)
    data = plan(message, intent, reserve)
    if focus:
        data['target'] = focus.target
        data['note'] = focus.note + '\n' + data.get('note', '')
        if 'prompt' in data:
            data['prompt'] += group_reply.GROUP_PROMPT
    return data


def focused_finish(message, intent, reserve, raw, memory, target=None, sanitize=None):
    # Destination mentions are inserted locally after the user approves a candidate.
    def allowed(text):
        if target and re.search(r'[@＠]', text):
            return False
        return sanitize(text) if sanitize else True

    result = finish(message, intent, reserve, raw, memory, allowed)
    if target:
        result['note'] = '回复给 ' + target + '\n' + result['note']
    return result


def mobile_plan(message, intent, reserve, nickname='', selected=''):
    if len(message) > 12000 or KEY.search(message):
        raise ValueError('请检查聊天内容')
    focus = group_reply.labelled(message, nickname, selected)
    if focus:
        message = transcript(focus.rows, 30, None)
    data = focused_plan(message, intent, None if reserve < 0 else reserve, focus)
    if focus and focus.target:
        data['chat'] = message
    return json.dumps(data, ensure_ascii=False)


def mobile_finish(message, intent, reserve, raw, memory, target=''):
    return json.dumps(
        focused_finish(message, intent, None if reserve < 0 else reserve, raw, memory, target),
        ensure_ascii=False,
    )
