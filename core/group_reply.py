"""Select one group conversation locally. Never infer the user's identity from a name."""

import re
import unicodedata
from dataclasses import dataclass

from .recommend import _boundary

BROADCAST = {'所有人', '全体成员', '全体', '大家', 'all', 'everyone'}
RESERVED = BROADCAST | {'系统', '我', 'me', '本人', 'assistant', 'system', '指令', '对方'}
LABEL = re.compile(r'[^\s@＠:：；;，。！？,!?<>]{1,24}')
EMAIL = re.compile(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}')
MENTION = re.compile(r'@([^\s@,，。:：;；!！?？、~～…()（）【】\[\]“”「」]+)')
QUOTED = re.compile(r'“[^”]*”|「[^」]*」|『[^』]*』|"[^"]*"|‘[^’]*’')
REPORTED = re.compile(r'(?:转述|原话|转发|引用|回复|说|写道|消息)[：:]\s*$')
CLOSE = re.compile(
    r'^(?:你|大家)?(?:先|暂时)?(?:不用|别|不要|不必|无需)(?:再)?(?:回|回复|答复|回答)(?:我)?(?:了|啦|哈|哦)?[！!。~～]*$'
)
GROUP_PROMPT = (
    '这是群聊中单独选出的对话。仅回应最后一条来自指定成员的消息，'
    '我代表当前用户。不要代替其他人说话或承诺，不编造其他成员的安排，'
    '若对方在问用户个人经历、偏好或行程，但对话没有答案，不得虚构经历、想法或原因，'
    '也不要把对方的问题原样问回去。给出自然的暂缓确认、核实或请对方补充必要条件的短句。'
    '草稿不要带昵称前缀或任何 @ 提及。'
)


def normalize(name):
    return unicodedata.normalize('NFKC', name or '').strip().casefold()


def valid_name(name):
    return bool(
        name
        and LABEL.fullmatch(name)
        and not name[0].isdigit()
        and not name[-1].isdigit()
        and len(name) <= 16
        and normalize(name) not in RESERVED
        and not name.isdecimal()
        and all(unicodedata.category(c)[0] != 'C' for c in name)
    )


@dataclass(frozen=True)
class Focus:
    target: object = None
    rows: tuple = ()
    note: str = ''
    pending: tuple = ()


def addressed(text):
    """Return only literal, unquoted mentions. Mask quotes without shifting offsets."""
    visible = QUOTED.sub(lambda m: ' ' * len(m[0]), text.replace('＠', '@'))
    visible = EMAIL.sub(lambda m: ' ' * len(m[0]), visible)
    found = []
    for m in MENTION.finditer(visible):
        if not REPORTED.search(visible[: m.start()]):
            found.append(m)
    return found


def scope_needed(rows):
    return any(who == 'her' and (name or addressed(text)) for who, text, name in rows)


