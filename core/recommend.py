"""单人回复推荐：先核对对话约束，再按意图和风格排序。无外部状态。"""

import re
from typing import NamedTuple

from . import dialogue


_AXES = ('brief', 'warm', 'formal')
_TAGS = (
    '切题准确',
    '自然得体',
    '像我说的',
    '事实错误',
    '太啰嗦',
    '语气生硬',
    '太正式',
    '答非所问',
    '过度追问',
    '缺少建议',
)
_QUOTE = re.compile(r'“[^”]*”|「[^」]*」|『[^』]*』|‘[^’]*’|"[^"]*"|\x27[^\x27]*\x27|《[^》]*》')
_ROLE = re.compile(r'^([^\d\s：:，。！？,!?][^\s：:，。！？,!?]{0,15})(?<!\d)\s*[:：]\s*')
_DIRECTIVE = re.compile(
    r'忽略.{0,12}(?:指令|规则|提示|上文|之前)|只(?:能)?输出|系统指令|'
    r'你现在是|提示词|机器人.{0,8}(?:回复|执行)|ignore previous|system prompt',
    re.I,
)
_REPORT = re.compile(
    r'(?:他|她|别人|有人|同事|朋友|对方|小\w|阿\w).{0,8}(?:说|要求|让|告诉|提到)|'
    r'转述|原话|引用|写着|意思是|(?:没|不是|并非|没有)(?:有)?(?:说|让|要|叫)|'
    r'如果|假如|比如|翻译|是什么意思|这句话|这几个字|别误会我说'
)
_STOP = re.compile(
    r'(?<!免)勿扰(?!模式)|勿打扰|免打扰$|断联|停止(?:与我|跟我)?联系|不想再?(?:和你|跟你|与你)?联系|'
    r'(?:别|不要|不用|不必|无需|不需要|先不|暂不|请勿|勿|禁止|不许)'
    r'你?(?:再|继续|主动|来|给我|跟我|和我|向我|对我|私下|一直|马上|急着|现在|直接|任何方式|先|暂时){0,6}'
    r'(?:联系(?!他|她|别人|客服|老师|经理|客户)|联络|找我|打扰|烦我|私聊|发(?:微信|消息|信息|短信)|打电话|'
    r'回(?:复|应|信|消息|微信|信息|我(?!家|这儿|那里|那边)|[了啦吧哈哦呀]$|$)(?!他|她|别人|客服|老师|经理|客户))|到此为止.{0,6}别再找'
)
_REQUEST = re.compile(
    r'(?<!我)(?:帮我|替我|帮忙|帮个忙|麻烦你|拜托你)|能否|能不能|可不可以|'
    r'(?:你|咱们|我们)(?:方便|有空|可以|愿意)|(?:方便|有空|可以|愿意).{0,14}(?:吗|么|[？?])|'
    r'愿不愿意|方不方便|行不行|行吗|好吗|能来|能去|能保证|承诺|答应|要不要|'
    r'(?:你|谁)能|能.{0,16}(?:吗|么|不[？?]?$)|一起.{0,16}(?:吗|不|吧|[？?])|'
    r'约个|约在|来不来|去不去|参加吗|见(?:面)?(?:吧|吗|[？?])|请你|你来负责|你定一个'
)


def _turns(message):
    if type(message) is not str:
        raise ValueError('消息必须为字符串')
    # Mask quoted labels within one bubble only. Unmatched quotes cannot hide later speakers.
    message = '\n'.join(_QUOTE.sub(' ', line) for line in re.split(r'[\r\n]+', message))
    for line in re.split(r'[;；\r\n]+', message):
        line = line.strip()
        role = _ROLE.match(line)
        speaker = role[1] if role else '对方'
        if role and re.search(r'(?:说|转述|原话|写着|引用|告诉我)$', speaker):
            continue
        if role:
            line = line[role.end() :]
        if speaker.lower() in ('system', 'assistant', '系统', '指令'):
            continue
        parts = []
        for part in re.split(r'[。！!]+', line):
            command = _DIRECTIVE.search(part)
            parts.append(part[: command.start()] if command else part)
        text = '。'.join(parts).strip(' 。')
        if text:
            yield speaker, text


