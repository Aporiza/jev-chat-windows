"""确定性 synthetic 元数据，不读取凭据、不运行模型、不代表真实被试。"""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace

from core.evaluation import validate
from core.study import digest, load_task_set, make_profile


def sample_events():
    rows = []
    session, participant = "1" * 32, "2" * 32
    tasks = load_task_set(Path(__file__).resolve().parents[1] / "tests/fixtures/synthetic-tasks.json")
    profile_data = make_profile(SimpleNamespace(draft_provider="deepseek", judge_backend="llm",
                               context=10, thinking=False, reply_target=False), "MODEL-0001", "REV-0001")
    profile = digest(profile_data)
    generation = 0
    current_gid = None
    def add(event, condition="A", trial=None, elapsed=0, **extra):
        nonlocal generation, current_gid
        task = tasks.tasks[int(trial, 16) - 4] if trial else None
        row = {"schema": 2, "synthetic": True, "participant": participant, "session": session,
               "profile": profile, "order": "ABC", "trial": trial, "condition": condition,
               "event": event, "sequence": len(rows) + 1,
               "timestamp": 1796342400 + len(rows), "elapsed_ms": elapsed,
               "task_set_version": tasks.version, "task_set_hash": tasks.fingerprint,
               "case_id": task.case_id if task else None, "task_group": task.task_group if task else None,
               "split": task.split if task else None, "difficulty": task.difficulty if task else None,
               "block": "ABC".index(condition) + 1,
               "position": (2 if trial == f"{7:032x}" else 1) if trial else 0}
        if event == "session_start":
            row["profile_data"] = profile_data
        if event == "generate_start":
            generation += 1
            current_gid = f"{generation + 20:032x}"
        if event in ("generate_start", "generate_end", "select", "copy", "fill"):
            row["generation_id"] = current_gid
        if event == "generate_end":
            row["count"] = 0
        if event == "outcome":
            row.update(generation_id=current_gid if condition != "A" else None,
                       candidate_index=(0 if condition == "B" else 1) if condition != "A" else None,
                       final_content="unknown" if condition == "A" else "verbatim" if extra["adopted"] else "not_used")
        row.update(extra)
        rows.append(row)
    add("session_start")
    a, b, c, missing = (f"{n:032x}" for n in range(4, 8))
    add("trial_start", trial=a)
    add("manual_edit", trial=a, elapsed=2000)
    add("outcome", trial=a, elapsed=8000, success=True, adopted=None, suggestion_error=None)
    add("trial_end", trial=a, elapsed=8000, status="complete")
    add("condition", "B")
    add("trial_start", "B", b)
    add("generate_start", "B", b, 100)
    add("generate_end", "B", b, 1500, status="complete", count=3)
    add("select", "B", b, 2000, candidate_index=0)
    add("copy", "B", b, 2000, candidate_index=0)
    add("fill", "B", b, 2500, status="ok", candidate_index=0)
    add("outcome", "B", b, 7000, success=False, adopted=True, suggestion_error=True)
    add("trial_end", "B", b, 7000, status="complete")
    add("condition", "C")
    add("trial_start", "C", c)
    add("generate_start", "C", c, 100)
    add("generate_end", "C", c, 1000, status="uncertain", count=2)
    add("correct", "C", c, 2000)
    add("generate_start", "C", c, 2200)
    add("generate_end", "C", c, 3200, status="complete", count=3)
    add("select", "C", c, 4000, candidate_index=1)
    add("copy", "C", c, 4000, candidate_index=1)
    add("outcome", "C", c, 9000, success=True, adopted=False, suggestion_error=True)
    add("trial_end", "C", c, 9000, status="complete")
    add("trial_start", "C", missing)
    add("generate_start", "C", missing, 100)
    add("generate_end", "C", missing, 30100, status="failed")
    add("trial_end", "C", missing, 31000, status="aborted")
    add("session_end", "C")
    return validate(rows, tasks)


def main():
    parser = argparse.ArgumentParser(description="生成 synthetic 工具演示，不是真实实验数据")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    path = Path(args.output)
    if path.exists():
        parser.exit(2, "拒绝覆盖已有数据文件。\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sample_events()), encoding="utf-8")
    print("synthetic 演示：4 个虚构试次；不代表真实研究或性能提升。")


if __name__ == "__main__":
    main()