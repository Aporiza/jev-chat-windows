"""显式授权后，对内置合成场景串行调用桌面分析引擎。不会发送聊天消息。

动作映射：boundary / set_boundary / respect_boundary 优先，均不回复；
check_history 和 say_less 按暂不发送处理，clarify 按澄清处理；
apologize、give_commitment、explain、acknowledge、make_plan 为普通回复。
无可信动作或缺少必要候选记 failed。没有排名时固定取第一条候选。
仅记录可核实的完整费用，不按模型名、令牌或耗时推算账单。
"""
import argparse
import getpass
import json
import math
import os
import re
import sys
import warnings
from pathlib import Path
from time import perf_counter

from core import engine
from core.llm import valid_base_url
from core.providers import CUSTOM, DRAFT_PROVIDERS
from research.library import library


MAX_CASES = 90
TIMEOUT = 30
_REPLY = ('apologize', 'give_commitment', 'explain', 'acknowledge', 'make_plan')


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's normal diagnostics can print a mistakenly supplied credential.
        raise ValueError('Invalid arguments')


def _options(argv):
    presets = sorted(name for name, spec in DRAFT_PROVIDERS.items()
                     if name not in CUSTOM and spec.protocol == 'openai'
                     and valid_base_url(spec.base))
    parser = _Parser(prog='python3 -m tools.lab_predict', allow_abbrev=False,
                     description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--online', required=True, action='store_true', help='允许向指定服务发送合成数据并产生费用')
    parser.add_argument('--provider', required=True, choices=presets)
    parser.add_argument('--model', required=True, help='目标服务的模型 ID，不是地址或密钥')
    parser.add_argument('--split', required=True, choices=('dev', 'test'))
    parser.add_argument('--limit', required=True, type=int, help=f'按库顺序取前 1–{MAX_CASES} 条')
    parser.add_argument('--out', required=True, type=Path, help='新建 UTF-8 JSONL，不覆盖已有路径')
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= MAX_CASES:
        parser.error('limit')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,127}', args.model) or '//' in args.model:
        parser.error('model')
    return args


def _messages(dialogue):
    turns = [turn.partition('：') for turn in dialogue.split('；')]
    if not 2 <= len(turns) <= 10 or any(not name or not text for name, _, text in turns):
        raise ValueError('Invalid dialogue')
    group = len({name for name, _, _ in turns if name != '我'}) > 1
    messages = []
    for name, _, text in turns:
        if name == '我':
            messages.append(('me', text))
        elif group:
            messages.append(('her', text, name))
        else:
            messages.append(('her', text))
    return messages


def _select(args):
    selected = []
    seen = set()
    for case in library():
        if case['split'] != args.split:
            continue
        key = case['case_id']
        if case.get('synthetic') is not True or key in seen:
            raise ValueError('Invalid synthetic case')
        seen.add(key)
        # goal is category-derived (e.g. boundary); keep it out of model inputs.
        inputs = dict(messages=_messages(case['dialogue']), relationship=case['relationship'],
                      style=case['style'])
        selected.append((key, inputs))
        if len(selected) == args.limit:
            break
    if not selected:
        raise ValueError('Empty split')
    return selected


def _decision(result):
    answers = result.get('answers') or {}
    choice = (answers.get('best_action') or {}).get('choice')
    intent = (answers.get('true_intent') or {}).get('choice')
    if result.get('status') == 'boundary' or choice == 'respect_boundary' or intent == 'set_boundary':
        return 'respect_boundary', ''
    if choice in ('check_history', 'say_less', 'wait'):
        return 'wait', ''
    if choice not in _REPLY and choice != 'clarify':
        return 'failed', ''
    reply = result.get('best_reply')
    if not reply:
        candidates = result.get('candidates')
        if not isinstance(candidates, list) or not candidates:
            return 'failed', ''
        reply = candidates[0]
    if type(reply) is not str or not reply.strip() or len(reply) > 4096:
        return 'failed', ''
    return ('clarify' if choice == 'clarify' else 'reply'), reply