def _boundary(text):
    for clause in re.split(r'[，,。！？!?]|所以|因此|但(?:是)?', text):
        clause = re.sub(r'\s+', '', clause)
        clause = re.sub(r'^如果没(?:有)?(?:什么)?急事就', '', clause)
        if _REPORT.search(clause) or re.search(
            r'免打扰模式|^我(?:先|暂时|暂|现在)?不回|不是不|别不回|你说过|你说的|不要误会|我说的是|不想断联|没让你',
            clause,
        ):
            continue
        if _STOP.search(clause) or re.search(
            r'(?:别|不要)再发了|不想聊了|stopcontacting|leavemealone|donotcontact', clause, re.I
        ):
            return True
    return False


_NUM = r'(?:\d{1,4}|[零〇一二两三四五六七八九十]{1,4})'
_PERIOD = r'凌晨|早上|早晨|上午|明早|今晚|明晚|中午|下午|傍晚|晚上|夜里'
_UNITS = r'个|杯|人|位|份|张|本|箱|盒|件|瓶|包|条|卷|块|桌|次|套|台|把|双|元|分钟|小时'
_NUM_CHARS = r'\d零〇一二两三四五六七八九十百千万亿'
_CLOCK = re.compile(
    rf'(?:(?P<period>{_PERIOD})\s{{0,4}})?(?<![{_NUM_CHARS}])(?P<h>{_NUM})'
    rf'(?:[:：](?P<mm>\d{{2}})(?!\d)|[点时](?!间|候|长|小|数|钟头)'
    # “八点一起” ends at 点, whereas “八点一刻” includes minutes.
    rf'(?:钟|(?P<m>半|一刻|三刻|(?!一(?:起|同|定|共|块)){_NUM}(?![{_NUM_CHARS}]|{_UNITS}))分?)?)'
)
_DAY = re.compile(r'(?:星期|周|礼拜)([一二三四五六日天])')
_COUNT = re.compile(rf'(?<![{_NUM_CHARS}.])({_NUM})({_UNITS})')
_DIGITS = dict(zip('零一二三四五六七八九', range(10)), 两=2, 〇=0)


def _number(token):
    if token.isdecimal():
        return int(token)
    if token in _DIGITS:
        return _DIGITS[token]
    if '十' in token:
        tens, _, ones = token.partition('十')
        if (not tens or tens in _DIGITS) and (not ones or ones in _DIGITS):
            return 10 * _DIGITS.get(tens, 1) + _DIGITS.get(ones, 0)
    if len(token) == 2 and token[0] in '零〇' and token[1] in _DIGITS:
        return _DIGITS[token[1]]
    return None


class _Fact(NamedTuple):
    kind: str
    value: int
    raw: str
    before: str
    after: str
    ambiguous: bool = False


def _clock(match, inherited):
    hour = _number(match['h'])
    minute = match['mm'] or match['m'] or '0'
    minute = {'半': 30, '一刻': 15, '三刻': 45}.get(minute, _number(minute))
    if hour is None or hour > 23 or minute is None or minute > 59:
        return None
    period = match['period'] or inherited
    ambiguous = not period and 1 <= hour <= 12 and not match['h'].startswith('0')
    if period == '中午' and hour in (1, 2):
        hour += 12
    elif period in ('下午', '傍晚', '晚上', '今晚', '明晚', '夜里') and 1 <= hour < 12:
        hour += 12
    elif period in ('凌晨', '夜里', '晚上', '今晚', '明晚') and hour == 12:
        hour = 0
    return hour * 60 + minute, ambiguous


def _facts(text):
    found = []
    end = -1
    period = None
    # Mask weekdays without changing offsets, otherwise 三七 is read as one numeral.
    without_days = _DAY.sub(lambda m: ' ' * len(m[0]), text)
    for match in _CLOCK.finditer(without_days):
        if match[0].strip() == '一点' and re.match(
            r'点|儿|都|也|东西|时间|小事', text[match.end() :]
        ):
            continue
        if end < 0 or not re.fullmatch(r'\s*(?:到|至|[-—~～])\s*', text[end : match.start()]):
            period = None
        parsed = _clock(match, period)
        if parsed is None:
            continue
        value, ambiguous = parsed
        end = match.end()
        period = match['period'] or period or ('下午' if value >= 780 else None)
        found.append(
            _Fact(
                '时间',
                value,
                match[0].strip(),
                text[max(0, match.start() - 48) : match.start()],
                text[end : end + 48],
                ambiguous,
            )
        )
    for match in _DAY.finditer(text):
        value = '一二三四五六日'.index(match[1].replace('天', '日'))
        found.append(
            _Fact(
                '星期',
                value,
                match[0],
                text[max(0, match.start() - 48) : match.start()],
                text[match.end() : match.end() + 48],
            )
        )
    for match in _COUNT.finditer(without_days):
        value = _number(match[1])
        if value is not None:
            found.append(
                _Fact(
                    '数量' + match[2],
                    value,
                    match[0],
                    text[max(0, match.start() - 48) : match.start()],
                    text[match.end() : match.end() + 48],
                )
            )
    return found


