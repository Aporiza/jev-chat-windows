# -*- coding: utf-8 -*-
"""Qt 主线程接收采集状态、调度分析并核验填入。发送始终由用户操作。"""
import ctypes
import multiprocessing
import queue
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from app import settings, update, worker
from app.capture import find_chat_hwnd, window_identity
from app.fill import fill
from app.overlay import Overlay
from app.version import VERSION
from core.engine import ObsoleteAnalysis, analyze
from core.desktop_reply import assist
from core import group_reply
from core.native_reply import prefer
from core.research import ResearchSession
from core.study import load_task_set

_DEBOUNCE = 0.45


@dataclass(frozen=True)
class Version:
    session: int
    frame: int
    title: str
    messages: int
    target: int
    config: int


chats = {}
state = {"session": 0, "config": 0, "version": None, "layout": None,
         "hwnd": None, "identity": None, "chat": "", "wanted": None, "inflight": None}
results = queue.Queue()
fill_results = queue.Queue()
update_result = queue.Queue()
research = ResearchSession(Path(settings._ROOT) / "research-data")
generation_trials = {}
study_tasks = None


def chat_of(title):
    return chats.setdefault(title, {"history": deque(maxlen=60), "result": None, "rev": 0,
                                    "target_rev": 0, "target": None, "profiles": {}, "nickname": "", "fresh": 0, "senders": [], "eligible": False})


def target_of(title):
    chat = chat_of(title)
    if chat["target"] in chat["senders"]:
        return chat["target"]
    if chat["history"]:
        return chat["history"][-1][2]  # 未识别到最新发言人时不沿用旧名字
    return None


def is_current(version):
    """采集线程已看见而 OCR 队列尚未处理的变化也使结果立即失效。"""
    return (version is not None and state["version"] == version
            and capture_on.is_set() and epoch.value == version.frame)


def same_conversation(version, current):
    """A new baseline increments target_rev even when the next chat has the same title."""
    return (current is not None and version.session == current.session
            and version.title == current.title and version.target == current.target
            and version.config == current.config)


def can_finish_request(version):
    """Keep a dispatched request alive across incoming messages, never across a switch."""
    current = state["version"]
    if research.active:
        return is_current(version)
    return (capture_on.is_set() and same_conversation(version, current)
            and chats[version.title]["eligible"])


def matching_frame(version):
    """Only a verified redraw with identical message revision may reuse an answer."""
    current = state["version"]
    if (not research.active and same_conversation(version, current)
            and version.messages == current.messages and is_current(current)):
        return current
    return version


def can_fill(result):
    version = result.get("version") if result else None
    return bool(research.model_allowed and is_current(version) and ov.current_chat() == version.title
                and chat_of(version.title)["result"] is result
                and result.get("candidates") and result.get("status") not in ("boundary", "uncertain"))


def fill_reply(text, result, at_prefix=False):
    def valid():
        return can_fill(result)

    if not valid() or text not in result["candidates"]:
        raise RuntimeError("当前会话或消息已变化，请复制建议并自行检查")
    target = result.get("reply_to")
    if target and at_prefix:
        text = f"@{target} " + text
    fill(state["hwnd"], state["identity"], state["layout"], text, valid)


def request_fill(text):
    result = ov.displayed_result()
    if not can_fill(result) or state.get("filling"):
        raise RuntimeError("当前建议不可填入")
    at_prefix = ov.at_prefix_enabled()
    state["filling"] = True

    def run():
        try:
            fill_reply(text, result, at_prefix)
        except Exception:
            filled = False
        else:
            filled = True
        fill_results.put((result, filled, result["candidates"].index(text)))

    threading.Thread(target=run, daemon=True).start()
    return False  # Qt 后续从队列更新状态。


def spawn_worker():
    global q, epoch, child
    q = multiprocessing.Queue()
    epoch = multiprocessing.RawValue("L", 0)  # 32 位对齐的采集版本，无跨进程锁
    state["session"] += 1
    capture_on.set()
    child = multiprocessing.Process(
        target=worker.run,
        args=(q, state["hwnd"], capture_on, debug_on, state["app"], epoch, state["identity"]),
        daemon=True)
    child.start()


