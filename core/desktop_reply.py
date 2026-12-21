"""Windows production adapter. Research trials and explicitly selected Jev use engine.analyze."""

import json
from time import time

from . import group_reply, native_reply
from .draft import _her_recent, _sanitize, _suspects
from .engine import _Budget
from .llm import chat
from .providers import DRAFT_PROVIDERS


def _display_status(reply):
    if reply['action'] == 'respect_boundary':
        return 'boundary'
    if not reply['candidates']:
        return 'wait'
    return 'uncertain' if reply['uncertain'] else 'complete'


def assist(
    messages,
    config,
    target=None,
    intent='',
    reserve=None,
    memory='{}',
    is_current=lambda: True,
    *,
    nickname='',
    focus=None,
    can_finish=None,
):
    budget = _Budget(30, is_current, can_finish)
    budget.check()
    if focus is None and (target or group_reply.scope_needed(messages[-config.context :])):
        focus = group_reply.route(messages, nickname, target, config.context)
    if focus:
        messages, target = focus.rows, focus.target
    text = native_reply.transcript(messages, config.context, None)
    plan = native_reply.focused_plan(text, intent, reserve, focus)
    result = dict(
        candidates=[],
        best_index=None,
        best_reply=None,
        answers={},
        reply_to=target,
        condition='normal',
        generated_at=time(),
        usage={},
        status=plan['status'],
    )
    if plan['status'] != 'ready':
        result['native'] = plan
        return result
    spec = DRAFT_PROVIDERS[config.draft_provider]
    user = json.dumps(
        dict(
            chat=text,
            relationship=config.relationship,
            style=config.style,
            goal=config.goal,
            reply_to=target,
        ),
        ensure_ascii=False,
    )
    if not config.llm_key or config.llm_key in user or native_reply.KEY.search(user):
        raise ValueError('请核对模型配置与消息内容')
    raw = budget.request(
        lambda remaining: chat(
            spec.protocol,
            config.draft_base_url or spec.base,
            config.llm_key,
            config.draft_model or spec.default,
            plan['prompt'],
            [user],
            temperature=0.7,
            max_tokens=4000 if config.thinking else 1200,
            thinking=config.thinking,
            extra_body=spec.extra(config.thinking),
            headers=spec.headers,
            timeout=remaining,
            usage_sink=result['usage'].update,
        )
    )
    if config.llm_key in raw:
        raise ValueError('响应不可展示')
    suspects, recent = _suspects(messages, config.context), _her_recent(messages)
    native = native_reply.focused_finish(
        text,
        intent,
        reserve,
        raw,
        memory,
        target,
        sanitize=lambda t: bool(_sanitize([t], suspects, recent)),
    )
    if focus:
        native['note'] = focus.note + '\n' + native['note'].partition('\n')[2]
    budget.remaining()
    candidates = native['candidates']
    status = _display_status(native)
    best = 0 if status == 'complete' else None
    result.update(
        native=native,
        candidates=candidates,
        status=status,
        best_index=best,
        best_reply=candidates[best] if best is not None else None,
        generated_at=time(),
    )
    return result
