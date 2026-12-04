"""显式 opt-in 的研究状态机；不接收聊天/模型原文，日志只有固定元数据。"""
import json
import time
import uuid
from pathlib import Path
from .study import GOALS, STYLES, digest, make_profile

CONDITIONS = ("A", "B", "C")
ORDERS = ("ABC", "ACB", "BAC", "BCA", "CAB", "CBA")
EVENTS = {"session_start", "session_end", "trial_start", "trial_end", "condition",
          "generate_start", "generate_end", "select", "correct", "copy", "fill",
          "manual_edit", "outcome"}
STATUS = {"ok", "failed", "obsolete", "aborted", "complete", "partial", "uncertain", "boundary"}
FIELDS = {"schema", "synthetic", "participant", "session", "trial", "condition", "event",
          "timestamp", "elapsed_ms", "sequence", "status", "candidate_index", "count",
          "success", "adopted", "suggestion_error", "order", "profile", "profile_data",
          "case_id", "task_set_version", "task_set_hash", "task_group", "difficulty", "split",
          "block", "position", "generation_id", "final_content"}
METADATA = {
    "session_start": {"profile_data"}, "generate_start": {"generation_id"},
    "generate_end": {"status", "count", "generation_id"},
    "select": {"candidate_index", "generation_id"},
    "copy": {"candidate_index", "generation_id"}, "fill": {"status", "candidate_index", "generation_id"},
    "trial_end": {"status"},
    "outcome": {"success", "adopted", "suggestion_error", "generation_id", "candidate_index", "final_content"},
}


