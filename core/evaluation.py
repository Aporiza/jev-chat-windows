"""本地研究事件校验、CSV 导出与缺失感知指标；无网络、无模型调用。"""
import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path

from .research import CONDITIONS, EVENTS, FIELDS, METADATA, ORDERS, STATUS
from .study import digest, strict_id, validate_profile

TASK_KEYS = ("case_id", "task_group", "difficulty", "split", "block", "position")


class DataError(ValueError):
    """仅允许固定错误文案，CLI 可安全显示，不包含输入正文。"""


def validate(rows, task_set=None):
    sessions, trials = {}, {}
    required = {"schema", "synthetic", "participant", "session", "trial", "condition", "event",
                "timestamp", "elapsed_ms", "sequence", "profile", "order",
                "task_set_version", "task_set_hash", *TASK_KEYS}
    for number, row in enumerate(rows, 1):
        def fail():
            raise DataError(f"第 {number} 行：schema、归属或事件顺序不合法（不回显原文）")
        if not isinstance(row, dict) or set(row) - FIELDS or not required <= set(row):
            fail()
        if row["schema"] != 2 or type(row["schema"]) is not int or type(row["synthetic"]) is not bool:
            fail()
        for key in ("participant", "session"):
            if not isinstance(row[key], str) or not re.fullmatch(r"[0-9a-f]{32}", row[key]):
                fail()
        for key in ("profile", "task_set_hash"):
            if not isinstance(row[key], str) or not re.fullmatch(r"[0-9a-f]{64}", row[key]):
                fail()
        if not strict_id(row["task_set_version"], "TS"):
            fail()
        trial = row["trial"]
        if trial is not None and (not isinstance(trial, str) or not re.fullmatch(r"[0-9a-f]{32}", trial)):
            fail()
        if (any(not isinstance(row[k], str) for k in ("condition", "event", "order"))
                or row["condition"] not in CONDITIONS or row["event"] not in EVENTS or row["order"] not in ORDERS):
            fail()
        for key in ("elapsed_ms", "sequence", "count", "block", "position"):
            if key in row and (type(row[key]) is not int or row[key] < 0):
                fail()
        if row["block"] < 1:
            fail()
        if (type(row["timestamp"]) not in (int, float) or not math.isfinite(row["timestamp"])
                or row["timestamp"] < 0):
            fail()
        for key in ("success", "adopted", "suggestion_error"):
            if key in row and row[key] is not None and type(row[key]) is not bool:
                fail()
        if "status" in row and (not isinstance(row["status"], str) or row["status"] not in STATUS):
            fail()
        event, sid = row["event"], row["session"]
        if set(row) - required - METADATA.get(event, set()):
            fail()
        if "candidate_index" in row and row["candidate_index"] is not None:
            if type(row["candidate_index"]) is not int or not 0 <= row["candidate_index"] <= 2:
                fail()
        gid = row.get("generation_id")
        if gid is not None and (not isinstance(gid, str) or not re.fullmatch(r"[0-9a-f]{32}", gid)):
            fail()
        if "count" in row and row["count"] > 3:
            fail()
        if event == "fill" and row.get("status") not in {"ok", "failed"}:
            fail()
        if sid not in sessions:
            if event != "session_start" or trial is not None:
                fail()
            if row["condition"] != row["order"][0] or row["block"] != 1:
                fail()
            try:
                validate_profile(row.get("profile_data"))
            except ValueError:
                fail()
            if digest(row["profile_data"]) != row["profile"]:
                fail()
            sessions[sid] = {"sequence": 0, "active": None, "closed": False, "row": row,
                             "condition": row["condition"], "block": 1, "position": 0}
        session = sessions[sid]
        if row["sequence"] != session["sequence"] + 1:
            raise DataError(f"第 {number} 行：sequence 缺口、重复或乱序；拒绝视为完整日志")
        if (session["closed"]
                or any(row[k] != session["row"][k] for k in
                       ("participant", "profile", "synthetic", "order", "task_set_version", "task_set_hash"))):
            fail()
        if event == "session_start" and session["sequence"]:
            fail()
        session["sequence"] = row["sequence"]
        if event == "condition":
            if row["condition"] != session["condition"]:
                session["block"] += 1
                session["position"] = 0
            session["condition"] = row["condition"]
        elif row["condition"] != session["condition"]:
            fail()
        if row["block"] != session["block"]:
            fail()
        if task_set is not None and (row["task_set_hash"] != task_set.fingerprint
                or row["task_set_version"] != task_set.version or row["synthetic"] != task_set.synthetic):
            fail()
        if event in {"session_start", "session_end", "condition"}:
            if trial is not None or session["active"] is not None:
                fail()
            if row["position"] != 0 or any(row[k] is not None for k in TASK_KEYS[:4]):
                fail()
            session["closed"] = event == "session_end"
            continue
        if trial is None:
            fail()
        if (not strict_id(row["case_id"], "SYN" if row["synthetic"] else "CASE")
                or row["task_group"] not in ("X", "Y", "Z")
                or row["difficulty"] not in ("low", "medium", "high")
                or row["split"] not in ("demo", "dev", "test")
                or (row["split"] == "demo") != row["synthetic"]):
            fail()
        if task_set is not None:
            try:
                task = task_set.get(row["case_id"])
            except ValueError:
                fail()
            if any(row[k] != getattr(task, k) for k in ("task_group", "difficulty", "split")):
                fail()
        tid = (sid, trial)
        if event == "trial_start":
            if tid in trials or session["active"] is not None:
                fail()
            trials[tid] = {"condition": row["condition"], "elapsed": 0, "outcome": False,
                           "closed": False, "generating": None, "generations": {}, "current": None,
                           "selected": None, "task": {k: row[k] for k in TASK_KEYS}}
            session["position"] += 1
            if row["position"] != session["position"]:
                fail()
            session["active"] = tid
        if tid not in trials or session["active"] != tid:
            fail()
        data = trials[tid]
        if any(row[k] != data["task"][k] for k in TASK_KEYS):
            fail()
        if data["closed"] or data["condition"] != row["condition"] or row["elapsed_ms"] < data["elapsed"]:
            fail()
        data["elapsed"] = row["elapsed_ms"]
        if row["condition"] == "A" and event in {"generate_start", "generate_end", "select", "correct", "copy", "fill"}:
            fail()
        if event == "correct" and row["condition"] != "C":
            fail()
        if data["outcome"] and event != "trial_end":
            fail()
        if event == "generate_start":
            if data["generating"] or gid is None or gid in data["generations"]:
                fail()
            data["generating"] = data["current"] = gid
            data["generations"][gid] = None
            data["selected"] = None
        elif event == "generate_end":
            if gid is None or data["generating"] != gid or "status" not in row or "count" not in row:
                fail()
            data["generating"] = None
            data["generations"][gid] = 0 if row["status"] in ("failed", "obsolete") else row["count"]
        elif event == "correct":
            data["current"] = data["selected"] = None
        elif event in ("select", "copy", "fill"):
            idx = row.get("candidate_index")
            count = data["generations"].get(gid)
            if (gid is None or gid != data["current"] or count is None
                    or type(idx) is not int or not 0 <= idx < count):
                fail()
            if event == "select":
                data["selected"] = (gid, idx)
        elif event == "outcome":
            if data["outcome"] or not METADATA["outcome"] <= set(row):
                fail()
            final = row["final_content"]
            idx = row["candidate_index"]
            if final not in ("unknown", "verbatim", "edited", "not_used"):
                fail()
            if gid is None:
                if idx is not None or final != "unknown" or row["adopted"] is not None or row["suggestion_error"] is not None:
                    fail()
            elif (gid, idx) != data["selected"] or gid != data["current"]:
                fail()
            if final in ("unknown", "edited") and (row["adopted"] is not None or row["suggestion_error"] is not None):
                fail()
            if final == "verbatim" and row["adopted"] is not True or final == "not_used" and row["adopted"] is not False:
                fail()
            if row["condition"] == "A" and (row["adopted"] is not None or row["suggestion_error"] is not None):
                fail()
            data["outcome"] = True
        elif event == "trial_end":
            if row.get("status") not in {"aborted", "complete"}:
                fail()
            # A confirmed outcome and an aborted trial must never share a denominator.
            if (row["status"] == "complete") != data["outcome"]:
                fail()
            data["closed"] = True
            session["active"] = None
    return rows


