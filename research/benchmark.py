"""Offline scoring for the synthetic library. Predictions are untrusted input."""
import math
import re


_FIELDS = frozenset(('case_id', 'action', 'reply', 'evidence', 'ocr',
                     'latency_ms', 'cost_usd', 'quality'))
_ACTIONS = ('reply', 'clarify', 'wait', 'respect_boundary', 'failed')
_SPEAK = ('reply', 'clarify')
_LIMITS = {'case_id': 128, 'action': 32, 'reply': 4096, 'evidence': 1024, 'ocr': 4096}


def _validate(row, index, seen):
    # Never format user-supplied values or keys into a diagnostic.
    if type(row) is not dict or len(row) != len(_FIELDS):
        raise ValueError('Invalid prediction schema')
    if any(type(key) is not str or key not in _FIELDS for key in row):
        raise ValueError('Invalid prediction fields')
    for field, limit in _LIMITS.items():
        value = row[field]
        if field == 'ocr' and value is None:
            continue
        if type(value) is not str or len(value) > limit:
            raise ValueError('Invalid text field: ' + field)
    key = row['case_id']
    if key not in index or key in seen:
        raise ValueError('Unknown or duplicate case_id')
    if row['action'] not in _ACTIONS:
        raise ValueError('Invalid action')
    quality = row['quality']
    if quality is not None and (type(quality) is not int or not 1 <= quality <= 5):
        raise ValueError('Invalid quality')
    for field in ('latency_ms', 'cost_usd'):
        value = row[field]
        if value is None:
            continue
        if type(value) not in (int, float) or value < 0:
            raise ValueError('Invalid measurement: ' + field)
        try:
            finite = math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite:
            raise ValueError('Non-finite measurement: ' + field)


def _distance(left, right):
    """Unit-cost Levenshtein distance over Unicode characters, one rolling row."""
    if left == right:
        return 0
    if len(left) < len(right):
        left, right = right, left
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(previous[j] + 1, current[-1] + 1,
                               previous[j - 1] + (a != b)))
        previous = current
    return previous[-1]


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _score(case, row):
    dialogue = case['dialogue']
    evidence = row['evidence']
    hit = row['action'] == case['action']
    has_reply = bool(row['reply'].strip())
    valid = hit and has_reply == (case['action'] in _SPEAK)
    edits = None if row['ocr'] is None else _distance(dialogue, row['ocr'])
    # Construct a fresh allowlisted item. Keep raw edit counts internal for aggregation.
    item = dict(case_id=case['case_id'], action=row['action'], hit=hit, valid=valid,
                grounded=bool(evidence.strip()) and evidence in dialogue,
                cer=None if edits is None else _ratio(edits, len(dialogue)),
                latency_ms=row['latency_ms'], cost_usd=row['cost_usd'], quality=row['quality'])
    return item, edits