def _evidence(result):
    # Preserve the model's first citation, even if ungrounded. Never substitute gold text.
    evidence = (result.get('explanation') or {}).get('evidence')
    if isinstance(evidence, str):
        evidence = [evidence]
    if isinstance(evidence, list):
        for value in evidence:
            if isinstance(value, dict):
                value = value.get('quote') or value.get('text')
            if type(value) is str and value.strip() and len(value) <= 1024:
                return value
    return ''


def _cost(result):
    # engine.usage excludes drafting. Even stages.draft.usage may silently sum a
    # priced call and an unpriced follow-up. Only judge-only exits are auditable.
    stages = result.get('stages')
    if result.get('status') != 'boundary' or not isinstance(stages, dict) or set(stages) != {'judge'}:
        return None
    stage = stages['judge']
    if not isinstance(stage, dict) or stage.get('status') != 'ok':
        return None
    usage = stage.get('usage')
    cost = usage.get('cost') if isinstance(usage, dict) else None
    if type(cost) in (int, float) and 0 <= cost <= sys.float_info.max and math.isfinite(cost):
        return cost
    return None


def _predict(case_id, inputs, args, base, key):
    row = dict(case_id=case_id, action='failed', reply='', evidence='', ocr=None,
               latency_ms=None, cost_usd=None, quality=None)
    started = perf_counter()
    try:
        result = engine.analyze(**inputs, model=args.model, provider=args.provider,
                                base_url=base, judge_backend='llm', llm_key=key,
                                timeout=TIMEOUT, thinking=False)
    except Exception:
        # SDK exceptions may include credentials, raw responses or request content.
        return row
    finally:
        row['latency_ms'] = (perf_counter() - started) * 1000
    try:
        action, reply = _decision(result)
        evidence = _evidence(result)
        if action == 'failed' or key in reply or key in evidence:
            return row
        reply.encode('utf-8')
        evidence.encode('utf-8')
        row.update(action=action, reply=reply, evidence=evidence, cost_usd=_cost(result))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return row
    return row


def _private_open(path, flags):
    return os.open(path, flags, 0o600)


def _run(args):
    if not args.online or not sys.stdin.isatty():
        raise ValueError('Terminal required')
    if args.out.exists() or args.out.is_symlink():
        print('输出路径已存在，拒绝覆盖。', file=sys.stderr)
        return 2
    cases = _select(args)
    spec = DRAFT_PROVIDERS[args.provider]
    print(f'目标服务：{spec.name} ({spec.base})，模型：{args.model}。\n'
          f'发送范围：{args.split} 前 {len(cases)} 条合成对话（含群聊化名）、关系与风格，'
          '以及引擎提示、判断与候选；不发送任务、标准答案或评分材料。聚合服务可能转发给下游模型商。\n'
          f'费用：每条限时 {TIMEOUT} 秒，可能多次计费（判断、起草、补写、排序），失败也可能收费。'
          '限制场景数而非金额；费用不完整记 null，不代表免费。仅输入该服务的运行时密钥，取消请按 Ctrl+C。',
          file=sys.stderr, flush=True)
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        key = getpass.getpass('运行时 API 密钥（不回显）：')
    if not key or len(key) > 4096 or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
        raise ValueError('Invalid runtime credential')

    failed = 0
    # Exclusive creation before the first paid call also closes the preflight race.
    with open(args.out, 'x', encoding='utf-8', newline='\n', opener=_private_open) as output:
        for case_id, inputs in cases:
            row = _predict(case_id, inputs, args, spec.base, key)
            output.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
            output.flush()
            failed += row['action'] == 'failed'
    print(f'写入 {len(cases)} 条，失败 {failed} 条。', file=sys.stderr)
    return 1 if failed else 0


def main(argv=None):
    try:
        return _run(_options(argv))
    except KeyboardInterrupt:
        print('已取消；已写入的记录保留。', file=sys.stderr)
        return 130
    except Exception:
        print('未能完成。请检查 --help、终端无回显输入、合成场景和新文件路径。', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