class ResearchSession:
    def __init__(self, root, *, clock=time.monotonic, wall=time.time):
        self.root = Path(root)
        self.clock, self.wall = clock, wall
        self.active = False
        self.condition = "normal"
        self.trial = None
        self.path = None
        self.error = ""
        self.config = None
        self.goal = self.style = None
        self.sequence = 0
        self.generation = 0
        self.task_set = None
        self.task = None
        self.block = self.position = 0
        self.generation_id = None
        self.pending_generation = None
        self.available = {}
        self.selected = None

    @property
    def model_allowed(self):
        return not self.active or (self.trial is not None and self.condition in ("B", "C"))

    def start(self, consent, config, order="ABC", *, task_set=None,
              model_ref=None, revision_ref=None, judge_model_ref=None, judge_revision_ref=None):
        if consent is not True or self.active or order not in ORDERS:
            raise ValueError("须明确同意，且不能重复开启会话")
        if task_set is None:
            raise ValueError("须导入任务清单")
        profile_data = make_profile(config, model_ref, revision_ref, judge_model_ref, judge_revision_ref)
        self.task_set = task_set
        self.profile_data = profile_data
        self.participant = uuid.uuid4().hex
        self.session = uuid.uuid4().hex
        self.profile = digest(profile_data)
        self.block, self.position = 1, 0
        self.task = None
        self.order = order
        self.config = config
        self.active = True
        self.condition = order[0]
        self.trial = None
        self.goal = self.style = None
        self.error = ""
        self.sequence = 0
        self.path = self.root / (self.session + ".jsonl")
        self.generation += 1
        self.emit("session_start", profile_data=profile_data)

    def set_condition(self, condition):
        if not self.active or condition not in CONDITIONS:
            raise ValueError("请先开启研究会话")
        if self.trial:
            self.end_trial("aborted")
        if condition != self.condition:
            self.block += 1
            self.position = 0
        self.condition = condition
        self.goal = self.style = None
        self.generation += 1
        self.emit("condition")

    def begin_trial(self, case_id):
        if not self.active or self.trial:
            raise ValueError("请先开启会话或结束当前试次")
        self.task = self.task_set.get(case_id)
        self.position += 1
        self.trial = uuid.uuid4().hex
        self.started = self.clock()
        self.goal = self.style = None
        self.confirmed = False
        self.generation_id = None
        self.pending_generation = None
        self.available = {}
        self.selected = None
        self.generation += 1
        self.emit("trial_start")

    def correct(self, goal, style):
        if not self.trial or self.condition != "C":
            raise ValueError("纠正仅在 C 条件的试次中可用")
        if self.pending_generation:
            self.end_generation(self.pending_generation, "obsolete")
        self.goal, self.style = goal[:500], style[:500]
        self.emit("correct")  # 自由文本永远不传给 emit
        self.generation += 1
        self.selected = None
        self.available = {}

    def trial_settings(self):
        from dataclasses import replace
        if not self.trial:
            raise ValueError("试次未开始")
        return replace(self.config, relationship=self.task.relationship,
                       goal=self.goal if self.goal is not None else GOALS[self.task.goal],
                       style=self.style if self.style is not None else STYLES[self.task.style],
                       condition=self.condition)

    def begin_generation(self):
        if not self.trial or not self.model_allowed:
            return None
        if self.pending_generation:
            self.end_generation(self.pending_generation, "obsolete")
        self.generation_id = uuid.uuid4().hex
        self.pending_generation = self.generation_id
        self.selected = None
        self.available = {}
        self.emit("generate_start", generation_id=self.generation_id)
        return self.generation_id

    def end_generation(self, generation_id, status, count=0):
        if generation_id != self.pending_generation or not self.trial:
            return
        self.pending_generation = None
        if status not in ("failed", "obsolete"):
            self.available[generation_id] = count
        self.emit("generate_end", generation_id=generation_id, status=status, count=count)

    def candidate_event(self, event, generation_id, candidate_index, **metadata):
        if (not self.trial or generation_id != self.generation_id or type(candidate_index) is not int
                or not 0 <= candidate_index < self.available.get(generation_id, 0)):
            return False
        if event == "select":
            self.selected = (generation_id, candidate_index)
        return self.emit(event, generation_id=generation_id, candidate_index=candidate_index, **metadata)

    def confirm(self, success, adopted=None, suggestion_error=None, *, generation_id=None,
                candidate_index=None, final_content="unknown"):
        if not self.trial or self.confirmed:
            raise ValueError("当前试次没有可确认的结果")
        if any(v is not None and type(v) is not bool for v in (success, adopted, suggestion_error)):
            raise ValueError("结果必须是明确布尔值或未知")
        if final_content not in ("unknown", "verbatim", "edited", "not_used"):
            raise ValueError("最终内容状态不合法")
        linked = (generation_id, candidate_index) == self.selected and self.selected is not None
        if self.condition == "A" or not linked:
            adopted = suggestion_error = None
            generation_id = candidate_index = None
            final_content = "unknown"
        elif final_content not in ("verbatim", "not_used"):
            # 修改后的内容无正文核对，不能归因于原候选的错误。
            adopted = suggestion_error = None
        elif (final_content == "verbatim" and adopted is not True
              or final_content == "not_used" and adopted is not False):
            raise ValueError("最终内容与采纳回答矛盾")
        if self.pending_generation:
            self.end_generation(self.pending_generation, "obsolete")
        self.emit("outcome", success=success, adopted=adopted, suggestion_error=suggestion_error,
                  generation_id=generation_id, candidate_index=candidate_index, final_content=final_content)
        self.confirmed = True
        self.end_trial("complete")

    def end_trial(self, status="aborted"):
        if self.trial:
            if self.pending_generation:
                self.end_generation(self.pending_generation, "obsolete")
            self.emit("trial_end", status=status)
            self.trial = None
            self.goal = self.style = None
            self.task = None
            self.available = {}
            self.selected = None
            self.generation_id = None
            self.generation += 1

    def stop(self):
        if self.active:
            self.end_trial("aborted")
            self.emit("session_end")
        self.active = False
        self.condition = "normal"
        self.config = None
        self.goal = self.style = None
        self.generation += 1

    def emit(self, event, **metadata):
        if not self.active or not isinstance(event, str) or event not in EVENTS:
            return False
        if not self.trial and event not in {"session_start", "session_end", "condition"}:
            return False
        metadata = {k: v for k, v in metadata.items() if k in METADATA.get(event, set())}
        self.sequence += 1
        row = {"schema": 2, "synthetic": self.task_set.synthetic, "participant": self.participant,
               "session": self.session, "trial": self.trial, "condition": self.condition,
               "event": event, "timestamp": self.wall(), "sequence": self.sequence,
               "elapsed_ms": max(0, round((self.clock() - self.started) * 1000)) if self.trial else 0,
               "profile": self.profile, "order": self.order,
               "task_set_version": self.task_set.version, "task_set_hash": self.task_set.fingerprint,
               "case_id": self.task.case_id if self.trial else None,
               "task_group": self.task.task_group if self.trial else None,
               "difficulty": self.task.difficulty if self.trial else None,
               "split": self.task.split if self.trial else None,
               "block": self.block, "position": self.position if self.trial else 0}
        if event == "session_start":
            row["profile_data"] = dict(self.profile_data)
        if "generation_id" in metadata:
            value = metadata["generation_id"]
            import re
            if value is None or isinstance(value, str) and re.fullmatch(r"[0-9a-f]{32}", value):
                row["generation_id"] = value
        if metadata.get("final_content") in ("unknown", "verbatim", "edited", "not_used"):
            row["final_content"] = metadata["final_content"]
        for key in ("candidate_index", "count"):
            value = metadata.get(key)
            if type(value) is int and 0 <= value <= (2 if key == "candidate_index" else 3):
                row[key] = value
        if event == "outcome" and metadata.get("candidate_index") is None:
            row["candidate_index"] = None
        if isinstance(metadata.get("status"), str) and metadata["status"] in STATUS:
            row["status"] = metadata["status"]
        for key in ("success", "adopted", "suggestion_error"):
            if key in metadata and (metadata[key] is None or type(metadata[key]) is bool):
                row[key] = metadata[key]
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            return True
        except (OSError, ValueError, TypeError):
            self.error = "研究日志写入失败；本会话数据可能不完整，请勿据此报告完整实验结果。"
            return False