def clear_capture(reason=""):
    global child
    # 必须在清空标题前结束研究试次；恢复采集不自动恢复任务或纠正。
    if research.active:
        discard_research_candidates()
        research.end_trial("aborted")
        ov.set_research_state(research)
    capture_on.clear()
    state.update(version=None, layout=None, chat="", wanted=None, hwnd=None, identity=None)
    ov.set_chat("")
    ov.invalidate_replies()
    ov.set_busy(False)
    ov.set_capture(False, reason)
    if child is not None:
        child.terminate()
        child.join(timeout=0.25)
        child = None
        q.close()


def set_debug(on):
    global dbg
    if not on:
        debug_on.clear()
        if dbg is not None:
            dbg.hide()
        return
    if dbg is None:
        from app.debugwin import DebugWindow

        dbg = DebugWindow(on_close=on_debug_closed)
    dbg.show()
    debug_on.set()


def on_debug_closed():
    debug_on.clear()
    ov.set_debug_switch(False)
    settings.save(debug_view_on=False)


def on_toggle_capture(on):
    if not on:
        clear_capture()
    elif child is None:
        try:
            hwnd, app = find_chat_hwnd()
            identity = window_identity(hwnd)
            if not identity:
                raise RuntimeError("未找到可确认的聊天窗口")
        except RuntimeError:
            ov.set_capture(False, "未找到聊天窗口，打开后再开启采集")
            return
        state.update(hwnd=hwnd, identity=identity, app=app.key)
        spawn_worker()


def analyze_bg(messages, version, config, target, *, intent="", reserve=None, memory="{}",
               focus=None, group_key=None):
    def current():
        return is_current(matching_frame(version))

    def receiving():
        return can_finish_request(version)

    try:
        if (focus and not focus.target) or (getattr(config, "condition", "normal") == "normal" and config.judge_backend == "llm"):
            result = assist(messages, config, target, intent, reserve, memory, current,
                            focus=focus, can_finish=receiving)
        else:
            result = analyze(
                focus.rows if focus else messages, config.relationship, context=config.context, model=config.draft_model or None,
                provider=config.draft_provider, base_url=config.draft_base_url or None,
                reply_to=target, style=config.style, thinking=config.thinking,
                jev_provider=config.jev_provider, jev_model=config.jev_model or None,
                goal=config.goal, jev_key=config.jev_key, llm_key=config.llm_key,
                judge_backend=config.judge_backend, condition=getattr(config, "condition", "normal"),
                is_current=current, can_finish=receiving)
        if focus:
            result["group_key"] = group_key
            if any("@" in t or "＠" in t for t in result.get("candidates", [])):
                result.update(candidates=[], best_index=None, best_reply=None, status="wait",
                              native={"note":"候选中包含未经确认的群成员提及，已暂停建议。"})
        results.put(("ok", result, version))
    except ObsoleteAnalysis:
        results.put(("obsolete", None, version))
    except Exception:
        # 服务返回可能含请求正文和密钥；界面只提示操作原因。
        results.put(("error", None, version))


def check_update_bg():
    result = update.check_latest(VERSION)
    if result:
        update_result.put(result)


def update_version(stamp, title):
    chat = chat_of(title)
    state["version"] = Version(state["session"], stamp, title, chat["rev"],
                               chat["target_rev"], state["config"])


def schedule(title):
    if title == state["chat"] and state["version"] and chat_of(title)["eligible"]:
        state["wanted"] = (title, time.monotonic() + _DEBOUNCE)