def load_events(path):
    rows = []
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("重复字段")
            obj[key] = value
        return obj
    with Path(path).open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            try:
                rows.append(json.loads(line, object_pairs_hook=unique))
            except ValueError:
                raise ValueError(f"第 {number} 行不是合法 JSON；拒绝静默丢弃") from None
    if not rows:
        raise ValueError("事件文件为空")
    return validate(rows)


def export_csv(rows, path):
    validate(rows)
    with Path(path).open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=sorted(FIELDS))
        writer.writeheader()
        writer.writerows({k: json.dumps(v, sort_keys=True) if isinstance(v, dict) else v
                          for k, v in row.items()} for row in rows)


def ratio(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "value": numerator / denominator if denominator else None}


def metrics(rows):
    validate(rows)
    grouped = defaultdict(list)
    for row in rows:
        if row["trial"]:
            grouped[(row["session"], row["trial"])].append(row)
    result = {"synthetic": all(r["synthetic"] for r in rows) if rows else None,
              "mixed_synthetic_real": len({r["synthetic"] for r in rows}) > 1,
              "conditions": {}}
    sessions = {r["session"] for r in rows if r["event"] == "session_start"}
    closed = {r["session"] for r in rows if r["event"] == "session_end"}
    starts = [r for r in rows if r["event"] == "trial_start"]
    deviations = [r for r in starts if r["block"] > 3 or r["condition"] != r["order"][r["block"] - 1]]
    block_events = [r for r in rows if r["event"] in ("session_start", "condition")]
    result["qc"] = {"unclosed_sessions": len(sessions - closed),
                    "unclosed_trials": len(starts) - sum(r["event"] == "trial_end" for r in rows),
                    "unclosed_generations": sum(r["event"] == "generate_start" for r in rows)
                                            - sum(r["event"] == "generate_end" for r in rows),
                    "order_deviation": len(deviations),
                    "order_deviation_blocks": len({(r["session"], r["block"]) for r in block_events
                        if r["block"] > 3 or r["condition"] != r["order"][r["block"] - 1]}),
                    "actual_order": {sid: [{"block": r["block"], "condition": r["condition"]}
                        for r in rows if r["session"] == sid and r["event"] in ("session_start", "condition")]
                        for sid in sorted(sessions)}}
    result["task_assignments"] = [{k: r[k] for k in ("session", "trial", "condition", "task_set_version",
                                "task_set_hash", *TASK_KEYS)} for r in starts]
    if result["mixed_synthetic_real"]:
        raise ValueError("不可混合 synthetic 与真实数据")
    for condition in CONDITIONS:
        trials = [events for events in grouped.values() if events[0]["condition"] == condition]
        outcomes = [r for events in trials for r in events if r["event"] == "outcome"]
        known = [r for r in outcomes if r["success"] is not None]
        ends = [next((r for r in events if r["event"] == "trial_end"), None) for events in trials]
        times = [r["elapsed_ms"] for r in ends if r is not None]
        completed_times = [r["elapsed_ms"] for r in ends if r and r["status"] == "complete"]
        errors = [r for r in outcomes if r["suggestion_error"] is True and r["adopted"] is not None]
        corrections = sum(r["event"] == "correct" for events in trials for r in events)
        edits = sum(r["event"] == "manual_edit" for events in trials for r in events)
        ai_trials = trials if condition != "A" else []
        generation_times = []
        for events in trials:
            generation_start = None
            for row in events:
                if row["event"] == "generate_start":
                    generation_start = row["elapsed_ms"]
                elif row["event"] == "generate_end":
                    generation_times.append(row["elapsed_ms"] - generation_start)
                    generation_start = None
        result["conditions"][condition] = {
            "started": len(trials), "ended": len(times),
            "aborted": sum(r is not None and r["status"] == "aborted" for r in ends),
            "missing_end": sum(r is None for r in ends),
            "success_rate_observed": ratio(sum(r["success"] is True for r in known), len(known)),
            "success_rate_all_started_lower_bound": ratio(sum(r["success"] is True for r in known), len(trials)),
            "missing_outcome": len(trials) - len(known),
            "duration_ms_all_ended": {"mean": sum(times) / len(times) if times else None, "n": len(times)},
            "completion_ms": {"mean": sum(completed_times) / len(completed_times) if completed_times else None,
                              "n": len(completed_times)},
            "corrections": corrections, "manual_edit_reports": edits,
            "generation_ms": {"mean": sum(generation_times) / len(generation_times) if generation_times else None,
                              "n": len(generation_times)},
            "modifications_per_started": ratio(corrections + edits, len(trials)),
            "self_reported_error_adoption_rate": ratio(sum(r["adopted"] is True for r in errors), len(errors)),
            "missing_error_assessment": len(ai_trials) - sum(r["suggestion_error"] is not None for r in outcomes),
            "missing_adoption_for_known_error": sum(r["suggestion_error"] is True and r["adopted"] is None for r in outcomes),
            "generation_failures": sum(r["event"] == "generate_end" and r.get("status") == "failed"
                                       for events in trials for r in events),
            "incomplete_generations": sum(sum(r["event"] == "generate_start" for r in events)
                                          - sum(r["event"] == "generate_end" for r in events) for events in trials),
        }
    return result