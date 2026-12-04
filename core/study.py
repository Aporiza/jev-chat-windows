"""受限任务清单与稳定脱敏 profile；不读取凭据，不保存任意模型/端点文本。"""
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from .providers import DRAFT_PROVIDERS, JEV_PROVIDERS

GOALS = {"clarify": "澄清不确定的信息，不猜测事实", "schedule": "确认时间与安排",
         "boundary": "尊重明确边界，必要时结束交流", "coordinate": "明确任务分工与下一步"}
STYLES = {"neutral": "中性、简洁，不添加未经确认的信息", "polite": "礼貌、克制、简洁",
          "casual": "自然、简短、不夸张"}
RELATIONSHIPS = ("unspecified", "friends", "colleagues", "family")
TASK_FIELDS = {"case_id", "task_group", "split", "difficulty", "goal", "style", "relationship"}
PROFILE_FIELDS = {"schema", "provider", "protocol", "model_ref", "revision_ref", "judge_backend",
                  "judge_provider", "judge_model_ref", "judge_revision_ref", "context", "thinking",
                  "reply_target", "strategy"}


def strict_id(value, prefix):
    return isinstance(value, str) and re.fullmatch(prefix + r"-[0-9]{4}", value) is not None


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def read_json(path):
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("重复字段")
            obj[key] = value
        return obj
    path = Path(path)
    if path.stat().st_size > 256000:
        raise ValueError("清单过大")
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    except (ValueError, UnicodeError):
        raise ValueError("清单 JSON 不合法（不回显内容）") from None


@dataclass(frozen=True)
class Task:
    case_id: str
    task_group: str
    split: str
    difficulty: str
    goal: str
    style: str
    relationship: str


@dataclass(frozen=True)
class TaskSet:
    version: str
    kind: str
    synthetic: bool
    fingerprint: str
    tasks: tuple

    def get(self, case_id):
        for task in self.tasks:
            if task.case_id == case_id:
                return task
        raise ValueError("任务不在已冻结清单中")


def parse_task_set(data):
    def fail():
        raise ValueError("任务清单 schema/ID/枚举/数量不合法（不回显内容）")
    if not isinstance(data, dict) or set(data) != {"schema", "task_set_version", "kind", "synthetic", "tasks"}:
        fail()
    if type(data["schema"]) is not int or data["schema"] != 1 or type(data["synthetic"]) is not bool:
        fail()
    if not strict_id(data["task_set_version"], "TS") or data["kind"] not in ("synthetic", "pilot", "frozen_120"):
        fail()
    if data["synthetic"] != (data["kind"] == "synthetic"):
        fail()
    if not isinstance(data["tasks"], list) or not 1 <= len(data["tasks"]) <= 120:
        fail()
    tasks, ids = [], set()
    for row in data["tasks"]:
        if not isinstance(row, dict) or set(row) != TASK_FIELDS or not all(isinstance(v, str) for v in row.values()):
            fail()
        if (not strict_id(row["case_id"], "SYN" if data["synthetic"] else "CASE")
                or row["case_id"] in ids or row["task_group"] not in ("X", "Y", "Z")
                or row["split"] not in ("demo", "dev", "test")
                or (row["split"] == "demo") != data["synthetic"]
                or row["difficulty"] not in ("low", "medium", "high")
                or row["goal"] not in GOALS or row["style"] not in STYLES
                or row["relationship"] not in RELATIONSHIPS):
            fail()
        ids.add(row["case_id"])
        tasks.append(Task(**row))
    if data["kind"] == "frozen_120" and (len(tasks) != 120
            or sum(t.split == "dev" for t in tasks) != 30 or sum(t.split == "test" for t in tasks) != 90):
        fail()
    return TaskSet(data["task_set_version"], data["kind"], data["synthetic"], digest(data), tuple(tasks))


def load_task_set(path):
    return parse_task_set(read_json(path))


def validate_profile(data):
    if not isinstance(data, dict) or set(data) != PROFILE_FIELDS:
        raise ValueError("profile 字段不合法")
    if any(not isinstance(data[k], str) for k in PROFILE_FIELDS - {"schema", "context", "thinking", "reply_target"}):
        raise ValueError("profile 类型不合法")
    if (type(data["schema"]) is not int or data["schema"] != 1
            or data["provider"] not in DRAFT_PROVIDERS
            or data["protocol"] != DRAFT_PROVIDERS[data["provider"]].protocol
            or data["judge_backend"] not in ("llm", "jev")
            or data["judge_provider"] not in (*JEV_PROVIDERS, "shared")
            or type(data["context"]) is not int or not 3 <= data["context"] <= 30
            or type(data["thinking"]) is not bool or type(data["reply_target"]) is not bool
            or data["strategy"] != "hci-v2"):
        raise ValueError("profile 枚举不合法")
    for key, prefix in (("model_ref", "MODEL"), ("revision_ref", "REV"),
                        ("judge_model_ref", "MODEL"), ("judge_revision_ref", "REV")):
        if not strict_id(data[key], prefix):
            raise ValueError("模型登记必须使用严格编号")
    if data["judge_backend"] == "llm":
        if (data["judge_provider"] != "shared" or data["judge_model_ref"] != data["model_ref"]
                or data["judge_revision_ref"] != data["revision_ref"]):
            raise ValueError("通用 judge 必须复用登记")
    elif data["judge_provider"] not in JEV_PROVIDERS:
        raise ValueError("Jev 登记不合法")
    return data


def make_profile(config, model_ref, revision_ref, judge_model_ref=None, judge_revision_ref=None):
    # 明确字段投影，绝不序列化 config/asdict、key、base_url、实际模型文本或其哈希。
    shared = config.judge_backend == "llm"
    data = {"schema": 1, "provider": config.draft_provider,
            "protocol": DRAFT_PROVIDERS[config.draft_provider].protocol,
            "model_ref": model_ref, "revision_ref": revision_ref,
            "judge_backend": config.judge_backend,
            "judge_provider": "shared" if shared else config.jev_provider,
            "judge_model_ref": model_ref if shared else judge_model_ref,
            "judge_revision_ref": revision_ref if shared else judge_revision_ref,
            "context": config.context, "thinking": config.thinking,
            "reply_target": config.reply_target, "strategy": "hci-v2"}
    return dict(validate_profile(data))