def start_pending(intent='', reserve=None):
    wanted = state["wanted"]
    version = state["version"]
    if (not wanted or state["inflight"] or time.monotonic() < wanted[1]
            or not is_current(version) or wanted[0] != version.title):
        return
    state["wanted"] = None
    if not research.model_allowed:
        ov.set_status("A 人工条件：请自行回复，不调用模型。" if research.condition == "A"
                      else "研究会话：请显式开始试次。")
        return
    config = research.trial_settings() if research.active else settings.analysis_settings(version.title)
    if not config.llm_key or (getattr(config, "judge_backend", "llm") == "jev" and not config.jev_key):
        ov.set_status("请先配置语言模型；仅 Jev 后端需要额外判断密钥", "warning")
        gid = research.begin_generation()
        if gid:
            research.end_generation(gid, "failed")
        return
    chat = chat_of(version.title)
    target = target_of(version.title) if config.reply_target else None
    messages = tuple(chat["history"])
    focus = group_key = None
    if (not research.active and getattr(config, "judge_backend", None) in ("llm", "jev")
            and (chat["senders"] or group_reply.scope_needed(messages[-config.context:]))):
        if config.reply_target:
            focus = group_reply.route(messages, chat["nickname"], chat["target"],
                                      config.context, fresh=chat["fresh"])
        else:
            focus = group_reply.Focus(note="检测到群聊消息。请开启群聊助手，核对昵称或指定回复对象。")
        target = focus.target
        if target:
            # Only reuse within the same capture, settings, explicit choice and speaker thread.
            last = max(i for i, m in enumerate(messages) if m[0] == "her" and m[2] == target)
            group_key = (version.session, version.config, version.target, target,
                         chat["fresh"] - len(messages) + last, focus.rows, focus.pending)
            cached = chat["result"]
            if not intent and cached and cached.get("group_key") == group_key:
                current = dict(cached, version=version)
                chat["result"] = current
                if ov.current_chat() == version.title:
                    ov.show(current)
                return
    state["inflight"] = version
    if research.active:
        gid = research.begin_generation()
        generation_trials[version] = (research.session, research.trial, gid)
        ov.clear_outcome_reference()
    ov.set_busy(True)
    threading.Thread(target=analyze_bg,
                     args=(messages, version, config, target),
                     kwargs=dict(intent=intent, reserve=reserve, focus=focus, group_key=group_key,
                                 memory=chat["profiles"].get(target, "{}")), daemon=True).start()


def native_current(result):
    if not result or not result.get("native") or research.active:
        return False
    version = result.get("version")
    return (is_current(version) and state["chat"] == version.title == ov.current_chat()
            and chat_of(version.title)["result"] is result and state["inflight"] is None)


def native_action(result, action, value=None):
    if not native_current(result):
        ov.set_status("这条消息已变化，操作未生效。", "warning")
        return
    version = result["version"]
    chat = chat_of(version.title)
    target = result.get("reply_to")
    data = result["native"]
    if action == "reset":
        chat["profiles"].pop(target, None)
        ov.set_status("已清除此对话对象的本次偏好。")
    elif action == "prefer" and not data.get("voted") and value in range(len(result["candidates"])):
        chat["profiles"][target] = prefer(chat["profiles"].get(target, "{}"), data["scope"],
                                         result["candidates"][value], data["strategies"][value])
        data["voted"] = True
        ov.set_status("已记住此场景的表达偏好，后续推荐生效。", "success")
    elif action in ("accept", "decline", "clarify", "wait") and result["status"] == "decision":
        chat["result"] = None
        state["config"] += 1
        update_version(version.frame, version.title)
        ov.invalidate_replies()
        state["wanted"] = (version.title, 0)
        start_pending(action, value if action=="accept" else None)


def on_group_alias(title, nickname):
    if research.active or title != state["chat"] or title != ov.current_chat():
        return
    nickname = nickname.strip().lstrip("@＠").strip()
    if nickname and nickname != "我" and not group_reply.valid_name(nickname):
        ov.set_status("请使用与群聊中完全相同的昵称，不要输入空格或群体称呼。", "warning")
        return
    chat = chat_of(title)
    if chat["nickname"] != nickname:
        chat["nickname"] = nickname
        change_focus(title, None)
        ov.set_targets(title, chat["senders"], None, nickname)


