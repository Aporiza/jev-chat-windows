# -*- coding: utf-8 -*-
"""旧在线冒烟示例（不是实验数据），会实际调用用户配置的模型服务。

默认通用 judge 复用 LLM_API_KEY；只有 JUDGE_BACKEND="jev" 才额外需要 JEV_API_KEY。
从仓库根目录执行 python -m tools.demo。请勿把输出当作实证研究。
完全离线的 synthetic 演示请用 python -m tools.synthetic_demo。
"""
from __future__ import annotations

import sys

from core.engine import analyze
from core.jev_client import JevError
from core.questions import guidance_text

MESSAGES = [
    ("her", "你今天是不是又忘了我跟你说过什么？"),
    ("me", "记得，你先别提示我，让我自己说。"),
    ("her", "那你说。"),
    ("me", "等一下，我想说完整一点。"),
    ("her", "你最好是。"),
]
RELATIONSHIP = "romantic partners"
PROVIDER = "deepseek"        # 起草来源，见 core.providers.DRAFT_PROVIDERS
JEV_PROVIDER = "openrouter"  # 判断来源：openrouter 或 typesafe
JUDGE_BACKEND = "llm"


def fmt(name: str, ans: dict) -> str:
    t = ans.get("type")
    if t == "noul":
        return f"{name}: {ans.get('noul'):.2f}"
    if t == "choice":
        return f"{name}: {ans.get('choice')} (conf {ans.get('confidence'):.2f})"
    if t == "score":
        return f"{name}: {ans.get('score'):.1f}/9 (conf {ans.get('confidence'):.2f})"
    return f"{name}: {ans}"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("对话:")
    for w, t in MESSAGES:
        print(f"  {w}: {t}")
    try:
        r = analyze(MESSAGES, RELATIONSHIP, provider=PROVIDER, jev_provider=JEV_PROVIDER,
                    judge_backend=JUDGE_BACKEND)
    except JevError as e:
        print(f"\n失败: {e}")
        return 1

    print("\n判断:")
    for name in ("literal_question", "true_intent", "danger_level",
                 "should_reply_now", "best_action", "she_needs", "tension_resolved"):
        if name in r["answers"]:
            print("  " + fmt(name, r["answers"][name]))

    block = guidance_text(r["answers"])  # 起草时喂进去的那张小抄
    if block:
        print("\n" + block)

    print(f"\n候选（{r['ranking_status']}，★ = 推荐）")
    scores = r.get("scores")
    for i, c in enumerate(r["candidates"]):
        pct = f"  {scores[i]:.0%}" if i < len(scores) and scores[i] is not None else ""
        print(f"  {'★' if i == r['best_index'] else ' '} {c}{pct}")

    u = r["usage"]
    if u:
        print(f"\n判断阶段服务报告用量 {u}")
    print("\n请人工核对事实和引用；不能从此例确定对方真实心理。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
