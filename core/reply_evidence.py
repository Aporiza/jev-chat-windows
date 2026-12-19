"""Bounded, auditable Chinese fact checks for the text recommendation experiment.

No references, scene labels, learned preferences, model-supplied evidence or external
state are used to decide whether a statement has support.
"""

from dataclasses import dataclass, field
import re

from .recommend import (
    _NUM,
    _facts,
    _number,
    _turns,
    _negated,
    _same_time,
    _Fact,
    _estimated,
    _QUESTION,
    _REPORT,
)

UNCERTAIN = re.compile(
    r'暂定|可能|待定|未定|也许|大概|不一定|如果|假如|还没确定|要不|似乎|听说|没定|不确定'
)
UPDATE = re.compile(r'改到|改在|改成|改为|调整到|改至|改期到|推迟到')
QUERY = re.compile(
    r'几点|哪天|周几|星期几|什么时间|什么时候|多少钱|多少[杯人位份张本箱盒件瓶包条卷块桌次套台把双元]?|几[杯人位份张本箱盒件瓶包条卷块桌次套台把双元]'
)
CLAUSE = re.compile(r'[，,。！!?？；;\n]+')
PERSONAL = re.compile(r'我(?:是|在)([\u4e00-\u9fff]{1,6}队)(?:的|$)')


def _match(a, b):
    return a.kind == b.kind and (_same_time(a, b) if a.kind == '时间' else a.value == b.value)


# Only full event names, never generic words like 年检 or 彩排 in isolation.
_ALIASES = {
    '机动车年检': '验车',
    '汽车年检': '验车',
    '车辆年检': '验车',
    '车辆年审': '验车',
    '回程航班': '返程航班',
    '返程飞机': '返程航班',
    '回程飞机': '返程航班',
    '答辩预演': '答辩彩排',
    '毕业照拍摄': '拍毕业照',
    '拍摄毕业照': '拍毕业照',
    '归还图书': '还书',
    '归还书籍': '还书',
}


def _subject(t):
    t = re.sub(r'^(?:请问|再确认一下|现在|那|这次|明天|今天|原定|到底|所以)', '', t.strip())
    t = re.sub(
        rf'(?:定在|安排在|(?<!彩)排在|原定|{UPDATE.pattern}|需要|到底|要|是|在|有|印|的)+$', '', t
    )
    return _ALIASES.get(t, t)


@dataclass
class Source:
    speaker: str
    turn: int
    clause: str
    topic: str
    fact: _Fact
    state: str

    def label(self):
        return f'第{self.turn}轮 {self.speaker} · {self.clause[:64]}（{self.state}）'


def _ledger(turns):
    result = []
    for idx, (name, text) in enumerate(turns, 1):
        for part in re.split(r'[，,。！!]|(?<=[？?])', text):
            for f in _facts(part):
                topic = _subject(f.before)
                if (
                    not topic
                    and len(f.after) >= 2
                    and not re.search(r'到|分钟|小时|之前|以后|开始|结束|停止|[?？]', f.after)
                ):
                    topic = _subject(f.after.rstrip('啦呀了'))
                if topic == '我':
                    topic = name
                state = '陈述'
                if _negated(f) or '取消' in part:
                    state = '否定'
                elif (
                    _estimated(f)
                    or UNCERTAIN.search(part)
                    or _REPORT.search(part)
                    or re.search(r'吗|[？?]|要不要|能否', part)
                ):
                    state = '未确认'
                elif UPDATE.search(f.before):
                    state = '更新'
                    # A bare correction can refer only to a unique event in the
                    # immediately preceding utterance by the same speaker.
                    if not topic:
                        topics = {
                            s.topic
                            for s in result
                            if s.turn == idx - 1
                            and s.speaker == name
                            and s.fact.kind == f.kind
                            and s.state in ('陈述', '更新')
                        }
                        if len(topics) == 1:
                            topic = next(iter(topics))
                    # Supersede only explicit updates from the same source on the same subject.
                    for old in result:
                        if (
                            len(topic) >= 2
                            and old.topic == topic
                            and old.speaker == name
                            and old.fact.kind == f.kind
                            and old.state in ('陈述', '更新')
                        ):
                            old.state = '已失效'
                result.append(Source(name, idx, part, topic, f, state))
    return result


