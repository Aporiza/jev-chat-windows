"""python -m tools.evaluate --input PATH [--csv PATH] [--output PATH]"""
import argparse
import json
from pathlib import Path

from core.evaluation import DataError, export_csv, load_events, metrics, validate
from core.study import load_task_set


def main():
    parser = argparse.ArgumentParser(description="离线研究元数据评估；synthetic 不代表真实实验")
    parser.add_argument("--input", required=True)
    parser.add_argument("--csv")
    parser.add_argument("--output")
    parser.add_argument("--tasks", help="可选：按冻结任务清单核对 case/版本/哈希/难度")
    args = parser.parse_args()
    try:
        rows = load_events(args.input)
        if args.tasks:
            validate(rows, load_task_set(args.tasks))
        result = metrics(rows)
        result["qc"]["task_manifest_verified"] = bool(args.tasks)
        output = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if args.csv:
            export_csv(rows, args.csv)
        if args.output:
            Path(args.output).write_text(output + "\n", encoding="utf-8")
        print(output)
    except DataError as exc:
        parser.exit(2, str(exc) + "\n")
    except (OSError, ValueError, TypeError):
        parser.exit(2, "校验/读写失败：请检查 schema、顺序、缺失行、synthetic 隔离和文件权限；不回显数据。\n")


if __name__ == "__main__":
    main()