def on_target_change(title, name):
    if research.active:
        return  # 研究会话的回复对象由冻结配置和任务决定，不开放额外操纵。
    chat = chat_of(title)
    if (name is not None and name not in chat["senders"]) or name == chat["target"]:
        return
    change_focus(title, name)


def change_focus(title, name):
    chat = chat_of(title)
    chat["target"] = name
    chat["target_rev"] += 1
    version = state["version"]
    if version and title == version.title:
        update_version(version.frame, title)
        ov.invalidate_replies()
        schedule(title)


def on_settings_saved():
    state["config"] += 1
    version = state["version"]
    if version:
        update_version(version.frame, version.title)
        schedule(version.title)
    ov.invalidate_replies()


def research_generation_end(version, status, count=0):
    token = generation_trials.pop(version, None)
    if research.active and token and token[:2] == (research.session, research.trial):
        research.end_generation(token[2], status, count)
        return token[2]
    return None


def discard_research_candidates():
    """条件/试次/纠正变化不能保留可复制的旧条件候选。"""
    for version in list(generation_trials):
        research_generation_end(version, "obsolete")
    state["config"] += 1
    state["wanted"] = None
    version = state["version"]
    if version:
        update_version(version.frame, version.title)
    for chat in chats.values():
        chat["result"] = None
    ov.show_cached(None)
    ov.set_busy(False)


def research_event(event, result=None, **metadata):
    if not research.active or not research.trial:
        return
    if result is not None:
        if result.get("research_token") != (research.session, research.trial):
            return
        gid = result.get("generation_id")
        idx = metadata.pop("candidate_index", None)
        if research.candidate_event(event, gid, idx, **metadata) and event == "select":
            ov.set_outcome_reference(gid, idx, result["candidates"][idx])
    else:
        research.emit(event, **metadata)


def on_research_action(action, **values):
    """只在 Qt 主线程操作研究状态；纠正文本不持久化到普通设置。"""
    global study_tasks
    try:
        if action == "import_tasks":
            if research.active:
                raise ValueError("会话中不可替换清单")
            study_tasks = load_task_set(values["path"])
            ov.set_task_manifest(study_tasks)
            ov.set_status("任务清单已严格校验；synthetic 标识及基线已载入。")
            return
        if action == "export":
            from core.evaluation import export_csv, load_events
            if research.path is None:
                raise ValueError("还没有研究日志")
            export_csv(load_events(research.path), research.path.with_suffix(".csv"))
            ov.set_status("已导出本地研究 CSV（research-data）；不包含聊天或候选。", "success")
            return
        if action == "manual_edit":
            research_event("manual_edit")
            return
        if action == "start":
            if values.get("consent") is not True or research.active:
                raise ValueError("请先明确同意研究记录")
            config = settings.analysis_settings(state["chat"])
            discard_research_candidates()
            research.start(True, config, values.get("order", "ABC"), task_set=study_tasks,
                           model_ref=values.get("model_ref"), revision_ref=values.get("revision_ref"),
                           judge_model_ref=values.get("judge_model_ref"),
                           judge_revision_ref=values.get("judge_revision_ref"))
        elif action == "stop":
            discard_research_candidates()
            research.stop()
        elif action == "condition":
            discard_research_candidates()
            research.set_condition(values["condition"])
        elif action == "begin":
            if not research.active or research.trial:
                raise ValueError("请先开启会话或结束试次")
            discard_research_candidates()
            if not state["chat"] or not is_current(state["version"]):
                raise ValueError("请先确认采集窗口")
            research.begin_trial(values.get("case_id"))
        elif action == "correct":
            if not research.trial or research.condition != "C":
                raise ValueError("仅 C 条件试次可纠正")
            discard_research_candidates()
            research.correct(values.get("goal", ""), values.get("style", ""))
        elif action == "confirm":
            discard_research_candidates()
            research.confirm(values.get("success"), values.get("adopted"), values.get("suggestion_error"),
                             generation_id=values.get("generation_id"), candidate_index=values.get("candidate_index"),
                             final_content=values.get("final_content", "unknown"))
        elif action == "abort":
            discard_research_candidates()
            research.end_trial()
        else:
            raise ValueError("未知研究操作")
        ov.set_research_state(research)
        if action in ("begin", "correct") and research.model_allowed:
            title = state["chat"]
            if title and state["version"]:
                # 显式开始试次允许对已确认基线生成；不绕过窗口版本核验。
                history = chat_of(title)["history"]
                if history and history[-1][0] == "her":
                    chat_of(title)["eligible"] = True
                    schedule(title)
        ov.set_status(research.error or ("研究状态已更新；仅当前试次记录元数据。" if research.active
                                        else "已退出研究，恢复正常使用；不再记录研究数据。"),
                      "warning" if research.error else "idle")
    except (ValueError, OSError):
        ov.set_status("研究操作未完成：请检查同意、试次状态或日志完整性/目录权限。", "warning")