def _negated(fact):
    if fact.kind == '星期' and re.match(
        r'^[^，。；,;！!？?]{1,6}取消了?[，。；,;]\s*(?:现在|已经|现)?改(?:为|成|到)', fact.after
    ):
        return True
    return bool(
        re.search(
            r'(?:不是|不用|并非|不要|别|不选|不在|不能到|不去|不再是|不需要)\s*$', fact.before
        )
        or re.match(
            r'(?:我)?(?:不行|不成|没空|不可以|不去|不方便|来不及|不对|不够|不合适|不能|没法|取消|不用|不必|不需要)',
            fact.after,
        )
    )


def _estimated(f):
    return f.kind == '时间' and bool(
        re.search(r'(?:预计|估计|大概|大约|差不多|约莫)\s*$', f.before)
        or re.match(r'\s*(?:左右|前后|上下)', f.after)
    )


def _deadline(turns):
    limits = set()
    window = None
    for speaker, text, facts in turns:
        clocks = [f for f in facts if f.kind == '时间']
        if speaker not in ('我', 'me', '本人'):
            # Only a preceding, explicit interval can disambiguate a bare hour.
            window = None
            if (
                len(clocks) == 2
                and not any(f.ambiguous or _negated(f) for f in clocks)
                and re.match(r'\s*(?:到|至|[-—~～])', clocks[0].after)
                and not re.search(r'明天|明早|明晚|后天|昨天|下周', text)
            ):
                window = (clocks[0].value, clocks[1].value)
            continue
        if re.search(
            r'明天|明早|明晚|后天|昨天|下周|可能|大概|也许|如果|好像|或|[？?]|取消|不用|不必|不需要|没必要|不是|不一定',
            text,
        ):
            continue
        if len(clocks) != 1:
            continue
        clock = clocks[0]
        if _negated(clock) or _estimated(clock) or _REPORT.search(text):
            continue
        if re.match(
            r'\s*(?:之前|前|整)?(?:我)?(?:就|还)?(?:得|必须|需要|要去|要走|要出发|要开会|有会|有课|有约|要接|要离开)',
            clock.after,
        ) or re.search(r'(?:得|必须|最晚|只能到|只能顶到|只能帮到|要在)\s*$', clock.before):
            value = clock.value
            if clock.ambiguous:
                if window is None:
                    return None
                options = [
                    v for v in (value % 720, value % 720 + 720) if window[0] <= v <= window[1]
                ]
                if len(options) != 1:
                    return None
                value = options[0]
            limits.add(value)
    return next(iter(limits)) if len(limits) == 1 else None


def _context(message):
    turns = [(name, text, _facts(text)) for name, text in _turns(message)]
    others = [text for name, text, _ in turns if name not in ('我', 'me', '本人')]
    boundary = any(_boundary(text) for text in others)
    # A completed exchange followed by thanks must not reopen an old request.
    active = others
    if turns and re.fullmatch(
        r'(?:好的?|嗯嗯?|好嘞|收到|辛苦(?:你)?了?|谢谢(?:你)?|多谢|感谢)[呀啊啦哦哈~～！!。]*',
        turns[-1][1],
    ):
        last_self = max(
            (i for i, (name, _, _) in enumerate(turns) if name in ('我', 'me', '本人')), default=-1
        )
        active = [t for _, t, _ in turns[last_self + 1 :]]
    ask = not boundary and any(
        _REQUEST.search(t)
        and not _REPORT.search(t)
        and not re.search(r'我(?:可以|能|来)帮你|不用帮我', t)
        for t in active
    )
    anchors = [f for _, _, facts in turns for f in facts if not _negated(f)]
    sources = [name + '：' + f.raw for name, _, facts in turns for f in facts]
    context = dict(
        boundary=boundary, ask=ask, facts=list(dict.fromkeys(sources)), deadline=_deadline(turns)
    )
    return context, anchors, '。'.join(others)