@dataclass
class Calculation:
    kind: str
    value: int
    equation: str
    alternatives: dict = field(default_factory=dict)
    ambiguous: bool = False

    def expected(self, fact):
        left = CLAUSE.split(fact.before)[-1]
        for pattern, value in self.alternatives.items():
            if re.search(pattern, left):
                return value
        return self.value


def _calculate(turns):
    # Compute only explicit, single-operation relationships. No eval, templates
    # supplied by third parties or guesses about a missing travel margin.
    text = '。'.join(t for _, t in turns)
    if (
        UNCERTAIN.search(text)
        or re.search(r'取消|不必|不用|不需要|不是|改到|跨天|次日|或是', text)
        or _REPORT.search(re.sub(rf'包写着(?={_NUM}人份)', '包', text))
    ):
        return
    facts = _facts(text)
    times = [f for f in facts if f.kind == '时间']
    mins = [f for f in facts if f.kind == '数量分钟']
    if any(_estimated(t) for t in times):
        return
    if len(times) == 1 and len(mins) == 1 and re.search(r'几点|何时|什么时候', text):
        t, m = times[0], mins[0]
        if (
            not re.search(r'(?:提前|预留|要留|得留|留出|至少留|留)$', m.before)
            or m.value > 180
            or not m.value
        ):
            return
        if re.match(r'[^，。]*[?？]', t.after) and not re.search(
            r'[?？]。(?:对|没错|是的|是啊)', text
        ):
            return
        val = t.value - m.value
        if t.ambiguous:
            val = val % 720 or 720
            if val < 60:
                val += 720
        if val < 0:
            return
        return Calculation(
            '时间', val, f'{t.raw} − {m.raw} = {val // 60}:{val % 60:02d}', ambiguous=t.ambiguous
        )
    if len(times) == 2 and re.search(r'差多少|够吗|够不够|够用吗', text):
        start, end = times
        durations = [f.value for f in mins] + [30] * text.count('半小时')
        if (
            len(durations) != 2
            or not re.match(r'^(?:到|至|[-~～])', start.after)
            or not 0 < end.value - start.value < 720
            or not all(0 < x < 720 for x in durations)
        ):
            return
        have = end.value - start.value
        total = sum(durations)
        gap = total - have
        if gap > 0:
            return Calculation(
                '数量分钟',
                gap,
                f'{durations[0]} + {durations[1]} = {total} 分钟，{total} − {have} = {gap} 分钟',
                {'总共|合计|加起来|总计|共|一共|需要': total, '可用|空档|场地有': have},
            )
    inventory = [f for f in facts if f.kind.startswith('数量')]
    if len(inventory) == 2 and re.search(r'(?:最多|还|现在).{0,8}(?:领|取|用)几', text):
        stock, reserved = inventory
        if (
            stock.kind == reserved.kind
            and reserved.value <= stock.value
            and re.search(r'架上|仓里|库存|现有|共有|还剩', stock.before)
            and re.search(r'预留|留给|留了|留下|保留', reserved.before[-4:] + reserved.after[:14])
        ):
            unit = stock.kind[2:]
            value = stock.value - reserved.value
            return Calculation(
                stock.kind,
                value,
                f'{stock.raw} − {reserved.raw} = {value}{unit}',
                {'另|预留|留给|其中': reserved.value, '原有|一共|现有|库存': stock.value},
            )
    spec = re.findall(rf'({_NUM})人份', text)
    people = re.findall(rf'({_NUM})个人', text)
    stock = re.findall(rf'(?:已有|已经有|还剩|库存|现有)({_NUM})包', text)
    if all(len(xs) == 1 for xs in (spec, people, stock)) and re.search(r'买几包|买多少包', text):
        per, n, existing = (_number(x[0]) for x in (spec, people, stock))
        if per and n and existing is not None:
            total = (n + per - 1) // per
            buy = max(0, total - existing)
            return Calculation(
                '数量包',
                buy,
                f'{n}人 ÷ 每包{per}人，向上取整 = {total}包，扣除{existing}包后 = {buy}包',
                {
                    '总共|共需|共要|一共|合计|总计|共用|需要': total,
                    '已有|已经有|还剩|库存|现有|家里有': existing,
                },
            )


