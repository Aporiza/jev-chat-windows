"""仅测试用显式 synthetic 配置；生产状态机不提供隐式清单或模型登记。"""
from pathlib import Path

from app.settings import AnalysisSettings
from core.research import ResearchSession as ProductionSession
from core.study import load_task_set

TASKS = Path(__file__).parent / "fixtures" / "synthetic-tasks.json"


def config():
    return AnalysisSettings("friends", "private normal style", "private normal goal", 10, False,
                            False, "openrouter", "private jev model", "deepseek", "private model",
                            "https://private.invalid/?key=private", "private jev key", "dummy", "llm")


class ResearchSession(ProductionSession):
    def start(self, consent, configuration=None, order="ABC", **kwargs):
        if not isinstance(configuration, AnalysisSettings):
            configuration = config()
        kwargs.setdefault("task_set", load_task_set(TASKS))
        kwargs.setdefault("model_ref", "MODEL-0001")
        kwargs.setdefault("revision_ref", "REV-0001")
        return super().start(consent, configuration, order, **kwargs)

    def begin_trial(self, case_id="SYN-0001"):
        return super().begin_trial(case_id)


def selected_generation(session, count=2, index=0):
    gid = session.begin_generation()
    session.end_generation(gid, "complete", count)
    session.candidate_event("select", gid, index)
    return gid


def confirm_selected(session, success, adopted, error, index=0):
    gid = selected_generation(session, index=index)
    session.confirm(success, adopted, error, generation_id=gid, candidate_index=index,
                    final_content="verbatim" if adopted is True else "not_used" if adopted is False else "unknown")