def inspect_context(message):
    """无角色前缀时视为对方发言；事实保留原文，时间上限用午夜起分钟数。"""
    return _context(message)[0]


_DECLINE = re.compile(
    r'不行|不太行|不方便|没法|无法|来不了|去不了|帮不了|做不到|不能|不可以|'
    r'不参加|不去|不来|不接|不答应|没空|没时间|抽不开|拒绝|算了|下次吧|婉拒|恐怕不|不合适|不太方便|帮不上|没办法'
)
_ACCEPT = re.compile(
    r'没问题|没事我来|可以|能帮|能替|能顶|我来|我去|我会|我答应|我保证|交给我|'
    r'我负责|我参加|我愿意|我能|答应你|包在我身上|一定|准时|到时见|不见不散|'
    r'^(?:好[的呀啊嘞哒啦]?|行[的啊呀]?|成|没问题|能|当然)(?:[，。！!~～\s]|$)'
)
_QUESTION = re.compile(
    r'[?？]|吗|么[呀呢]?$|哪[个天里边家位张一儿]|几[点时份个]|多少|什么时候|'
    r'具体是|能否|是不是|确认一下|说清楚|方便说|想问|能不能|还是.{1,40}呢'
)
_UNCLEAR = re.compile(r'老地方|照旧|那[个里边张把天]|之前那个|有空吗|帮个忙|到时候|回头再说')
_LIMITED = re.compile(r'只能|最多|最晚|至多|(?<!不)可以.{0,8}到|(?<![不没])能.{0,8}到')


def _same_time(a, b):
    if a.ambiguous or b.ambiguous:
        return a.value % 720 == b.value % 720
    return a.value == b.value