@dataclass
class Evidence:
    ledger: list
    calc: object = None
    kind: str = ''
    target: object = None
    unclear: str = ''
    others: set = field(default_factory=set)
    estimate: object = None
    deferred: object = None

    def notes(self):
        items = [s.label() for s in self.ledger[-8:]]
        if self.calc:
            items.append('本机计算 · ' + self.calc.equation)
        if self.target:
            items.append('本轮依据 · ' + self.target.label())
        if self.unclear:
            items.append(self.unclear)
        return items

    def check(self, text, facts):
        """Return veto, support level, rationale and facts verified by arithmetic."""
        verified = []
        level = 0
        reason = ''
        for f in facts:
            if _negated(f):
                continue
            left = CLAUSE.split(f.before)[-1]
            right = re.split('[，,。；;！!]', f.after)[0]
            if _QUESTION.search(left + right) or re.search(r'不如|建议|能否', left):
                continue
            if (
                self.estimate
                and _match(self.estimate, f)
                and re.search(r'准时|整点|一定|保证|就定在|说定了', left + right)
                and not re.search(r'不一定|不敢保证|不能保证|没法保证|未必|无法保证', left + right)
            ):
                return '对方只给出了大致时间，不能据此承诺准时', 0, '', []
            if self.deferred and _match(self.deferred, f):
                return '对方已要求推迟，原提议时间尚未重新确认', 0, '', []
            if self.calc and f.kind == self.calc.kind:
                expected = self.calc.expected(f)
                match = f.value == expected
                if f.kind == '时间' and (f.ambiguous or self.calc.ambiguous):
                    match = f.value % 720 == expected % 720
                if not match:
                    return '与本轮计算不符，' + self.calc.equation, 0, '', []
                verified.append(f)
                level = max(level, 2 if expected == self.calc.value else 1)
                reason = '本机计算 · ' + self.calc.equation
                continue
            if self.kind == f.kind:
                if self.unclear:
                    return self.unclear, 0, '', []
                if self.target:
                    ref = self.target
                    if not _match(ref.fact, f):
                        return '与提问对象的依据不符，' + ref.label(), 0, '', []
                    if any(x in left + right or x == _subject(left) for x in self.others):
                        return '候选所指对象与提问对象不同', 0, '', []
                    level = 2
                    reason = '对象与数值相符 · ' + ref.label()
                    continue
            # Also check explicit event/value pairs in declarative replies with no final question.
            local = left + right
            linked = [
                s
                for s in self.ledger
                if s.fact.kind == f.kind
                and s.state in ('更新', '陈述')
                and len(s.topic) >= 2
                and (s.topic in local or s.topic == _subject(left))
            ]
            if linked and len({s.fact.value for s in linked}) == 1:
                if not _match(linked[0].fact, f):
                    return '对象对应的数值不同，' + linked[0].label(), 0, '', []
                level = max(level, 1)
                reason = '核对对象 · ' + linked[0].label()
            for s in self.ledger:
                if s.state == '已失效' and _match(s.fact, f) and s.topic in left + right:
                    return '引用了旧安排，' + s.label(), 0, '', []
        if self.unclear:
            if not _QUESTION.search(text):
                return self.unclear, 0, '', []
            level = 1
            reason = '存在歧义，先确认对象或安排'
        return '', level, reason, verified


def _latest_time(plan, turns):
    """Check a single new time against recent turns, ignoring unrelated older events."""
    clocks = [s for s in plan.ledger if s.fact.kind == '时间' and s.state not in ('已失效', '否定')]
    current = [s for s in clocks if s.turn == len(turns)]
    if len(current) != 1:
        return
    now = current[0]
    previous = [s for s in clocks if 0 < now.turn - s.turn <= 3]
    if _estimated(now.fact):
        plan.estimate = now.fact
    elif (
        re.search(
            r'(?:等等|等一下|不对|慢着|可是).{0,14}(?:写的是|显示的是|说的是|写着)', turns[-1][1]
        )
        and re.search(r'(?:写的是|显示的是|说的是|写着)\s*$', now.fact.before)
        and not now.fact.after.strip('呀啊呢了哦 ')
        and len(previous) == 1
        and previous[0].speaker == now.speaker
        and not _match(previous[0].fact, now.fact)
    ):
        plan.kind = '时间'
        plan.unclear = '新转述的时间与先前安排不一致，请先核实'

    # Only the most recent proposal can be superseded by its direct response.
    if previous and (plan.estimate or UPDATE.search(now.fact.before)):
        old = previous[-1]
        reply, text = turns[old.turn]
        if (
            old.speaker in ('我', 'me', '本人')
            and old.state == '未确认'
            and reply == now.speaker
            and not _match(old.fact, now.fact)
            and re.search(r'晚点|晚一些|晚一点|推迟|往后延|改到|改至', text)
        ):
            plan.deferred = old.fact
            old.state = '已推迟'