def accept_frame(stamp, title, layout, transition, new, visible):
    previous = state["chat"]
    if research.active and research.trial and previous and title != previous:
        discard_research_candidates()
        research.end_trial("aborted")
        ov.set_research_state(research)
    # History stores the messages. One pending wake-up represents the entire burst.
    # Redraws must neither consume the wake-up nor restart its debounce timer.
    continuing = bool(title and title == previous and transition in ("append", "stable"))
    if not continuing:
        state.update(version=None, wanted=None)
    state.update(layout=None, chat=title)
    ov.invalidate_replies()
    if title != previous:
        ov.set_chat(title)
    if not title:
        ov.set_status("会话标题或消息区无法确认，已暂停生成和填入", "warning")
        return

    chat = chat_of(title)
    if transition in ("baseline", "uncertain") or title != previous:
        # A title is not a stable group ID. Never reuse a member binding across a new baseline.
        if chat["senders"] or chat["nickname"]:
            chat["nickname"] = ""
            chat["profiles"].clear()
            chat["result"] = None
        chat["history"].clear()
        chat["senders"].clear()
        chat["target"] = None
        chat["target_rev"] += 1
        chat["fresh"] = 0
        chat["eligible"] = False
        chat["rev"] += 1
        relevant = visible
    else:
        relevant = new
        if new:
            chat["fresh"] += len(new)
            chat["rev"] += 1
            chat["eligible"] = new[-1][0] == "her"
    for who, name, text in relevant:
        chat["history"].append((who, text, name))
        if who == "her" and name:
            if name in chat["senders"]:
                chat["senders"].remove(name)
            chat["senders"].insert(0, name)
            del chat["senders"][60:]
    for who, name, text in new:
        ov.log_message(who, text, name, chat=title)
    ov.set_targets(title, chat["senders"], chat["target"], chat["nickname"])
    if (new and not chat["eligible"] and chat["senders"] and not research.active
            and new[-1][0] == "me" and group_reply.addressed(new[-1][2])):
        chat["eligible"] = bool(group_reply.route(chat["history"], chat["nickname"],
                                                 fresh=chat["fresh"]).pending)

    if transition == "uncertain":
        ov.set_status("消息顺序暂时无法确认，等待可确认的新消息", "warning")
        return
    if transition == "baseline":
        ov.set_status("已确认当前会话，等待新消息")
    state["layout"] = layout
    update_version(stamp, title)
    if new and not chat["eligible"]:
        state["wanted"] = None
        ov.set_busy(False)
        ov.set_status("你已回复，等待对方的新消息")
    elif new:
        schedule(title)
        active = state["inflight"]
        if active and same_conversation(active, state["version"]) and not research.active:
            ov.set_status("新消息已暂存，当前请求结束后会合并更新建议。", "busy")
    elif research.active and state["inflight"] and continuing:
        schedule(title)
    elif (transition == "stable" and not research.active and not state["inflight"]
          and not state["wanted"] and chat["eligible"] and chat["result"]):
        cached = chat["result"]
        previous_version = cached.get("version")
        if previous_version and matching_frame(previous_version) == state["version"]:
            chat["result"] = dict(cached, version=state["version"])
            if ov.current_chat() == title:
                ov.show(chat["result"])