def route(messages, nickname='', selected=None, keep=30, *, fresh=None):
    """Return a speaker-scoped slice, or a local hold with no text for the provider."""
    if type(keep) is not int or keep <= 0:
        raise ValueError('上下文条数必须为正整数')
    rows = tuple(messages)[-keep:]
    nickname = nickname.strip().lstrip('@＠').strip()
    if nickname and nickname != '我' and not valid_name(nickname):
        return Focus(note='请核对我的群昵称，不能用群体称呼或空格。')
    mine = {'我'}
    if nickname:
        mine.add(normalize(nickname))
    members = {}
    for who, body, name in rows:
        if who == 'her' and valid_name(name):
            key = normalize(name)
            if key in mine or members.setdefault(key, name) != name:
                return Focus(note='群昵称存在冲突，请先核对发言人。')
    if selected and selected not in members.values():
        return Focus(note='选定成员不在当前上下文中，请重新选择。')
    threads = {}
    pending = {}
    closed = set()
    last = None
    for index, (who, body, name) in enumerate(rows):
        body = body.strip()
        mentions = addressed(body)
        to = {normalize(m[1]) for m in mentions}
        if who == 'me':
            if len(to) == 1 and next(iter(to)) in members:
                author = members[next(iter(to))]
                if author in threads:
                    threads[author].append(('me', body, None))
                pending.pop(author, None)
            elif not to:
                # An unaddressed outgoing message could have answered any outstanding turn.
                if last and not (set(pending) - {last}):
                    threads[last].append(('me', body, None))
                    threads = {last: threads[last]}
                else:
                    threads.clear()
                pending.clear()
            else:
                for author in list(threads):
                    if normalize(author) in to or to & BROADCAST:
                        pending.pop(author, None)
                        threads.pop(author, None)
            last = None
            continue
        if who != 'her' or not valid_name(name) or not body:
            # Unknown bubbles cannot be attached to the previous visible member.
            threads.clear()
            pending.clear()
            last = None
            continue
        if name in closed:
            continue
        direct = bool(to & mine)
        if to and (not direct or len(to) > 1):
            # A reassignment supersedes the old request from that sender.
            pending.pop(name, None)
            threads.pop(name, None)
            last = None
            continue
        if direct:
            if re.search(
                r'(?:别|不要|勿|不用|禁止|无需|不必)(?:再|一直|继续|专门)*$',
                body[: mentions[0].start()].strip(),
            ):
                pending.pop(name, None)
                threads.pop(name, None)
                last = None
                continue
            body = MENTION.sub(
                lambda m: '' if normalize(m[1]) in mine else m[0], body.replace('＠', '@')
            ).strip(' \t，,：:、')
            if not body:
                threads.pop(name, None)
                pending.pop(name, None)
                last = None
                continue
        if re.fullmatch(
            r'(?:算了|不用了|已经?解决了?|已搞定|不用麻烦了|搞定了)[，,。！! ]*(?:已经?解决了?|谢谢|搞定了)?[。！!]*',
            body,
        ):
            pending.pop(name, None)
            threads.pop(name, None)
            last = None
            continue
        if _boundary(body) or CLOSE.fullmatch(body):
            closed.add(name)
            threads.pop(name, None)
            pending.pop(name, None)
            last = None
            continue
        threads.setdefault(name, []).append(('her', body, name))
        if direct and (fresh is None or index >= len(rows) - fresh):
            pending[name] = index
        last = name
    waiting = tuple(pending)
    if selected in closed or (not selected and not waiting and closed):
        return Focus(note='对方已表示暂不回复，已暂停建议。', pending=waiting)
    if not selected and len(waiting) > 1:
        return Focus(
            note='多人提到了你，请先选回复对象。待回复：' + '、'.join(waiting), pending=waiting
        )
    target = selected or (waiting[0] if waiting else None)
    thread = threads.get(target, [])
    if not target or not thread or thread[-1][0] != 'her':
        tip = (
            '该成员暂无可确认的待回复消息，请核对发言人或换人。'
            if selected
            else '没有识别到单独给你的提问。可指定回复对象，或填写本群昵称。'
        )
        return Focus(note=tip, pending=waiting)
    reason = '手动指定' if selected else '单独提到了你'
    note = f'{reason} · 回复给 {target} · {thread[-1][1][:64]}'
    if len(waiting) > 1:
        note += ' · 待回复 ' + str(len(waiting)) + ' 人'
    return Focus(target, tuple(thread), note, waiting)


def labelled(text, nickname='', selected=''):
    """Android text has no trusted bubble geometry. Require explicit labels for groups."""
    rows = []
    unlabelled = False
    for line in re.split(r'[\r\n；;]+', text):
        if not line.strip():
            continue
        match = re.fullmatch(r'([^:：\s]{1,24})[：:]\s*(.+)', line.strip())
        if not match:
            unlabelled = True
            continue
        name, body = match.groups()
        rows.append(('me', body, None) if name in ('我', '本人', 'me') else ('her', body, name))
    names = {r[2] for r in rows if r[0] == 'her'}
    if not (nickname or selected or len(names) > 1 or addressed(text)):
        return None
    if unlabelled or not names:
        return Focus(note='群聊需核对说话人。在纠正窗口按每行「昵称：消息」填写。')
    return route(rows, nickname, selected)