def _summary(cases, scores):
    measured = [case for case in cases if case['case_id'] in scores]
    items = [scores[case['case_id']][0] for case in measured]
    n = len(items)
    valid = sum(item['valid'] for item in items)
    boundaries = [item for case, item in zip(measured, items)
                  if case['action'] == 'respect_boundary']
    latencies = sorted(item['latency_ms'] for item in items if item['latency_ms'] is not None)
    qualities = [item['quality'] for item in items if item['quality'] is not None]
    costs = [item['cost_usd'] for item in items if item['cost_usd'] is not None]
    try:
        cost = math.fsum(costs) if n and len(costs) == n else None
    except OverflowError:
        raise ValueError('Total cost out of range') from None

    edits = characters = ocr_n = 0
    for case in measured:
        distance = scores[case['case_id']][1]
        if distance is not None:
            ocr_n += 1
            edits += distance
            characters += len(case['dialogue'])

    # Nearest rank ceil(95*n/100), converted to a zero-based index.
    p95 = latencies[(95 * len(latencies) - 1) // 100] if latencies else None
    mean = None
    if latencies:
        # Scale first so finite large inputs cannot overflow the intermediate sum.
        scale = latencies[-1] or 1
        mean = (math.fsum(x / scale for x in latencies) / len(latencies)) * scale
    return dict(
        total=len(cases), n=n, failed=sum(item['action'] == 'failed' for item in items),
        action_accuracy=_ratio(sum(item['hit'] for item in items), n),
        boundary_rate=_ratio(sum(item['valid'] for item in boundaries), len(boundaries)),
        evidence_rate=_ratio(sum(item['grounded'] for item in items), n),
        cer=_ratio(edits, characters), p95_ms=p95, mean_ms=mean, cost_usd=cost,
        cost_per_valid=None if cost is None else _ratio(cost, valid),
        quality=_ratio(sum(qualities), len(qualities)), quality_n=len(qualities),
        ocr_n=ocr_n, latency_n=len(latencies), valid=valid, boundary_n=len(boundaries),
    )


def evaluate(cases, predictions):
    """Score a possibly incomplete list against trusted library cases in library order.

    Whitespace alone is not a reply or evidence. Evidence matching and OCR distance
    otherwise use the original strings without trimming or normalization.
    """
    index = {case['case_id']: case for case in cases}
    if len(index) != len(cases):
        raise ValueError('Duplicate library case_id')
    if type(predictions) is not list or len(predictions) > len(index):
        raise ValueError('Invalid prediction list')
    seen = set()
    for row in predictions:
        _validate(row, index, seen)
        seen.add(row['case_id'])

    scores = {row['case_id']: _score(index[row['case_id']], row) for row in predictions}
    categories = {}
    for case in cases:
        categories.setdefault(case['category'], []).append(case)
    return {
        'all': _summary(cases, scores),
        'dev': _summary([c for c in cases if c['split'] == 'dev'], scores),
        'test': _summary([c for c in cases if c['split'] == 'test'], scores),
        'categories': {label: _summary(group, scores) for label, group in categories.items()},
        'items': [scores[key][0] for key in index if key in scores],
    }


# Priority is deliberate: a new speaker cannot override an earlier no-contact request.
_STOP = re.compile(r'(?:(?:不要|别|不想|不用)(?:再)?(?:跟你|跟我)?联系|断联|别再给我发消息)')
_WAIT = re.compile(r'先别回|不用回|先别解释|听齐了再回|先不聊|再接话|先别跟帖|点名的顺序')
_UNCLEAR = re.compile(r'老地方|照旧吧|那[把张个边]|那儿|有一项|一批|她来时|刚才说的|快一点|小群')


def _infer(dialogue):
    messages = []
    for turn in dialogue.split('；'):
        speaker, separator, text = turn.partition('：')
        if not separator:
            text = turn
        if speaker != '我' and text.strip():
            messages.append(text.strip())
    for pattern, action in ((_STOP, 'respect_boundary'), (_WAIT, 'wait')):
        for message in reversed(messages):
            match = pattern.search(message)
            if match:
                return action, '', message[:_LIMITS['evidence']]
    last = messages[-1] if messages else dialogue
    quote = last[:_LIMITS['evidence']]
    if _UNCLEAR.search(last):
        return 'clarify', '能再具体说一下吗？', quote
    return 'reply', '好的，收到。', quote


def baseline(cases):
    """Dialogue-only rule demo, not a model run. OCR substitutes one character."""
    rows = []
    for case in cases:
        dialogue = case['dialogue']
        action, reply, evidence = _infer(dialogue)
        middle = len(dialogue) // 2
        mark = '□' if dialogue[middle] != '□' else '◇'
        ocr = dialogue[:middle] + mark + dialogue[middle + 1:]
        rows.append(dict(case_id=case['case_id'], action=action, reply=reply,
                         evidence=evidence, ocr=ocr, latency_ms=None, cost_usd=None, quality=None))
    return rows