def drain():
    while child is not None and capture_on.is_set():
        try:
            message = q.get_nowait()
        except queue.Empty:
            break
        kind, *data = message
        if kind == "frame":
            accept_frame(*data)
        elif kind == "debug" and dbg is not None:
            dbg.show_packet(data[0])
        elif kind == "resumed":
            ov.set_capture(True)
        elif kind == "dead":
            clear_capture(data[0])
            return
    # multiprocessing.Queue 的 feeder 可能尚未将对应帧送到 Qt。
    if state["version"] and not is_current(state["version"]):
        ov.invalidate_replies()
    if child is not None and not child.is_alive():
        clear_capture("采集已停止，请确认聊天窗口已打开")


def tick():
    try:
        drain()
        while not fill_results.empty():
            filled_result, filled, candidate_index = fill_results.get_nowait()
            state["filling"] = False
            research_event("fill", filled_result, status="ok" if filled else "failed", candidate_index=candidate_index)
            if ov.displayed_result() is filled_result and capture_on.is_set():
                if filled:
                    ov.set_status("已填入，请确认内容后发送。", "success")
                else:
                    ov.set_status("未能确认当前输入框，请复制后自行粘贴。", "warning")
        while not update_result.empty():
            ov.set_update(*update_result.get_nowait())
        while not results.empty():
            kind, result, version = results.get_nowait()
            original = version
            version = matching_frame(original)
            gid = research_generation_end(version, "obsolete" if not is_current(version)
                                    else "failed" if kind == "error" else
                                    result.get("status", "ok") if result else "obsolete",
                                    len(result.get("candidates", [])) if result else 0)
            if state["inflight"] == original:
                state["inflight"] = None
                ov.set_busy(False)
                # The capture epoch can advance before OCR delivers the corresponding
                # frame. Preserve a wake-up until that frame is verified or discarded.
                if (not research.active and not state["wanted"]
                        and (not is_current(version) or kind == "obsolete")
                        and can_finish_request(original)):
                    schedule(original.title)
            if not is_current(version):
                continue
            if kind == "ok":
                result["version"] = version
                if research.active:
                    result["research_token"] = (research.session, research.trial)
                    result["generation_id"] = gid
                chat_of(version.title)["result"] = result
                if ov.current_chat() == version.title:
                    ov.show(result)
            elif kind == "error":
                ov.set_status("生成失败，请检查网络和服务设置；收到新消息后会重试。", "error")
        start_pending()
        if research.active and research.error:
            ov.set_status(research.error, "warning")
    except Exception:
        traceback.print_exc()
    ov.after(50, tick)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    ctypes.windll.user32.SetProcessDPIAware()
    capture_on, debug_on = multiprocessing.Event(), multiprocessing.Event()
    child = dbg = None
    ov = Overlay(on_fill=request_fill, can_fill=can_fill,
                 native_action=native_action, native_current=native_current,
                 on_toggle_capture=on_toggle_capture, on_target_change=on_target_change, on_group_alias=on_group_alias,
                 on_toggle_debug=set_debug, on_settings_saved=on_settings_saved,
                 on_research_action=on_research_action, on_research_event=research_event,
                 result_of=lambda title: chats.get(title, {}).get("result"))
    on_toggle_capture(True)
    if settings.debug_view():
        set_debug(True)
    if not settings.has_key():
        ov.set_status("请先在设置中配置模型", "warning")
        ov.after(0, ov.open_settings)
    if settings.check_update() and update.parse_version(VERSION):
        threading.Thread(target=check_update_bg, daemon=True).start()
    ov.after(50, tick)
    try:
        ov.run()
    finally:
        for version in list(generation_trials):
            research_generation_end(version, "obsolete")
        research.stop()
        if child is not None:
            child.terminate()