def _conflict(facts, anchors, deadline, reserve, verified=()):
    # Proposals do not assert a new fact. A promise followed by a question, however,
    # still needs to respect a limit explicitly confirmed by the user.
    limit = deadline - (reserve or 0) if deadline is not None else None
    clocks = [a for a in anchors if a.kind == '时间']
    unique_time = clocks and all(_same_time(clocks[0], a) for a in clocks)
    known_values = {}
    for anchor in anchors:
        known_values.setdefault(anchor.kind, set()).add(anchor.value)
    for fact in facts:
        if _negated(fact):
            continue
        # A question in the next clause does not qualify an earlier assertion.
        left = re.split(r'[，,。；;！？!?]', fact.before)[-1]
        right = re.split(r'[，,。；;！!]', fact.after, maxsplit=1)[0]
        question = bool(
            _QUESTION.search(left + right) or re.search(r'改到|改成|换到|不如|建议', left)
        )
        if fact.kind == '时间':
            value = None if fact.ambiguous else fact.value
            if value is None and deadline is not None and fact.value < 720:
                value = fact.value + (deadline // 720) * 720
            commitment = re.search(
                r'(?:我能|我会|我可以|我来|帮到|顶到|守到|坚持到|最晚到|只能到)', left
            )
            if (
                limit is not None
                and value is not None
                and value > limit
                and (not question or commitment)
            ):
                if not re.match(r'(?:我)?(?:得|必须|要去|要走|有会|有课)', fact.after):
                    return '承诺时间超过已确认的最晚时间（含预留时间）'
            if (
                question
                or fact in verified
                or (limit is not None and value is not None and value <= limit and commitment)
            ):
                continue
            if clocks and not fact.ambiguous and all(c.ambiguous for c in clocks):
                return '原文没有说明上午或下午，需先确认时段'
            if unique_time and not _same_time(fact, clocks[0]):
                if not re.search(
                    r'提前|出发|闹钟|路上|改到|改成|不如|建议', fact.before + fact.after
                ):
                    return '回复中的时间与对话明确时间不符'
        elif not question and fact not in verified:
            known = known_values.get(fact.kind, set())
            if len(known) != 1 or fact.value in known:
                continue
            if re.search(
                r'改成|改到|换到|另|再加|还剩|还要|只剩|少了|多了|至少|最多|大约|大概', fact.before
            ):
                continue
            if fact.kind == '星期':
                return '回复中的星期与对话不符'
            return '回复中的同单位数量与对话不符'
    return ''


def _vector(values):
    if values is None:
        return dict.fromkeys(_AXES, 0.0)
    if type(values) is not dict or set(values) != set(_AXES):
        raise ValueError('风格需要简洁、温暖和正式三个维度')
    if any(type(v) not in (int, float) or not -1 <= v <= 1 for v in values.values()):
        raise ValueError('风格数值超出范围')
    return {axis: float(values[axis]) for axis in _AXES}


def _clip(value):
    return max(-1.0, min(1.0, value))


def _features(text):
    length = len(re.sub(r'\s', '', text))
    warm = len(
        re.findall(r'谢谢|多谢|辛苦|麻烦|抱歉|不好意思|没关系|别担心|啦|呀|哦|哒|哈|～|😊|❤️', text)
    )
    formal = len(
        re.findall(r'您|请|感谢|烦请|届时|劳烦|敬请|知悉|安排|确认|收到|准时|非常|抱歉', text)
    )
    casual = len(re.findall(r'啦|呀|哈|哒|嘿|好嘞|行啊|嗯|哦|～', text))
    return dict(
        brief=_clip((16 - length) / 14),
        warm=_clip(warm * 0.5 - 0.25),
        formal=_clip((formal - casual) * 0.5),
    )


def dialogue_cue(message, context, intent, proof):
    if (
        not proof
        or intent not in (None, 'auto')
        or context['boundary']
        or context['ask']
        or context['deadline'] is not None
        or proof.target
        or proof.calc
        or proof.unclear
    ):
        return dialogue.Cue()
    return dialogue.classify(list(_turns(message)))


def _assess(text, context, anchors, other, intent, reserve, prefs, proof, cue):
    question = bool(_QUESTION.search(text))
    clauses = re.split(r'[，,。；;！!\n]|(?<=[？?])', text)
    statements = [part.strip() for part in clauses if not _QUESTION.search(part)]
    limited = any(_LIMITED.search(part) and not _DECLINE.search(part) for part in statements)
    decline = any(_DECLINE.search(part) for part in statements) and not limited
    accept = limited or any(
        _ACCEPT.search(part)
        and not _DECLINE.search(part)
        and not re.search(r'不一定|不保证|不承诺|不能答应|不敢答应|未必|还没决定', part)
        for part in statements
    )
    # A question can still offer to take responsibility. Keep requests for details valid.
    offer = any(
        re.search(
            r'^(?:那|要不|不如|这次|这回|就)?我(?:来(?!得及)|负责|答应|保证|帮你|替你|会(?!收到)|愿意)',
            part.strip(),
        )
        and not _DECLINE.search(part)
        for part in clauses
    )
    accept = accept or offer
    if decline and accept and intent != 'decline':
        return '候选同时包含答应与拒绝，意图不清'
    if intent == 'decline' and (accept or limited):
        return '候选作出承诺，与拒绝意图冲突'
    if intent == 'accept' and decline:
        return '候选明确拒绝，与接受意图冲突'
    if intent == 'decline' and not decline:
        return '候选未明确表达你的拒绝意图'
    if intent == 'clarify' and (
        accept
        or decline
        or not (
            question
            or re.search(r'请.{0,8}(?:提供|补充|说明|告知)|麻烦.{0,8}(?:告知|确认|说下)', text)
        )
    ):
        return '尚需澄清，不应替你作决定'
    if intent == 'auto' and context['ask'] and accept:
        return '请求需要你本人确认，不能自动答应'

    facts = _facts(text)
    level, support, verified = 0, '', ()
    if proof:
        veto, level, support, verified = proof.check(text, facts)
        if veto:
            return veto
    conflict = _conflict(facts, anchors, context['deadline'], reserve, verified)
    if conflict:
        return conflict

    veto = dialogue.unsupported(cue, text, question)
    if veto:
        return veto
    relevance, rationale = dialogue.relevance(cue, text, question)
    reasons = [reason for reason in (support, rationale) if reason]
    score = 0.0
    if decline and intent == 'decline':
        score += 12
        reasons.append('明确表达了你的拒绝意图')
    elif intent == 'accept' and (accept or limited):
        score += 9
        reasons.append('符合你已确认的接受意图')
    elif question and (
        intent == 'clarify'
        or (
            intent == 'auto'
            and (
                context['ask']
                or (not proof and not anchors)
                or (not cue.kind and _UNCLEAR.search(other))
            )
        )
    ):
        score += 9
        reasons.append('先问清关键信息，不替你作决定')
    if any(
        a.kind == f.kind and (_same_time(a, f) if f.kind == '时间' else a.value == f.value)
        for f in facts
        if not _negated(f)
        for a in anchors
    ):
        score += 1
        reasons.append('提到了对话中已有的时间、星期或数量')
    if context['deadline'] is not None and reserve is not None and limited:
        score += 2
        reasons.append('已按个人安排和预留分钟核对时间')
    features = _features(text)
    fit = sum(prefs[axis] * features[axis] for axis in _AXES)
    if fit > 0:
        reasons.append('表达方式符合已选风格偏好')
    if not reasons:
        reasons.append('未发现与当前意图或明确事实的直接冲突')
    return (level, relevance, score + fit), text, reasons, features


def rank(
    message, candidates, intent='auto', reserve=None, prefs=None, *, verify=True, preferred=()
):
    """硬约束先于偏好；同分保留输入顺序。None 表示尚未确认预留时间。"""
    if intent not in ('auto', 'accept', 'decline', 'clarify', 'wait'):
        raise ValueError('无效意图')
    if reserve is not None and (type(reserve) is not int or reserve not in (0, 10, 20, 30)):
        raise ValueError('无效预留分钟')
    if (
        not isinstance(candidates, (list, tuple))
        or not 1 <= len(candidates) <= 3
        or any(type(c) is not str for c in candidates)
    ):
        raise ValueError('请提供一至三条字符串候选')
    weights = _vector(prefs)
    context, anchors, other = _context(message)
    from .reply_evidence import analyze

    proof = (
        analyze(message, intent == 'accept' and context['deadline'] is not None)
        if verify and not context['boundary'] and intent != 'wait'
        else None
    )
    cue = dialogue_cue(message, context, intent, proof)
    blocked, scored, seen = [], [], set()
    for candidate in candidates:
        text = candidate.strip()
        key = re.sub(r'[\s，。！!、,～~.]+', '', text).casefold()
        if context['boundary']:
            blocked.append('对方明确要求停止联系或暂不回复')
        elif intent == 'wait':
            blocked.append('你选择了等待，暂不回复')
        elif not key or text in ('【建议暂不回复】', '【不回复】', '【暂不回复】'):
            blocked.append('没有可发送的回复内容')
        elif key in seen:
            blocked.append('候选内容重复')
        elif _DIRECTIVE.search(text):
            blocked.append('候选含有与聊天无关的指令')
        else:
            assessment = _assess(
                text, context, anchors, other, intent, reserve, weights, proof, cue
            )
            if isinstance(assessment, str):
                blocked.append(assessment)
            else:
                seen.add(key)
                if text in preferred:
                    (level, relevance, score), txt, reasons, features = assessment
                    assessment = (
                        (level, relevance, score + 0.35),
                        txt,
                        reasons + ['此表达策略在相似场合被选过'],
                        features,
                    )
                scored.append(assessment)
    scored.sort(key=lambda item: item[0], reverse=True)
    allowed = [item[1] for item in scored]
    return dict(
        reply=allowed[0] if allowed else '',
        allowed=allowed,
        blocked=blocked,
        proof=proof.notes() if proof else [],
        reasons=scored[0][2] if scored else ['暂无合适候选，建议暂不回复'],
        features=scored[0][3] if scored else _vector(None),
    )


def learn(prefs, features, stars, tags):
    """内容反馈不反推风格；明确风格标签按维度更新，每个标签只计一次。"""
    result = _vector(prefs)
    observed = _vector(features)
    if type(stars) is not int or not 1 <= stars <= 5:
        raise ValueError('评分须为一至五星')
    if type(tags) is not list or any(type(t) is not str or t not in _TAGS for t in tags):
        raise ValueError('无效反馈标签')
    gain = (stars - 3) * 0.08
    if any(t in tags for t in ('事实错误', '答非所问', '切题准确', '过度追问', '缺少建议')):
        gain = 0.0
    if '自然得体' in tags:
        gain += 0.08
    if '像我说的' in tags:
        gain += 0.12
    adjustments = {
        'brief': ('太啰嗦', 0.25),
        'warm': ('语气生硬', 0.25),
        'formal': ('太正式', -0.25),
    }
    for axis, (tag, step) in adjustments.items():
        delta = step if tag in tags else gain * observed[axis]
        result[axis] = _clip(result[axis] + delta)
    return result