def analyze(message, personal_limit=False):
    turns = list(_turns(message))
    plan = Evidence(_ledger(turns))
    if not turns:
        return plan
    _latest_time(plan, turns)
    if personal_limit or plan.unclear:
        return plan
    # A named question cannot borrow a different event's lone time or its offset.
    question = CLAUSE.split(turns[-1][1].rstrip('？?。'))[-1].strip()
    q = QUERY.search(question)
    times = [s for s in plan.ledger if s.fact.kind == '时间']
    if q and q[0] in ('几点', '什么时候', '什么时间') and len(times) == 1:
        subject = _subject(question[: q.start()])
        event = times[0].topic
        if (
            len(subject) >= 2
            and len(event) >= 2
            and subject not in event
            and event not in subject
            and subject not in times[0].clause
            and not re.fullmatch(
                r'(?:我们|你们|我能|你能|咱们|我|你)?(?:最晚|最早|最迟|应该|大概|需要|得|要)?',
                subject,
            )
        ):
            plan.kind = '时间'
            plan.unclear = '未找到当前提问对象的时间，请先核对'
            return plan
    plan.calc = _calculate(turns)
    if plan.calc:
        return plan
    if not q:
        updates = [
            s
            for s in plan.ledger
            if s.state == '更新' and s.turn == len(turns) and len(s.topic) >= 2
        ]
        if len(updates) == 1:
            current = updates[0]
            if any(s.state == '已失效' and s.topic == current.topic for s in plan.ledger):
                plan.kind = current.fact.kind
                plan.target = current
        return plan
    word = q[0]
    if word in ('几点', '什么时候', '什么时间'):
        kind = '时间'
    elif word in ('周几', '哪天', '星期几'):
        kind = '星期'
    elif word == '多少':
        return plan
    else:
        kind = '数量' + ('元' if word == '多少钱' else word[-1])
    rows = [s for s in plan.ledger if s.fact.kind == kind and s.state not in ('已失效', '否定')]
    subject = _subject(question[: q.start()])
    if not rows:
        if any(s.fact.kind == kind and s.state == '否定' for s in plan.ledger):
            plan.kind = kind
            plan.unclear = '仅找到被否定或取消的安排，需重新确认'
        return plan
    attribute = question[q.end() :].strip('呢呀啊了吧')
    if subject in ('你们队', '咱们队', '我们队'):
        teams = {
            m[1]
            for speaker, t in turns
            if speaker in ('我', '本人', 'me')
            for m in PERSONAL.finditer(t)
        }
        if len(teams) == 1:
            subject = next(iter(teams))
    if len(subject) < 2 or subject in ('我能', '能帮我顶到', '你能', '我们', '那能帮我顶到'):
        return plan
    # A unique time without an explicit object is already covered by the original checks.
    if len(rows) == 1 and rows[0].state == '陈述' and len(plan.ledger) == 1:
        return plan
    plan.kind = kind
    matches = [
        s
        for s in rows
        if s.topic and (subject in s.topic or len(s.topic) >= 2 and s.topic in subject)
    ]
    if len(attribute) >= 2:
        # An omitted subject may inherit the preceding subject only in the same turn.
        precise = [
            s
            for s in rows
            if attribute in s.clause
            and (
                s in matches
                or (not s.topic or s.topic == attribute)
                and any(m.turn == s.turn for m in matches)
            )
        ]
        if precise:
            matches = precise
        elif len(rows) > 1 and not any(attribute in s.clause for s in matches):
            matches = []
    if (
        not matches
        or any(s.state == '未确认' for s in matches)
        or any(not _match(s.fact, matches[0].fact) for s in matches)
        or any(
            s.state == '更新' and (not s.topic or re.search(r'其中|有一项|一项|一个', s.clause))
            for s in rows
        )
    ):
        plan.unclear = '提问对象、数值或改期尚未确认，请先核对'
    else:
        plan.target = matches[-1]
        plan.others = {
            s.topic
            for s in rows
            if len(s.topic) >= 2
            and s.topic not in subject
            and subject not in s.topic
            and s not in matches
        }
        if len(attribute) >= 2:
            plan.others.update(
                s.fact.after.strip()
                for s in rows
                if s not in matches
                and len(s.fact.after.strip()) >= 2
                and s.fact.after.strip() not in attribute
            )
    return plan
