# -*- coding: utf-8 -*-
"""浅色置顶回复助手：回复建议和独立设置页。发送始终由用户确认。"""
import threading
from datetime import datetime
from math import isfinite
from types import SimpleNamespace

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QPushButton, QSizeGrip, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)
from qfluentwidgets import (
    BodyLabel, CardWidget, CheckBox, ComboBox, EditableComboBox, FluentIcon as FIF,
    HyperlinkButton, IndeterminateProgressBar, LineEdit, PlainTextEdit,
    PrimaryPushButton, PushButton, ScrollArea, SpinBox, SwitchButton, Theme, TransparentToolButton,
    setCustomStyleSheet, setFont, setTheme, setThemeColor,
)

from app import settings
from app.version import VERSION
from core import jev_client, llm, providers
from core.questions import CHOICE_LABELS
from app.i18n import T, bind

_LOG_LINES = 300
_MUTED = "#68776f"
_GREEN = "#18794e"
_RELATIONSHIPS = [
    ("未指定", "unspecified"),
    ("恋人", "romantic partners"), ("朋友", "friends"), ("同事", "colleagues"),
    ("家人", "family"), ("自定义", None),
]


def _choice(answers, name):
    return T(CHOICE_LABELS[name].get((answers.get(name) or {}).get("choice"), "暂未判断"))


class _FitCombo(ComboBox):
    """长名字不撑开窄布局。按钮上按当前宽度省略；条目仍是全文，findText 靠它。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = ""
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def setText(self, text):
        self._full = text or ""
        QPushButton.setText(self, self._elide(self._full))
        if self._full and self.text() != self._full:
            self.setToolTip(self._full)

    def setPlaceholderText(self, text):
        index = self.currentIndex()
        super().setPlaceholderText(text)
        # Fluent ComboBox 会连第 0 项一起覆盖；重译占位文案时保留当前会话。
        if index >= 0:
            self.setCurrentIndex(index)
            self.setText(self.itemText(index))

    def minimumSizeHint(self):
        hint = QPushButton.minimumSizeHint(self)
        return QSize(48, hint.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        shown = self._elide(self._full)
        if shown != self.text():
            QPushButton.setText(self, shown)
        if self._full and shown != self._full:
            self.setToolTip(self._full)

    def _elide(self, text):
        # 右侧箭头大约 28px。还没排上版时先按一个窄宽度省略，避免最小宽度被整句名字撑开。
        avail = self.width() - 36 if self.width() > 64 else 120
        return self.fontMetrics().elidedText(text, Qt.ElideRight, max(24, avail))


def _label(text="", size=14, color=None, bold=False, parent=None):
    label = BodyLabel(text, parent)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setMinimumWidth(0)
    label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    setFont(label, size, QFont.DemiBold if bold else QFont.Normal)
    if color:
        qss = f"BodyLabel {{ color: {color}; background: transparent; }}"
        setCustomStyleSheet(label, qss, qss)
    return label


def _tlabel(source, *args, **kwargs):
    return bind(_label("", *args, **kwargs), source)


def _tool(icon, title, callback, parent=None):
    button = TransparentToolButton(icon, parent)
    button.setFixedSize(32, 32)
    bind(button, title, "setToolTip")
    bind(button, title, "setAccessibleName")
    button.clicked.connect(callback)
    return button


class _Surface(CardWidget):
    def __init__(self, parent=None, accent=False):
        self.accent = accent
        super().__init__(parent)
        self.setBorderRadius(12)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def _normalBackgroundColor(self):
        return QColor("#edf7f0" if self.accent else "#ffffff")

    def _hoverBackgroundColor(self):
        return self._normalBackgroundColor()

    def _pressedBackgroundColor(self):
        return self._normalBackgroundColor()


class _Fetched(QObject):
    """取模型列表的后台线程 → 主线程：哪一组（SimpleNamespace）、取回来的模型 id、失败原因（成功是空串）。
    Qt 不让跨线程碰控件，信号是跨线程唯一干净的路。"""
    done = Signal(object, list, str)


class _TitleBar(QWidget):
    """只有标题栏可拖动，选择正文或按按钮不会意外移动窗口。"""
    def __init__(self, parent):
        super().__init__(parent)
        self._drag = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.window().pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag = None
        super().mouseReleaseEvent(event)


class _MainWindow(QWidget):
    """窗口大小变了就叫 Overlay 重新排布；断点没跨过时 _relayout 自己不做事，这里不用防抖。"""
    def __init__(self, relayout):
        super().__init__()
        self._relayout = relayout

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout(event.size().width(), event.size().height())


class _ReplyCard(_Surface):
    def __init__(self, owner, index, recommended=False, number=1, score=None):
        super().__init__(accent=recommended)
        box = QVBoxLayout(self)
        self.box = box
        box.setSpacing(10)
        top = QHBoxLayout()

        def title():
            label = T("推荐回复") if recommended else f"{T('备选')} {number}"
            return label if score is None else f"{label} · {round(score * 100)}%"

        top.addWidget(_tlabel(title, 12, _GREEN if recommended else _MUTED, True))
        self.copyButton = _tool(FIF.COPY, "复制这条回复", lambda: owner._copy(index), self)
        self.copyButton.setFixedSize(24, 24)
        top.addWidget(self.copyButton)
        box.addLayout(top)
        self.text = _label(owner.cands[index], 15)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.text)
        bottom = QHBoxLayout()
        self.vote = None
        if owner._result.get("native") and owner.native_action:
            shown = owner._result
            self.vote = PushButton("更像我", self)
            self.vote.setToolTip("只在本次运行中记住这个会话的表达偏好，不会发送这句话。")
            self.vote.clicked.connect(lambda: owner._vote(shown, index))
            self.vote.setEnabled(owner.native_current(shown) and not shown["native"].get("voted"))
            bottom.addWidget(self.vote)
        bottom.addStretch(1)
        self.fillButton = bind((PrimaryPushButton if recommended else PushButton)("", self), "填入")
        bind(self.fillButton, lambda: T("填入 {reply}").format(reply=title()), "setAccessibleName")
        self.fillButton.clicked.connect(lambda: owner._fill(index))
        bottom.addWidget(self.fillButton)
        box.addLayout(bottom)
        self.set_compact(owner._compact)

    def set_available(self, enabled):
        self.fillButton.setEnabled(enabled)
        self.copyButton.setEnabled(True)

    def set_compact(self, compact):
        self.box.setContentsMargins(12, 8, 12, 8) if compact else self.box.setContentsMargins(16, 12, 16, 12)
        self.fillButton.setMinimumWidth(80 if compact else 100)


class Overlay:
    def __init__(self, on_fill, on_toggle_capture=None, on_target_change=None, result_of=None,
                 on_toggle_debug=None, can_fill=None, on_settings_saved=None,
                 on_research_action=None, on_research_event=None,
                 native_action=None, native_current=None, on_group_alias=None):
        """result_of(会话名) → 那个会话上次的结果或 None；切着看别的会话时用它把旧结果放回来。
        on_target_change(会话名, 人名) → 用户在群里挑了回复对象。
        on_toggle_debug(开不开) → 开关调试视图那个独立窗口。"""
        self.app = QApplication.instance() or QApplication([])
        setTheme(Theme.LIGHT)
        setThemeColor(_GREEN, save=False)
        self.native_action = native_action
        self.native_current = native_current or (lambda r: False)
        self.on_fill = on_fill
        self.on_toggle_capture = on_toggle_capture
        self.on_target_change = on_target_change
        self.on_group_alias = on_group_alias
        self.groupNames = {}
        self._aliasTitle = None
        self.on_toggle_debug = on_toggle_debug
        self.result_of = result_of
        self.can_fill = can_fill or (lambda result: True)
        self.on_settings_saved = on_settings_saved
        self.on_research_action = on_research_action
        self.on_research_event = on_research_event
        self._research_active = False
        self._result = None
        self._preferences_chat = ""
        self.cands = []
        self.cards = []
        self._busy = False
        self._current = False
        self._compact = None  # 断点模式：None 保证 _relayout 第一次调用必定生效
        self._pageLayouts = []
        self._hintLabels = []
        self.feeds = {}  # {会话名: [(who, name, text, timestamp)]}
        self._feed_entries = []
        self.counts = {}  # {会话名: 消息条数}
        self.hers = {}  # {会话名: 对方最近一句}
        self.targets = {}  # {会话名: ([发言人], 当前回复对象)}
        self._chat = ""  # 微信当前开着的会话
        self._shown = ""  # 界面上正在看的会话（浏览时和上面不一样）
        self.win = _MainWindow(self._relayout)
        self.win.setObjectName("assistantWindow")
        self.win.setWindowTitle("JevChat-Windows")
        self.win.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.win.setStyleSheet(
            "QWidget#assistantWindow { background: #f5f7f6; border: 1px solid #dce3de; border-radius: 14px; }"
        )
        self.win.setMinimumWidth(320)
        self.win.setMaximumWidth(640)
        outer = QVBoxLayout(self.win)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        header = _TitleBar(self.win)
        title = QHBoxLayout(header)
        title.setContentsMargins(18, 12, 10, 10)
        title.setSpacing(8)
        name = _label("Jev", 20, "#233c2f", True)
        name.setFixedWidth(40)
        name.setAttribute(Qt.WA_TransparentForMouseEvents)
        title.addWidget(name)
        self.subtitle = _label("JevChat-Windows", 12, _MUTED)
        self.subtitle.setAttribute(Qt.WA_TransparentForMouseEvents)
        title.addWidget(self.subtitle, 1)
        self.captureSwitch = SwitchButton(header)
        bind(self.captureSwitch, "采集中", "setOnText")
        bind(self.captureSwitch, "已暂停", "setOffText")
        bind(self.captureSwitch, "开启或暂停采集", "setToolTip")
        bind(self.captureSwitch, "开启或暂停采集", "setAccessibleName")
        self.captureSwitch.setChecked(True)
        self.captureSwitch.checkedChanged.connect(self._capture_toggled)
        title.addWidget(self.captureSwitch)
        self.settingsButton = _tool(FIF.SETTING, "设置", self.open_settings, header)
        title.addWidget(self.settingsButton)
        title.addWidget(_tool(FIF.REMOVE, "最小化", self.win.showMinimized, header))
        title.addWidget(_tool(FIF.CLOSE, "关闭助手", self.win.close, header))
        outer.addWidget(header)
        self.updateBar = QWidget(self.win)
        update_row = QHBoxLayout(self.updateBar)
        update_row.setContentsMargins(18, 4, 8, 4)
        update_row.setSpacing(8)
        self.updateLabel = _label("", 12, _GREEN, True)
        update_row.addWidget(self.updateLabel, 1)
        self.updateLink = bind(HyperlinkButton("", "", self.updateBar), "去下载")
        self.updateLink.setFixedHeight(24)
        update_row.addWidget(self.updateLink)
        closeUpdate = TransparentToolButton(FIF.CLOSE, self.updateBar)
        closeUpdate.setFixedSize(20, 20)
        bind(closeUpdate, "关闭更新提示", "setToolTip")
        bind(closeUpdate, "关闭更新提示", "setAccessibleName")
        closeUpdate.clicked.connect(lambda: self.updateBar.hide())
        update_row.addWidget(closeUpdate)
        self.updateBar.setFixedHeight(32)
        self.updateBar.hide()
        outer.addWidget(self.updateBar)
        self.pages = QStackedWidget(self.win)
        outer.addWidget(self.pages, 1)
        self._build_home()
        self._build_settings()
        footer = QHBoxLayout()
        footer.setContentsMargins(20, 9, 8, 8)
        footer.addWidget(_tlabel(lambda: f"{T('仅填入输入框 · 发送由你确认')} · v{VERSION}", 11, _MUTED), 1)
        grip = QSizeGrip(self.win)
        grip.setFixedSize(16, 16)
        footer.addWidget(grip, 0, Qt.AlignBottom)
        outer.addLayout(footer)
        screen = self.app.primaryScreen().availableGeometry()
        self.win.setMinimumHeight(min(360, screen.height() - 32))
        self.win.resize(min(440, screen.width() - 32), min(820, screen.height() - 48))
        self.win.move(screen.right() - self.win.width() - 20, screen.top() + 24)
        self._relayout(self.win.width(), self.win.height())  # resizeEvent 补不到构造时这一次
        self.set_status("等待新消息" if settings.has_key() else "需要配置模型",
                        "idle" if settings.has_key() else "warning")
        self.win.show()

    def _scroll_page(self):
        scroll = ScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setAutoFillBackground(False)
        content = QWidget()
        content.setObjectName("pageContent")
        content.setStyleSheet("QWidget#pageContent { background: transparent; }")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 8, 20, 12)
        layout.setSpacing(14)
        scroll.setWidget(content)
        self.pages.addWidget(scroll)
        self._pageLayouts.append(layout)
        return scroll, layout

    def _relayout(self, w, h):
        """宽度跨过断点才重新摆布局（省事）；高度每次都重算，反正只是设个定高。"""
        compact = w < 400
        if compact != self._compact:
            self._compact = compact
            self._apply_compact(compact)
        self.feed.setFixedHeight(max(100, min(240, int(h * 0.25))))

    def _apply_compact(self, compact):
        """紧凑/常规两套间距和可见性；断点没变时不会被调用。"""
        self.subtitle.setVisible(not compact)
        bind(self.captureSwitch, lambda: "" if self._compact else T("采集中"), "setOnText")
        bind(self.captureSwitch, lambda: "" if self._compact else T("已暂停"), "setOffText")
        for label in self._hintLabels:
            label.setVisible(not compact)
        self.referenceNote.setVisible(bool(self.cands) and not compact)
        self._sync_model_fields()
        margins = (12, 8, 12, 12) if compact else (20, 8, 20, 12)
        for layout in self._pageLayouts:
            layout.setContentsMargins(*margins)
        for card in self.cards:
            card.set_compact(compact)

    def _build_home(self):
        self.home, body = self._scroll_page()
        heading = QHBoxLayout()
        heading.addWidget(_tlabel("回复建议", 23, "#24382d", True), 1)
        self.updated = _label("", 11, _MUTED)
        self.updated.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        heading.addWidget(self.updated)
        body.addLayout(heading)
        self.apiButton = PrimaryPushButton("API 接入 · 服务商 / 模型 / 密钥")
        self.apiButton.clicked.connect(self.open_settings)
        body.addWidget(self.apiButton)
        chat_row = QHBoxLayout()
        chat_row.setSpacing(8)
        prefix = _tlabel("当前会话", 12, _MUTED)
        prefix.setFixedWidth(56)
        chat_row.addWidget(prefix)
        self.chatBox = _FitCombo()
        bind(self.chatBox, "尚未识别到会话", "setPlaceholderText")
        bind(self.chatBox, "当前会话", "setAccessibleName")
        bind(self.chatBox, "聊天窗口切到哪个会话这里就跟到哪个；也可以自己选一个，只看它的记录和建议", "setToolTip")
        self.chatBox.currentIndexChanged.connect(self._on_chat_selected)
        chat_row.addWidget(self.chatBox, 1)
        self.chatFollow = _label("", 11, _MUTED)
        self.chatFollow.setFixedWidth(52)
        self.chatFollow.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        chat_row.addWidget(self.chatFollow)
        body.addLayout(chat_row)
        self.groupEnable = PushButton("开启群聊助手 · 识别 @ 我或指定成员")
        self.groupEnable.clicked.connect(self._enable_group)
        self.groupEnable.hide()
        body.addWidget(self.groupEnable)
        self.aliasRow = QWidget()
        alias = QHBoxLayout(self.aliasRow)
        alias.setContentsMargins(0, 0, 0, 0)
        alias.addWidget(_tlabel("我的群昵称", 12, _MUTED))
        self.aliasEdit = LineEdit()
        self.aliasEdit.setMaxLength(18)
        self.aliasEdit.setPlaceholderText("本群内的名字，仅本次有效")
        self.aliasEdit.setAccessibleName("我的群昵称")
        alias.addWidget(self.aliasEdit, 1)
        self.aliasApply = PushButton("应用")
        self.aliasApply.clicked.connect(self._apply_group_alias)
        self.aliasEdit.returnPressed.connect(self._apply_group_alias)
        alias.addWidget(self.aliasApply)
        self.aliasRow.hide()
        body.addWidget(self.aliasRow)
        self.targetRow = QWidget()
        target_row = QHBoxLayout(self.targetRow)
        target_row.setContentsMargins(0, 0, 0, 0)
        target_row.setSpacing(8)
        target_prefix = _tlabel("回复对象", 12, _MUTED)
        target_prefix.setFixedWidth(56)
        target_row.addWidget(target_prefix)
        self.targetBox = _FitCombo()
        bind(self.targetBox, "回复对象", "setAccessibleName")
        bind(self.targetBox, "智能模式优先回应单独提到你的成员。选人后只处理该成员的消息。", "setToolTip")
        self.targetBox.currentIndexChanged.connect(self._on_target_selected)
        target_row.addWidget(self.targetBox, 1)
        self.atCheck = bind(CheckBox(""), "填入时带 @")
        self.atCheck.setChecked(True)
        bind(self.atCheck, "填入时在开头加「@名字 」。只是普通文字，不会变成真正的 @", "setToolTip")
        target_row.addWidget(self.atCheck)
        self.targetRow.hide()
        body.addWidget(self.targetRow)
        self.status = _label("", 12, _MUTED)
        body.addWidget(self.status)
        self._build_research(body)
        self.progress = IndeterminateProgressBar()
        self.progress.setFixedHeight(3)
        self.progress.hide()
        body.addWidget(self.progress)
        self.context = QWidget()
        context_box = QVBoxLayout(self.context)
        context_box.setContentsMargins(0, 0, 0, 0)
        context_box.setSpacing(5)
        context_box.addWidget(_tlabel("对方最近说", 11, _MUTED))
        self.latest = _label("", 14, "#42574a")
        self.latest.setTextInteractionFlags(Qt.TextSelectableByMouse)
        context_box.addWidget(self.latest)
        self.context.hide()
        body.addWidget(self.context)

        self.insight = _Surface()
        insight_box = QVBoxLayout(self.insight)
        insight_box.setContentsMargins(14, 12, 14, 12)
        insight_box.setSpacing(7)
        row = QHBoxLayout()
        self.insightTitle = _tlabel("对话参考", 12, _MUTED)
        row.addWidget(self.insightTitle, 1)
        self.tension = _label("", 11)
        self.tension.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.tension)
        insight_box.addLayout(row)
        self.summary = _label("", 14, "#304c3c", True)
        insight_box.addWidget(self.summary)
        self.intent = _label("", 12, _MUTED)
        insight_box.addWidget(self.intent)
        bind(self.insight, "根据当前聊天片段提出暂定建议；引用出处可核对，但解释仍可能错误，不代表心理测量。", "setToolTip")
        self.insight.hide()
        body.addWidget(self.insight)
        self.nativePanel = QWidget()
        panel = QVBoxLayout(self.nativePanel)
        panel.setContentsMargins(0, 0, 0, 0)
        self.decisionPanel = _Surface()
        decisions = QVBoxLayout(self.decisionPanel)
        decisions.addWidget(_label("这次想怎么回？", 15, _GREEN, True))
        self.bufferBox = _FitCombo()
        self.bufferBox.setAccessibleName("接受时预留时间")
        decisions.addWidget(self.bufferBox)
        for items in ((("accept","接受"),("decline","婉拒")), (("clarify","先问清楚"),("wait","暂不回复"))):
            actions = QHBoxLayout()
            for action,label in items:
                button = PushButton(label)
                button.clicked.connect(lambda checked=False,a=action: self._decide(a))
                actions.addWidget(button)
            decisions.addLayout(actions)
        panel.addWidget(self.decisionPanel)
        self.resetStyle = PushButton("清除此对话的本次偏好")
        self.resetStyle.clicked.connect(lambda: self.native_action(self._result, "reset"))
        panel.addWidget(self.resetStyle)
        self.nativePanel.hide()
        body.addWidget(self.nativePanel)

        self.empty = _Surface()
        empty_box = QVBoxLayout(self.empty)
        empty_box.setContentsMargins(24, 36, 24, 36)
        empty_box.setSpacing(14)
        symbol = _label("…", 30, _GREEN, True)
        symbol.setAlignment(Qt.AlignCenter)
        empty_box.addWidget(symbol)
        self.emptyTitle = _tlabel("等待对方的新消息", 17, "#304c3c", True)
        self.emptyTitle.setAlignment(Qt.AlignCenter)
        empty_box.addWidget(self.emptyTitle)
        self.emptyHint = _tlabel("保持聊天窗口打开。\n收到新消息后，回复建议会出现在这里。", 13, _MUTED)
        self.emptyHint.setAlignment(Qt.AlignCenter)
        empty_box.addWidget(self.emptyHint)
        self.setupButton = bind(PrimaryPushButton(""), "API 接入")
        self.setupButton.clicked.connect(self.open_settings)
        self.setupButton.setVisible(not settings.has_key())
        empty_box.addWidget(self.setupButton, 0, Qt.AlignHCenter)
        if not settings.has_key():
            bind(self.emptyTitle, "先设置，再开始", "setText")
            bind(self.emptyHint, "配置模型和关系背景，\n让建议更贴近你们的对话。", "setText")
        body.addWidget(self.empty)
        self.replyBox = QVBoxLayout()
        self.replyBox.setSpacing(10)
        body.addLayout(self.replyBox)
        self.referenceNote = _tlabel("AI 建议仅供参考，按你的语气调整后再发送。", 11, _MUTED)
        self.referenceNote.hide()
        body.addWidget(self.referenceNote)

        self.historyButton = bind(PushButton(FIF.HISTORY, ""), "聊天记录")
        self.historyButton.clicked.connect(self._toggle_history)
        bind(self.historyButton, "展开或收起聊天记录", "setAccessibleName")
        body.addWidget(self.historyButton)
        self.feed = PlainTextEdit()
        self.feed.setReadOnly(True)
        bind(self.feed, "识别到的聊天内容会显示在这里", "setPlaceholderText")
        self.feed.setMaximumBlockCount(_LOG_LINES)
        self.feed.setFixedHeight(160)
        self.feed.hide()
        body.addWidget(self.feed)
        self._history_title()
        body.addStretch(1)

    def _build_research(self, body):
        from core.research import ORDERS

        self.researchButton = PushButton("研究模式（默认关闭）")
        body.addWidget(self.researchButton)
        self.researchPanel = _Surface()
        box = QVBoxLayout(self.researchPanel)
        box.addWidget(_label("仅在知情同意后开启。记录匿名编号、时间和操作元数据；不记录聊天、截图、候选或纠正原文。模型仍接收生成所需文本。可随时退出；复制/填入不表示已发送或成功。", 12))
        self.researchConsent = CheckBox("我已阅读研究协议并同意本地元数据记录")
        box.addWidget(self.researchConsent)
        self.researchOrder = ComboBox()
        self.researchOrder.addItems(list(ORDERS))
        box.addWidget(_label("按研究者分配的平衡顺序选择（不自动随机）", 12))
        box.addWidget(self.researchOrder)
        self.taskPath = LineEdit()
        self.taskPath.setPlaceholderText("脱敏任务清单 JSON 的本地路径（不写日志）")
        box.addWidget(self.taskPath)
        self.importTasks = PushButton("导入任务清单")
        self.importTasks.clicked.connect(lambda: self._research_action("import_tasks", path=self.taskPath.text()))
        box.addWidget(self.importTasks)
        self.taskInfo = _label("尚未导入任务清单；不能开始研究", 12)
        box.addWidget(self.taskInfo)
        self.taskChoice = ComboBox()
        box.addWidget(self.taskChoice)
        self._task_ids = []
        self._task_manifest = None
        self.taskBaseline = _label("", 12)
        box.addWidget(self.taskBaseline)
        self.taskChoice.currentIndexChanged.connect(lambda _: self._show_task_baseline())
        self.modelRef = LineEdit()
        self.modelRef.setPlaceholderText("模型人工登记编号 MODEL-0001")
        self.revisionRef = LineEdit()
        self.revisionRef.setPlaceholderText("实际模型版本登记 REV-0001")
        self.judgeModelRef = LineEdit()
        self.judgeModelRef.setPlaceholderText("仅 Jev：MODEL-0002")
        self.judgeRevisionRef = LineEdit()
        self.judgeRevisionRef.setPlaceholderText("仅 Jev：REV-0001")
        for widget in (self.modelRef, self.revisionRef, self.judgeModelRef, self.judgeRevisionRef):
            box.addWidget(widget)
        box.addWidget(_label("编号须对应研究者受控模型版本登记表；程序不记录模型原文、key 或端点。", 12))
        row = QHBoxLayout()
        self.researchStart = PushButton("开启研究会话")
        self.researchStop = PushButton("退出研究")
        row.addWidget(self.researchStart)
        row.addWidget(self.researchStop)
        box.addLayout(row)
        self.researchStatus = _label("正常使用：不记录研究日志", 12)
        box.addWidget(self.researchStatus)
        self.conditionBox = ComboBox()
        self.conditionBox.addItems(["A 人工（不调用模型）", "B 普通 AI", "C 可解释可纠正 AI"])
        self.conditionBox.setEnabled(False)
        box.addWidget(self.conditionBox)
        trial_row = QHBoxLayout()
        self.trialStart = PushButton("开始试次")
        self.trialAbort = PushButton("中断试次")
        trial_row.addWidget(self.trialStart)
        trial_row.addWidget(self.trialAbort)
        box.addLayout(trial_row)
        self.correctionPanel = QWidget()
        correction = QVBoxLayout(self.correctionPanel)
        correction.setContentsMargins(0, 0, 0, 0)
        self.correctionGoal = LineEdit()
        self.correctionGoal.setPlaceholderText("纠正沟通目标（仅本试次内存，空白清除）")
        self.correctionStyle = LineEdit()
        self.correctionStyle.setPlaceholderText("纠正语气（仅本试次内存，空白清除）")
        self.correctButton = PushButton("应用纠正并重新生成")
        for widget in (self.correctionGoal, self.correctionStyle, self.correctButton):
            correction.addWidget(widget)
        self.correctionPanel.hide()
        box.addWidget(self.correctionPanel)
        self.manualEdit = PushButton("记录一次手工修改（不采集修改文字）")
        box.addWidget(self.manualEdit)
        self.outcomeBox = ComboBox()
        self.outcomeBox.addItems(["任务结果：未知 / 不愿回答", "任务成功（本人确认）", "任务失败（本人确认）"])
        self.adoptionBox = ComboBox()
        self.adoptionBox.addItems(["建议采纳：未知 / 不适用", "最终回复采纳了建议", "最终回复未采纳建议"])
        self.errorBox = ComboBox()
        self.errorBox.addItems(["所选候选错误：未知", "所选候选有错误（自报）", "所选候选无错误（自报）"])
        self.outcomeReference = _label("未选候选：自报错误采纳未知", 12)
        box.addWidget(self.outcomeReference)
        self._outcome_ref = None
        self.finalContent = ComboBox()
        self.finalContent.addItems(["最终实际内容：未知", "本人确认原样采用所选候选", "修改后采用（错误归属未知）", "本人确认未采用所选候选"])
        box.addWidget(self.finalContent)
        box.addWidget(_label("自报错误采纳仅针对下方所指轮次/候选与最终实际内容；不回溯套用到旧轮次。", 12))
        for widget in (self.outcomeBox, self.adoptionBox, self.errorBox):
            box.addWidget(widget)
        self.confirmOutcome = PushButton("明确确认上述结果并结束试次")
        box.addWidget(self.confirmOutcome)
        export = PushButton("导出最近会话 CSV（本地 research-data）")
        box.addWidget(export)
        body.addWidget(self.researchPanel)
        self.researchPanel.hide()
        self.researchButton.clicked.connect(lambda: self.researchPanel.setVisible(self.researchPanel.isHidden()))
        self.researchStart.clicked.connect(lambda: self._research_action(
            "start", consent=self.researchConsent.isChecked(), order=ORDERS[self.researchOrder.currentIndex()],
            model_ref=self.modelRef.text(), revision_ref=self.revisionRef.text(),
            judge_model_ref=self.judgeModelRef.text(), judge_revision_ref=self.judgeRevisionRef.text()))
        self.researchStop.clicked.connect(lambda: self._research_action("stop"))
        self.conditionBox.currentIndexChanged.connect(
            lambda i: self._research_action("condition", condition=("A", "B", "C")[i]))
        self.trialStart.clicked.connect(lambda: self._research_action(
            "begin", case_id=self._task_ids[self.taskChoice.currentIndex()] if self._task_ids else None))
        self.trialAbort.clicked.connect(lambda: self._research_action("abort"))
        self.correctButton.clicked.connect(lambda: self._research_action(
            "correct", goal=self.correctionGoal.text(), style=self.correctionStyle.text()))
        self.manualEdit.clicked.connect(lambda: self._research_action("manual_edit"))
        self.confirmOutcome.clicked.connect(lambda: self._research_action(
            "confirm", success=(None, True, False)[self.outcomeBox.currentIndex()],
            adopted=(None, True, False)[self.adoptionBox.currentIndex()],
            suggestion_error=(None, True, False)[self.errorBox.currentIndex()],
            generation_id=self._outcome_ref[0] if self._outcome_ref else None,
            candidate_index=self._outcome_ref[1] if self._outcome_ref else None,
            final_content=("unknown", "verbatim", "edited", "not_used")[self.finalContent.currentIndex()]))
        export.clicked.connect(lambda: self._research_action("export"))
        for widget in (self.researchStop, self.trialStart, self.trialAbort, self.manualEdit,
                       self.confirmOutcome, self.outcomeBox, self.adoptionBox, self.errorBox, self.finalContent):
            widget.setEnabled(False)

    def _research_action(self, action, **values):
        if self.on_research_action:
            self.on_research_action(action, **values)

    def set_task_manifest(self, manifest):
        self._task_manifest = manifest
        self._task_ids = [t.case_id for t in manifest.tasks]
        self.taskChoice.clear()
        self.taskChoice.addItems(self._task_ids)
        self.taskInfo.setText(f"{manifest.version} · {manifest.kind} · {len(manifest.tasks)} 例 · "
                              + ("SYNTHETIC 演示，不是真实任务" if manifest.synthetic else "已导入任务元数据（内容需人工核对）"))
        self._show_task_baseline()

    def _show_task_baseline(self):
        from core.study import GOALS, STYLES
        idx = self.taskChoice.currentIndex()
        if self._task_manifest and 0 <= idx < len(self._task_ids):
            task = self._task_manifest.get(self._task_ids[idx])
            self.taskBaseline.setText(f"任务组 {task.task_group} · 难度 {task.difficulty} · {task.split}\n"
                                      f"统一目标：{GOALS[task.goal]}\n统一语气：{STYLES[task.style]}")

    def clear_outcome_reference(self):
        self._outcome_ref = None
        self.outcomeReference.setText("未选当前轮候选：自报错误采纳未知")
        for widget in (self.adoptionBox, self.errorBox, self.finalContent):
            widget.setCurrentIndex(0)
            widget.setEnabled(False)

    def set_outcome_reference(self, generation_id, index, text):
        self._outcome_ref = (generation_id, index)
        self.outcomeReference.setText(f"当前轮 {generation_id[:8]} · 候选 {index + 1}（仅内存显示）：\n{text}")
        for widget in (self.adoptionBox, self.errorBox, self.finalContent):
            widget.setCurrentIndex(0)
            widget.setEnabled(True)

    def set_research_state(self, session):
        self._research_active = session.active
        active, trial = session.active, bool(session.trial)
        self.researchStart.setEnabled(not active)
        self.researchStop.setEnabled(active)
        self.researchConsent.setEnabled(not active)
        self.researchOrder.setEnabled(not active)
        for widget in (self.taskPath, self.importTasks, self.modelRef, self.revisionRef,
                       self.judgeModelRef, self.judgeRevisionRef):
            widget.setEnabled(not active)
        self.taskChoice.setEnabled(not trial)
        self.conditionBox.blockSignals(True)
        self.conditionBox.setCurrentIndex(("A", "B", "C").index(session.condition) if active else 0)
        self.conditionBox.blockSignals(False)
        self.conditionBox.setEnabled(active)
        self.trialStart.setEnabled(active and not trial)
        for widget in (self.trialAbort, self.manualEdit, self.confirmOutcome, self.outcomeBox):
            widget.setEnabled(trial)
        self.clear_outcome_reference()
        self.correctionPanel.setVisible(trial and session.condition == "C")
        if not trial:
            self.correctionGoal.clear()
            self.correctionStyle.clear()
        for widget in (self.outcomeBox, self.adoptionBox, self.errorBox):
            widget.setCurrentIndex(0)
        self.saveButton.setEnabled(not active)
        self.draft.fetchButton.setEnabled(not active)
        self.targetBox.setEnabled(not active)
        self.aliasRow.setEnabled(not active)
        self.groupEnable.setEnabled(not active)
        self.atCheck.setEnabled(not active)
        self._sync_model_fields()
        self.researchStatus.setText(
            f"研究 {session.condition} · 顺序 {session.order} · 匿名 {session.participant[:8]} · "
            + (f"试次 {session.trial[:8]}" if trial else "试次未开始（不生成）")
            + f"；实际区块 {session.block} / 位置 {session.position}；profile {session.profile[:12]}"
            if active else "正常使用：不记录研究日志")
        self.researchButton.setText("研究已开启（元数据记录）" if active else "研究模式（默认关闭）")

    def _record_selection(self, index):
        if self.on_research_event:
            self.on_research_event("select", self._result, candidate_index=index)

    def _build_settings(self):
        self.settingsPage, body = self._scroll_page()
        heading = QHBoxLayout()
        heading.addWidget(_tool(FIF.RETURN, "返回回复建议", self._back_home))
        heading.addWidget(_tlabel("设置", 23, "#24382d", True), 1)
        body.addLayout(heading)
        body.addWidget(_tlabel("通用判断复用语言模型配置；Jev 为可选兼容。研究会话期间配置冻结。", 13, _MUTED))
        preference = _Surface()
        box = QVBoxLayout(preference)
        box.setContentsMargins(16, 16, 16, 18)
        box.setSpacing(12)
        box.addWidget(_tlabel("回复偏好", 16, "#304c3c", True))
        self.preferenceScope = _FitCombo()
        self.preferenceScope.currentIndexChanged.connect(self._load_preferences)
        box.addWidget(self.preferenceScope)
        relation_label = _tlabel("你们的关系", 13)
        box.addWidget(relation_label)
        self.relationshipBox = ComboBox()
        self.relationshipBox.setMinimumWidth(0)
        self.relationshipBox.addItems([T(name) for name, value in _RELATIONSHIPS])
        bind(self.relationshipBox, "你们的关系", "setAccessibleName")
        relation_label.setBuddy(self.relationshipBox)
        box.addWidget(self.relationshipBox)
        self.relEdit = LineEdit()
        bind(self.relEdit, "例如：刚认识的朋友，正在慢慢熟悉", "setPlaceholderText")
        bind(self.relEdit, "自定义关系背景", "setAccessibleName")
        box.addWidget(self.relEdit)
        self.relationshipBox.currentIndexChanged.connect(
            lambda index: self.relEdit.setVisible(_RELATIONSHIPS[index][1] is None)
        )
        box.addWidget(self._hint("帮助助手把握称呼、语气和回应分寸。"))
        style_label = _tlabel("说话风格（可选）", 13)
        box.addWidget(style_label)
        self.styleEdit = LineEdit()
        bind(self.styleEdit, "例如：话少、不用标点、偶尔用 doge、不说客套话", "setPlaceholderText")
        bind(self.styleEdit, "说话风格", "setAccessibleName")
        style_label.setBuddy(self.styleEdit)
        box.addWidget(self.styleEdit)
        box.addWidget(self._hint("候选本来就照着你最近发的消息模仿；这里可以再补一句你自己的口吻。"))
        box.addWidget(_tlabel("沟通目标（可选）", 13))
        self.goalEdit = LineEdit()
        bind(self.goalEdit, "例如：确认时间、澄清误会或礼貌结束话题", "setPlaceholderText")
        bind(self.goalEdit, "沟通目标", "setAccessibleName")
        box.addWidget(self.goalEdit)
        context_label = _tlabel("参考上下文", 13)
        box.addWidget(context_label)
        self.contextBox = SpinBox()
        self.contextBox.setRange(3, 30)
        bind(self.contextBox, "参考的最近消息条数", "setAccessibleName")
        context_label.setBuddy(self.contextBox)
        box.addWidget(self.contextBox)
        box.addWidget(self._hint(
            "生成和判断时看最近这么多条消息。太少会丢上下文，太多会稀释重点，建议 6–12。"
        ))
        target_row = QHBoxLayout()
        target_row.addWidget(_tlabel("群聊指定回复对象", 13), 1)
        self.targetSwitch = SwitchButton()
        bind(self.targetSwitch, "开", "setOnText")
        bind(self.targetSwitch, "关", "setOffText")
        bind(self.targetSwitch, "群聊指定回复对象", "setAccessibleName")
        target_row.addWidget(self.targetSwitch)
        box.addLayout(target_row)
        box.addWidget(self._hint(
            "开启后可设置本群昵称、选择回复对象。只显示建议，不自动发送。"
        ))
        update_row = QHBoxLayout()
        update_row.addWidget(_tlabel("启动时检查更新", 13), 1)
        self.updateSwitch = SwitchButton()
        bind(self.updateSwitch, "开", "setOnText")
        bind(self.updateSwitch, "关", "setOffText")
        bind(self.updateSwitch, "启动时检查更新", "setAccessibleName")
        update_row.addWidget(self.updateSwitch)
        box.addLayout(update_row)
        box.addWidget(self._hint(
            "只向 GitHub 查最新版本号，不发送任何数据。国内访问 GitHub 慢的话关掉也行。"
        ))
        debug_row = QHBoxLayout()
        debug_row.addWidget(_tlabel("调试视图", 13), 1)
        self.debugSwitch = SwitchButton()
        bind(self.debugSwitch, "开", "setOnText")
        bind(self.debugSwitch, "关", "setOffText")
        bind(self.debugSwitch, "调试视图", "setAccessibleName")
        self.debugSwitch.checkedChanged.connect(self._debug_toggled)  # 这个开关立刻生效，不等「保存设置」
        debug_row.addWidget(self.debugSwitch)
        box.addLayout(debug_row)
        box.addWidget(self._hint(
            "另开一个窗口实时显示截到的画面和识别框：绿 = 我、蓝 = 对方、灰 = 过滤掉的灰字、"
            "红 = 当成图片丢掉、黄 = 小字丢掉。只在内存里画，不存图。"
        ))
        body.addWidget(preference)

        models = _Surface()
        box = QVBoxLayout(models)
        box.setContentsMargins(16, 16, 16, 18)
        box.setSpacing(12)
        box.addWidget(_label(settings.API_PRIVACY_TITLE, 19, "#304c3c", True))
        # Not a compact-mode hint: this disclosure must remain visible at every width.
        box.addWidget(_label(settings.API_PRIVACY, 13))
        self.apiConsent = CheckBox(settings.API_ACK)
        box.addWidget(self.apiConsent)
        self._fetched = _Fetched()
        self._fetched.done.connect(self._models_fetched)
        box.addWidget(_label("判断后端", 13))
        self.judgeBackend = ComboBox()
        self.judgeBackend.addItems(["通用 LLM（复用起草配置，无需 Jev）", "Jev（可选兼容）"])
        self.judgeBackend.currentIndexChanged.connect(lambda _: self._sync_model_fields())
        box.addWidget(self.judgeBackend)
        self.jev = self._model_group(box, "判断 · Jev", "jev", providers.JEV_PROVIDERS)
        box.addWidget(self._hint(
            "仅选择 Jev 后端时需要此配置；通用 LLM 不使用 Jev 密钥。"
        ))
        self.draft = self._model_group(box, "起草 · 语言模型", "draft", providers.DRAFT_PROVIDERS)
        box.addWidget(self._hint(
            "写那三条候选。OpenAI / Anthropic / Gemini 三种接口都走各自官方 SDK。"
            "默认 DeepSeek 官网直连，国内最快。"
        ))
        think_row = QHBoxLayout()
        think_row.addWidget(_tlabel("起草时开启思考模式", 13), 1)
        self.thinkingSwitch = SwitchButton()
        bind(self.thinkingSwitch, "开", "setOnText")
        bind(self.thinkingSwitch, "关", "setOffText")
        bind(self.thinkingSwitch, "起草时开启思考模式", "setAccessibleName")
        think_row.addWidget(self.thinkingSwitch)
        box.addLayout(think_row)
        box.addWidget(self._hint(
            lambda: T("关：秒回，够用。开：模型先想再写，更斟酌但慢好几倍、贵一些。只有 {providers} 认这个开关。")
            .format(providers=" / ".join(providers.THINKING))
        ))
        body.insertWidget(2, models)  # API entry opens directly on the disclosure and fields.
        self.settingsFeedback = _label("", 13, _GREEN)
        self.settingsFeedback.hide()
        body.addWidget(self.settingsFeedback)
        actions = QHBoxLayout()
        back = bind(PushButton(""), "返回")
        back.clicked.connect(self._back_home)
        actions.addWidget(back)
        actions.addStretch(1)
        self.saveButton = bind(PrimaryPushButton(""), "保存设置")
        self.saveButton.clicked.connect(self._save)
        actions.addWidget(self.saveButton)
        body.addLayout(actions)
        body.addWidget(self._hint("保存后用于下一次生成的回复。"))
        body.addStretch(1)
        self._load_settings()

    def _hint(self, text):
        """设置页字段下面的灰字说明：记下来，紧凑模式一起隐藏。"""
        label = _tlabel(text, 12, _MUTED)
        self._hintLabels.append(label)
        return label

    def _model_group(self, box, title, kind, table):
        """一组「来源 / 密钥 / 模型」控件，判断和起草各一份。table 是 core/providers.py 里那张表。"""
        group = SimpleNamespace(kind=kind, table=table, ids=list(table),
                                keyTitle="判断" if kind == "jev" else "起草")
        heading = QHBoxLayout()
        heading.addWidget(_tlabel(title, 14, "#304c3c", True), 1)
        group.keyState = _label("", 12, _GREEN)
        group.keyState.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        heading.addWidget(group.keyState)
        box.addLayout(heading)
        source_label = _tlabel("来源", 13)
        box.addWidget(source_label)
        group.providerBox = ComboBox()
        group.providerBox.setMinimumWidth(0)  # 选项文字长短不一，别让它撑开设置页
        group.providerBox.addItems([table[i].name for i in group.ids])
        bind(group.providerBox, lambda: f"{T(title)} · {T('来源')}", "setAccessibleName")
        source_label.setBuddy(group.providerBox)
        box.addWidget(group.providerBox)
        if kind == "draft":  # 只有两个「自定义」来源要自己填地址，别的来源这一行藏着
            self.baseLabel = _label("Base URL", 13)
            box.addWidget(self.baseLabel)
            self.baseEdit = LineEdit()
            bind(self.baseEdit, "https://你的服务/v1", "setPlaceholderText")
            bind(self.baseEdit, "自定义来源 Base URL", "setAccessibleName")
            self.baseLabel.setBuddy(self.baseEdit)
            box.addWidget(self.baseEdit)
            self.baseEdit.textChanged.connect(lambda _: self._provider_changed(group))
        key_label = _tlabel("密钥", 13)
        box.addWidget(key_label)
        group.keyEdit = LineEdit()
        group.keyEdit.setEchoMode(LineEdit.EchoMode.Password)  # No reveal button or stored values.
        group.keyEdit.setMaxLength(2048)
        bind(group.keyEdit, lambda: f"{T(title)} · {T('密钥')}", "setAccessibleName")
        key_label.setBuddy(group.keyEdit)
        group.keyEdit.returnPressed.connect(self._save)
        box.addWidget(group.keyEdit)
        group.deleteKey = CheckBox("删除本地" + group.keyTitle + "密钥（保存时执行）")
        group.deleteKey.toggled.connect(lambda checked: group.keyEdit.clear() if checked else None)
        box.addWidget(group.deleteKey)
        box.addWidget(self._hint(
            "OpenRouter 的 key 或 TypeSafe 的 key，看上面选的来源。" if kind == "jev"
            else "上面选哪家就填哪家的 key；换来源重填一次，只存这一把。"))
        model_label = _tlabel("模型", 13)
        box.addWidget(model_label)
        row = QHBoxLayout()
        row.setSpacing(8)
        group.modelBox = EditableComboBox()  # 能选也能手打，接口新出的模型不用等我改代码
        group.modelBox.setMinimumWidth(0)
        bind(group.modelBox, lambda: f"{T(title)} · {T('模型')}", "setAccessibleName")
        model_label.setBuddy(group.modelBox)
        row.addWidget(group.modelBox, 1)
        group.fetchButton = bind(PushButton(""), "获取模型")
        bind(group.fetchButton, lambda: f"{T(title)} · {T('获取模型')}", "setAccessibleName")
        group.fetchButton.clicked.connect(lambda: self._fetch_models(group))
        row.addWidget(group.fetchButton)
        box.addLayout(row)
        group.status = _label("", 12, _MUTED)
        box.addWidget(group.status)
        group.providerBox.currentIndexChanged.connect(lambda _: self._provider_changed(group))
        group.keyEdit.textChanged.connect(lambda _: self._invalidate_models(group))
        group.deleteKey.toggled.connect(lambda _: self._invalidate_models(group))
        return group

    @staticmethod
    def _provider_of(group):
        return group.ids[max(0, group.providerBox.currentIndex())]

    def _model_source(self, group):
        provider = self._provider_of(group)
        custom = group.kind == "draft" and provider in providers.CUSTOM
        return provider, self.baseEdit.text().strip() if custom else None

    def _invalidate_models(self, group):
        group.request_id = getattr(group, "request_id", 0) + 1
        current = group.modelBox.text()
        group.modelBox.clear()
        group.modelBox.setText(current)
        bind(group.status, "", "setText")
        group.fetchButton.setEnabled(not self._research_active and
                                     (group.kind != "jev" or self.judgeBackend.currentIndex() == 1))

    def _provider_changed(self, group):
        """换来源：模型框回到这家该有的值（存的就是这家才用存的，否则用它的默认），状态清掉。"""
        provider, base = self._model_source(group)
        group.keyEdit.clear()  # A typed credential also belongs to the previously selected address.
        saved = settings.jev_provider() if group.kind == "jev" else settings.draft_provider()
        stored = settings.jev_model() if group.kind == "jev" else settings.draft_model()
        self._invalidate_models(group)
        same = provider == saved and (base is None or base == settings.draft_base_url().strip())
        group.modelBox.setText(stored if same else group.table[provider].default)
        self._sync_model_fields()

    def _stored_key_for(self, group):
        return settings.key_for_destination(group.kind, self._provider_of(group),
                                            self.baseEdit.text().strip() if group.kind == "draft" else "")

    def _sync_model_fields(self):
        """两组共用：密钥已配置/未配置、占位文案、自定义 Base URL 行的显隐，
        外加紧凑模式下把来源按钮上的文字省略——ComboBox 是 QPushButton，
        minimumSizeHint 按整段文字算，不会自动换行/省略，长名字会把设置页撑宽。"""
        for group in (self.jev, self.draft):
            provider = self._provider_of(group)
            name = group.table[provider].name
            configured = bool(self._stored_key_for(group)) if group.kind != "jev" or self.judgeBackend.currentIndex() == 1 else False
            bind(group.keyState, "已配置" if configured else "未配置")
            bind(group.keyEdit, "已配置，留空保留" if configured else
                 lambda name=name: T("输入 {name} API 密钥").format(name=name), "setPlaceholderText")
            if self._compact:
                name = group.providerBox.fontMetrics().elidedText(name, Qt.ElideRight, 180)
            group.providerBox.setText(name)
            if group.kind == "jev":
                enabled = self.judgeBackend.currentIndex() == 1
                for widget in (group.providerBox, group.keyEdit, group.modelBox, group.fetchButton):
                    widget.setEnabled(enabled and not self._research_active)
            group.deleteKey.setEnabled(not self._research_active)  # Can delete an inactive Jev key too.
        custom = self._provider_of(self.draft) in providers.CUSTOM
        self.baseLabel.setVisible(custom)
        self.baseEdit.setVisible(custom)

    def _fetch_models(self, group):
        """「获取模型」：拿填的 key（没填就拿存的）去问接口，网络调用丢后台线程。"""
        if self._research_active:
            return  # A 不允许从设置页发起模型调用，B/C 的配置也已冻结。
        if not self.apiConsent.isChecked():
            bind(group.status, "请先勾选已阅读并了解声明；获取模型也会发送密钥。", "setText")
            return
        if group.deleteKey.isChecked():
            bind(group.status, "已选择删除密钥，请先保存；不会发送密钥。", "setText")
            return
        provider, base = self._model_source(group)
        if base is not None and not settings.valid_base_url(base):
            bind(group.status, "请填写无账号、查询参数或片段的 HTTPS Base URL", "setText")
            return
        key = group.keyEdit.text().strip() or self._stored_key_for(group)
        if not key:
            bind(group.status, "先填密钥", "setText")
            return
        group.request_id = getattr(group, "request_id", 0) + 1
        request_id = group.request_id
        bind(group.status, "获取中…", "setText")
        group.fetchButton.setEnabled(False)
        threading.Thread(target=lambda: self._list_models(group, provider, key, base, request_id),
                         daemon=True).start()

    def _list_models(self, group, provider, key, base, request_id):
        """后台线程：判断走 jev_client，起草按协议走 llm；失败把原因一起送回主线程。"""
        try:
            if group.kind == "jev":
                models = jev_client.list_models(provider, key)
            else:
                spec = providers.DRAFT_PROVIDERS[provider]
                models = llm.list_models(spec.protocol, base or spec.base, key, headers=spec.headers)
                if spec.keep:  # 目录里混了别的协议时，只留这条路打得通的
                    models = [m for m in models if spec.keep(m)]
            models = [m for m in models if key not in m]
            reason = "" if models else "这个来源没返回任何模型"
        except Exception:  # Unsaved keys are not in environment-based redaction lists.
            models, reason = [], "获取失败，请检查密钥、网络或地址（不显示服务原文）。"
        self._fetched.done.emit((group, request_id, provider, base), models, reason)

    def _models_fetched(self, request, models, reason):
        """回到主线程：填进下拉框，原来选中的还在列表里就留着。"""
        group, request_id, provider, base = request
        if request_id != group.request_id or (provider, base) != self._model_source(group):
            return
        group.fetchButton.setEnabled(not self._research_active and
                                     (group.kind != "jev" or self.judgeBackend.currentIndex() == 1))
        if not models:
            bind(group.status, reason or "获取失败，检查密钥、网络或 Base URL")
            return
        current = group.modelBox.text().strip()
        group.modelBox.clear()
        group.modelBox.addItems(models)
        if current in models:
            group.modelBox.setCurrentIndex(models.index(current))
        else:
            group.modelBox.setText(current)  # 手打的没在列表里也不清掉
        bind(group.status, lambda: T("共 {count} 个").format(count=len(models)))

    def _set_group(self, group, provider, model):
        """把存下来的来源和模型放回一组控件里；填充不算用户操作，别触发换来源的重置。"""
        group.providerBox.blockSignals(True)
        group.providerBox.setCurrentIndex(group.ids.index(provider))
        group.providerBox.blockSignals(False)
        group.keyEdit.clear()
        group.deleteKey.setChecked(False)
        self._invalidate_models(group)
        group.modelBox.setText(model)

    def _preference_title(self):
        return self._preferences_chat if self.preferenceScope.currentIndex() == 1 else ""

    def _load_preferences(self, *_):
        relationship, style, goal = settings.preferences(self._preference_title())
        index = next((i for i, (_, value) in enumerate(_RELATIONSHIPS) if value == relationship),
                     len(_RELATIONSHIPS) - 1)
        self.relationshipBox.setCurrentIndex(index)
        self.relEdit.setText(relationship if _RELATIONSHIPS[index][1] is None else "")
        self.relEdit.setVisible(_RELATIONSHIPS[index][1] is None)
        self.styleEdit.setText(style)
        self.goalEdit.setText(goal)

    def _load_settings(self):
        self.apiConsent.setChecked(False)
        self._load_preferences()
        self.contextBox.setValue(settings.context())
        self.judgeBackend.setCurrentIndex(1 if settings.judge_backend() == "jev" else 0)
        self.targetSwitch.setChecked(settings.reply_target())
        self._set_group(self.jev, settings.jev_provider(), settings.jev_model())
        self._set_group(self.draft, settings.draft_provider(), settings.draft_model())
        self.baseEdit.setText(settings.draft_base_url())
        self.thinkingSwitch.setChecked(settings.thinking())
        self.updateSwitch.setChecked(settings.check_update())
        self.set_debug_switch(settings.debug_view())  # 屏蔽信号地拨，别在加载时开关一遍窗口
        self._sync_model_fields()  # 上面屏蔽了信号，这里补一次
        self.settingsFeedback.hide()

    def _save(self):
        if self._research_active:
            self._settings_feedback("研究会话已冻结配置，请先退出研究再修改。", error=True)
            return
        relationship = _RELATIONSHIPS[self.relationshipBox.currentIndex()][1]
        relationship = relationship or self.relEdit.text().strip()
        jev_provider = self._provider_of(self.jev)
        draft_provider = self._provider_of(self.draft)
        base = self.baseEdit.text().strip()
        if not relationship:
            self._settings_feedback("请填写关系背景，或选择一个已有选项。", error=True)
            self.relEdit.setFocus()
            return
        deleting = self.jev.deleteKey.isChecked() or self.draft.deleteKey.isChecked()
        try:
            settings.save(relationship, self.contextBox.value(),
                          judge_backend_text="jev" if self.judgeBackend.currentIndex() == 1 else "llm",
                          jev_provider_text=jev_provider,
                          jev_key_text=self.jev.keyEdit.text().strip() or None,
                          jev_model_text=self.jev.modelBox.text().strip(),
                          draft_provider_text=draft_provider,
                          llm_key_text=self.draft.keyEdit.text().strip() or None,
                          draft_model_text=self.draft.modelBox.text().strip(),
                          draft_base_url_text=base,
                          reply_target_on=self.targetSwitch.isChecked(),
                          style_text=self.styleEdit.text().strip(),
                          goal_text=self.goalEdit.text().strip(),
                          preference_title=self._preference_title(),
                          thinking_on=self.thinkingSwitch.isChecked(),
                          check_update_on=self.updateSwitch.isChecked(),
                          api_consent=self.apiConsent.isChecked(),
                          delete_jev_key=self.jev.deleteKey.isChecked(),
                          delete_llm_key=self.draft.deleteKey.isChecked())
        except settings.ApiConfigurationError as exc:
            self._settings_feedback(str(exc), error=True)
            return
        except Exception:
            if self.on_settings_saved:
                self.on_settings_saved()  # Partial failure may have blocked/deleted credentials.
            self._settings_feedback("保存未完成，请检查配置文件及用户注册表权限后重试；密钥可能已禁用，不能视为删除成功。", error=True)
            return
        if self.on_settings_saved:
            self.on_settings_saved()
        self._load_settings()
        self._render_targets()  # 开关刚改过，回到首页时这一行该显该藏得重算一次
        self._settings_feedback("设置已保存。" + ("本地密钥已删除；不等于服务商吊销，也不能撤回已发请求。" if deleting
                                                 else "更换服务商或地址不会复用旧密钥；将用于下一次回复。"))
        self.setupButton.setVisible(not settings.has_key())
        if not self.cands and not self._busy:
            self._empty_text()
            self.set_status("设置已就绪，等待新消息" if settings.has_key() else "需要配置模型密钥",
                            "idle" if settings.has_key() else "warning")

    def _debug_toggled(self, on):
        """调试视图独立于「保存设置」：拨一下就开窗/收窗，顺手落盘，重启还在。"""
        settings.save(debug_view_on=on)
        if self.on_toggle_debug:
            self.on_toggle_debug(on)

    def set_debug_switch(self, on):
        """调试窗被用户直接关掉时把开关拨回去；屏蔽信号，免得又回调一圈。"""
        self.debugSwitch.blockSignals(True)
        self.debugSwitch.setChecked(on)
        self.debugSwitch.blockSignals(False)

    def _settings_feedback(self, text, error=False):
        color = "#b44832" if error else _GREEN
        qss = f"BodyLabel {{ color: {color}; background: transparent; }}"
        setCustomStyleSheet(self.settingsFeedback, qss, qss)
        bind(self.settingsFeedback, text)
        self.settingsFeedback.show()

    def open_settings(self):
        if self.pages.currentWidget() != self.settingsPage:
            self._preferences_chat = self._shown
            self.preferenceScope.blockSignals(True)
            self.preferenceScope.clear()
            self.preferenceScope.addItem(T("全局默认偏好"))
            if self._preferences_chat:
                self.preferenceScope.addItem(T("会话偏好 · {name}").format(name=self._preferences_chat))
            self.preferenceScope.setCurrentIndex(0)
            self.preferenceScope.blockSignals(False)
            self._load_settings()
        self.pages.setCurrentWidget(self.settingsPage)
        self.settingsButton.setEnabled(False)
        self.apiConsent.setFocus()
        self.settingsPage.verticalScrollBar().setValue(0)

    def _back_home(self):
        self.jev.keyEdit.clear()
        self.draft.keyEdit.clear()
        self.apiConsent.setChecked(False)
        self.pages.setCurrentWidget(self.home)
        self.settingsButton.setEnabled(True)

    def _fill(self, index):
        if self._busy or not self.can_fill(self._result) or index >= len(self.cands):
            return
        try:
            self._record_selection(index)
            if self.on_fill(self.cands[index]) is False:
                self.set_status("正在核验当前聊天窗口和输入框…", "busy")
                return
        except Exception as e:
            # 状态栏保持友好文案；真实原因和压缩堆栈进聊天记录，认得出是哪一步炸的
            import traceback
            self.set_status("未能填入，请确认聊天窗口可用后重试，或复制回复。", "error")
            self.log(f"[填入失败] {type(e).__name__}: {e}")
            self.log(f"[填入失败堆栈] {' '.join(traceback.format_exc().split())[:300]}")
            return
        self.set_status("已尝试填入，请确认内容后发送。", "success")

    def _copy(self, index):
        if index >= len(self.cands):
            return
        self.app.clipboard().setText(self.cands[index])
        self._record_selection(index)
        if self.on_research_event:
            self.on_research_event("copy", self._result, candidate_index=index)
        self.set_status("回复已复制，可粘贴并修改。", "success")

    def _capture_toggled(self, on):
        """用户自己拨的开关：界面先改，再通知父进程去开/停采集。"""
        self._capture_text(on)
        if self.on_toggle_capture:
            self.on_toggle_capture(on)

    def set_update(self, latest, url):
        """main.py 后台线程查到比当前新的版本才会调这个。只显示版本号和 Release 链接，别的什么都没有。"""
        bind(self.updateLabel, lambda: T("有新版本 v{version}").format(version=latest))
        self.updateLink.setUrl(url)
        self.updateBar.show()

    def set_capture(self, on, reason=""):
        """父进程回报的状态：只改界面，不回调（不然和父进程来回打架）。reason 为空用默认说明。"""
        self.captureSwitch.blockSignals(True)
        self.captureSwitch.setChecked(on)
        self.captureSwitch.blockSignals(False)
        self._capture_text(on, reason)

    def _capture_text(self, on, reason=""):
        """开关状态对应的状态行和空态文案。暂停时仅保留复制。"""
        configured = settings.has_key()
        if not on:
            self.invalidate_replies()
            self.set_status(reason or "采集已暂停，聊天内容不再读取", "warning")
        elif configured:
            self.set_status("等待新消息", "idle")
        else:
            self.set_status("请先在设置中配置模型", "warning")
        if self._busy or self.cands:  # 正在生成或已有候选时，空态卡片本来就看不见
            return
        if not on:
            bind(self.emptyTitle, "采集已暂停", "setText")
            bind(self.emptyHint, "聊天内容暂时不再读取。\n打开标题栏的开关，继续接收新消息。", "setText")
            self.setupButton.setVisible(not configured)
        else:
            self._empty_text()

    def set_busy(self, busy):
        self._busy = busy
        self.progress.setVisible(busy)
        if busy:
            self.invalidate_replies()
            self.progress.start()
            self.set_status("正在根据新消息整理回复…", "busy")
            if not self.cands:
                bind(self.emptyTitle, "正在想一句合适的回复", "setText")
                bind(self.emptyHint, "正在结合上下文生成建议，稍等一下。", "setText")
                self.setupButton.hide()
        else:
            self.progress.stop()
            if not self.cands:
                self._empty_text()
        for card in self.cards:
            card.set_available(self._current and not busy and self.can_fill(self._result))

    def _empty_text(self):
        """空态卡片的默认文案，配好没配好两套说法。"""
        configured = settings.has_key()
        bind(self.emptyTitle, "等待对方的新消息" if configured else "先设置，再开始")
        bind(self.emptyHint, "保持聊天窗口打开。\n收到新消息后，回复建议会出现在这里。"
                            if configured else "配置模型和关系背景，\n让建议更贴近你们的对话。")
        self.setupButton.setVisible(not configured)

    def _vote(self, result, index):
        if self.native_current(result):
            self.native_action(result, "prefer", index)
            for card in self.cards:
                if card.vote:
                    card.vote.setEnabled(False)

    def _decide(self, action):
        if self.native_current(self._result):
            minutes = self.bufferBox.currentData() if self.bufferBox.isVisible() else None
            self.native_action(self._result, action, minutes)

    def invalidate_replies(self):
        self.nativePanel.hide()
        for card in self.cards:
            if card.vote:
                card.vote.setEnabled(False)
        self._current = False
        if self.cands:
            generated_at = self._result.get("generated_at") if self._result else None
            time_label = datetime.fromtimestamp(generated_at).strftime("%H:%M") if generated_at else ""
            bind(self.updated, lambda: " ".join(filter(None, (time_label, T("上次建议")))))
        for card in self.cards:
            card.set_available(False)

    def set_status(self, text, kind="idle"):
        colors = {"idle": _MUTED, "busy": _GREEN, "success": _GREEN,
                  "warning": "#93611d", "error": "#b44832"}
        markers = {"idle": "●", "busy": "●", "success": "✓", "warning": "!", "error": "!"}
        qss = f"BodyLabel {{ color: {colors.get(kind, _MUTED)}; background: transparent; }}"
        setCustomStyleSheet(self.status, qss, qss)
        bind(self.status, lambda: f"{markers.get(kind, '●')}  {text() if callable(text) else T(text)}")
        if kind == "error" and self._busy:
            self.set_busy(False)
        if kind == "error" and not self.cands:
            bind(self.emptyTitle, "暂时没有可用的回复", "setText")
            bind(self.emptyHint, "请按上方提示处理。收到新的对方消息后会再次尝试。", "setText")
            self.setupButton.setVisible(not settings.has_key())

    def _toggle_history(self):
        self.feed.setVisible(self.feed.isHidden())
        self._history_title()

    def _history_title(self):
        action = "展开聊天记录" if self.feed.isHidden() else "收起聊天记录"
        count = self.counts.get(self._shown, 0)
        bind(self.historyButton, lambda: T(action) + (f" · {count}" if count else ""))

    @staticmethod
    def _log_text(entry):
        if isinstance(entry, str):  # 诊断信息保持原文
            return entry
        who, name, text, timestamp = entry
        speaker = (name or T("对方")) if who == "her" else T("我")
        return f"{timestamp}  {speaker}\n{text}\n"

    def _refresh_history_text(self):
        bar = self.feed.verticalScrollBar()
        position = bar.value()
        follow = position >= bar.maximum() - 4
        self.feed.setPlainText("\n".join(self._log_text(entry) for entry in self._feed_entries))
        bar.setValue(bar.maximum() if follow else position)

    def log(self, line):
        """采集状态行：只进正在看的那个会话，不按会话存。"""
        bar = self.feed.verticalScrollBar()
        follow = self.feed.isHidden() or bar.value() >= bar.maximum() - 4
        self._feed_entries.append(line)
        del self._feed_entries[:-_LOG_LINES]
        self.feed.appendPlainText(self._log_text(line))
        if follow:
            bar.setValue(bar.maximum())

    def log_message(self, who, text, name="", timestamp=None, chat=None):
        """按会话存一份；只有正在看的那个会往显示区里写。"""
        chat = chat or self._shown
        timestamp = timestamp or datetime.now().strftime("%H:%M")
        self.counts[chat] = self.counts.get(chat, 0) + 1
        lines = self.feeds.setdefault(chat, [])
        lines.append((who, name, text, timestamp))
        del lines[:-_LOG_LINES]
        if who == "her":
            self.hers[chat] = text
        self._add_chat(chat)
        if chat != self._shown:
            return
        self.log(lines[-1])
        if who == "her":
            self._show_latest(text)
        self._history_title()

    def _show_latest(self, text):
        self.latest.setText(text if len(text) <= 120 else text[:120] + "…")
        self.latest.setToolTip(text)
        self.context.show()

    def current_chat(self):
        """界面上正在看的会话（不一定是微信当前开着的那个）。"""
        return self._shown

    def set_chat(self, title):
        """微信切到了哪个会话：登记进下拉框并自动跟过去，不触发用户选择的回调。"""
        if not title:
            self._chat = ""
            self._follow_text()
            self.invalidate_replies()
            return
        browsing = self._shown != self._chat  # 正看着的就是它、但之前是「浏览中」：也得重画，把填入放开
        self._chat = title
        self._add_chat(title)
        if title != self._shown or browsing:
            self.chatBox.blockSignals(True)
            self.chatBox.setCurrentIndex(self.chatBox.findText(title))
            self.chatBox.blockSignals(False)
            self._switch_to(title)
        self._follow_text()

    def _add_chat(self, title):
        """新会话自动进下拉框；addItem 添第一条时会自己选中，别让它触发切换。"""
        if not title or self.chatBox.findText(title) >= 0:
            return
        self.chatBox.blockSignals(True)
        self.chatBox.addItem(title)
        self.chatBox.blockSignals(False)

    def _on_chat_selected(self, index):
        """用户自己挑了一个会话：只换看的内容，微信那边不动。"""
        title = self.chatBox.itemText(index)
        if title and title != self._shown:
            self._switch_to(title)

    def _switch_to(self, title):
        """换正在看的会话：记录、对方最近说、条数、上次的建议一起换过去。"""
        self._shown = title
        self._feed_entries = list(self.feeds.get(title, []))
        self._refresh_history_text()
        self.feed.verticalScrollBar().setValue(self.feed.verticalScrollBar().maximum())
        her = self.hers.get(title)
        if her:
            self._show_latest(her)
        else:
            self.context.hide()
        self._history_title()
        self._follow_text()
        self._render_targets()
        self.show_cached(self.result_of(title) if self.result_of else None)

    def _enable_group(self):
        if self._research_active:
            return
        try:
            settings.save(reply_target_on=True)
        except (ValueError, OSError):
            self.set_status("未能保存群聊设置。", "warning")
            return
        self._render_targets()
        if self.on_settings_saved:
            self.on_settings_saved()

    def _apply_group_alias(self):
        if self._shown != self._chat or self._research_active:
            self.set_status("请先回到当前群聊。", "warning")
            return
        if self.on_group_alias:
            self.on_group_alias(self._shown, self.aliasEdit.text())

    def set_targets(self, chat, senders, current, nickname=""):
        """某个会话的发言人名单（最近的在前）和当前回复对象；正看着它才重画。"""
        self.targets[chat] = (list(senders), current)
        self.groupNames[chat] = nickname
        if chat == self._shown:
            self._render_targets()

    def _render_targets(self):
        """开关关着、或这个会话没有发言人（单聊），这一行就不出现。
        重填下拉框时屏蔽信号，别把自己的填充当成用户挑的。"""
        senders, current = self.targets.get(self._shown, ([], None))
        visible = bool(senders) and settings.reply_target()
        self.targetRow.setVisible(visible)
        self.groupEnable.setVisible(bool(senders) and not visible)
        self.aliasRow.setVisible(visible)
        alias = self.groupNames.get(self._shown, "")
        if self._aliasTitle != (self._shown, alias):
            self._aliasTitle = (self._shown, alias)
            self.aliasEdit.setText(alias)
        if not visible:
            return
        self.targetBox.blockSignals(True)
        self.targetBox.clear()
        self.targetBox.addItems([T("智能识别 · 单独 @ 我"), *senders])
        self.targetBox.setCurrentIndex(senders.index(current) + 1 if current in senders else 0)
        self.targetBox.blockSignals(False)

    def _on_target_selected(self, index):
        senders, current = self.targets.get(self._shown, ([], None))
        if not 0 <= index <= len(senders):
            return
        name = senders[index-1] if index else None
        if name == current:
            return
        self.targets[self._shown] = (senders, name)
        self.set_status("正在核对群聊对象…" if name else "已恢复智能识别。", "busy")
        if self.on_target_change:
            self.on_target_change(self._shown, name)

    def at_prefix_enabled(self):
        """填入时要不要带「@名字 」前缀（只记在界面上，不落盘）。"""
        return self.targetRow.isVisible() and self.atCheck.isChecked()

    def _follow_text(self):
        bind(self.chatFollow, ("跟随" if self._shown == self._chat else "浏览中") if self._chat else "")

    def displayed_result(self):
        return self._result

    def show_cached(self, result):
        """把某个会话上次的结果放回界面；没有就回到空态。浏览别的会话时只给看不给填——
        微信当前开着的不是它，填进去就串会话了。"""
        if result:
            self.show(result)
        else:
            self._result = None
            self.nativePanel.hide()
            self.cands = []
            self._clear_cards()
            self.insight.hide()
            self.referenceNote.hide()
            self.empty.show()
            bind(self.updated, "", "setText")
            self._empty_text()
        if self._shown != self._chat:
            self.invalidate_replies()
            self.set_status(lambda: T("正在浏览「{name}」，建议可复制。").format(name=self._shown))

    def show(self, result):
        """按推荐顺序展示，按钮始终绑定 candidates 的原始索引。"""
        self._result = result
        self.cands = result["candidates"]
        self.set_busy(False)
        self._current = bool(self.cands) and self.can_fill(result)
        self._clear_cards()
        best = result.get("best_index")
        if best not in range(len(self.cands)):
            best = None
        raw_scores = result.get("scores") or []
        scores = [raw_scores[i] if i < len(raw_scores) else None for i in range(len(self.cands))]
        if best is None:
            scores = [None] * len(self.cands)
        # 按概率降序排，推荐位（API 给的 choice）强制第一，同分按原索引
        order = sorted(range(len(self.cands)), key=lambda i: (i != best, -(scores[i] or 0), i))
        for position, index in enumerate(order):
            card = _ReplyCard(self, index, recommended=index == best, number=position + 1, score=None)
            card.set_available(self._current)
            self.replyBox.addWidget(card)
            self.cards.append(card)
        reply_to = result.get("reply_to")
        bind(self.insightTitle, lambda: T("对话参考 · 回复给 {name}").format(name=reply_to)
             if reply_to else T("对话参考"))
        answers = result.get("answers") or {}
        bind(self.summary, lambda: T("建议：") + _choice(answers, "best_action"))
        bind(self.intent, lambda: T("可能意图 · ") + _choice(answers, "true_intent") +
                                 "\n" + T("可能需要 · ") + _choice(answers, "she_needs"))
        score = (answers.get("danger_level") or {}).get("score")
        valid_score = isinstance(score, (int, float)) and isfinite(score) and 0 <= score <= 9
        bind(self.tension, lambda: f"{T('紧张度')} {score:.0f}/9" if valid_score else T("紧张度待判断"))
        color = "#996819" if valid_score and score >= 3 else _MUTED
        if valid_score and score >= 6:
            color = "#b44832"
        qss = f"BodyLabel {{ color: {color}; background: transparent; }}"
        setCustomStyleSheet(self.tension, qss, qss)
        self.empty.setVisible(not self.cands)
        explanation = result.get("explanation") or {}
        if result.get("judge_backend") == "llm" or result.get("condition") == "C":
            evidence = explanation.get("evidence") or []
            lines = [f"生成时片段消息 #{item['message']}（{item['from']}）\n"
                     f"依据：{item['quote']}\n原消息：{item.get('source_text', item['quote'])}" for item in evidence]
            lines.append("出处已逐字核对；解释仍可能错误。" if evidence else "没有可核对的模型证据。")
            lines.append(explanation.get("limitations", "不能确认对方真实意图；请人工核对。"))
            if explanation.get("warning"):
                lines.append(explanation["warning"])
            bind(self.intent, "\n".join(lines))
            bind(self.tension, "不提供心理置信度")
        data = result.get("native")
        self.nativePanel.setVisible(bool(data and self.native_action and self.native_current(result)))
        if data:
            choose = result.get("status") == "decision"
            self.decisionPanel.setVisible(choose)
            self.resetStyle.setVisible(bool(self.cands))
            deadline = data.get("deadline")
            self.bufferBox.clear()
            self.bufferBox.setVisible(choose and deadline is not None)
            if choose and deadline is not None:
                self.bufferBox.addItem("接受时 · 未确认预留时间", userData=None)
                for minutes in (0,10,20,30):
                    if deadline>=minutes:
                        self.bufferBox.addItem("接受时预留 %d 分钟" % minutes, userData=minutes)
                self.bufferBox.setCurrentIndex(0)
            self.empty.hide()
            needs_check = choose or data.get("uncertain") or not self.cands
            ink, background = ("#854507", "#fff0d5") if needs_check else ("#15634c", "#dff4ea")
            badge = "等你决定" if choose else "需要核对" if needs_check else "本机已筛选"
            bind(self.tension, badge)
            qss = f"BodyLabel {{color:{ink}; background:{background}; border-radius:8px; padding:4px 9px;}}"
            setCustomStyleSheet(self.tension, qss, qss)
            detail = "本轮意图" if choose else "推荐依据"
            if self.cands:
                detail += f"  ·  保留 {len(self.cands)} 条"
            if reply_to:
                detail += f" · 回复给 {reply_to}"
            bind(self.insightTitle, detail)
            self.summary.setText(data["note"])
            quotes = "\n".join("「" + q + "」" for q in data.get("quotes", []))
            self.intent.setText(("依据原文 · "+quotes+"\n请核对识别文字与回复内容。") if quotes
                                else "选择仅对当前这条消息有效。" if choose else "")
        self.insight.setVisible(result.get("condition") not in ("A", "B"))
        self.referenceNote.setVisible(bool(self.cands) and not self._compact)
        generated_at = result.get("generated_at")
        updated_at = datetime.fromtimestamp(generated_at).strftime("%H:%M") if generated_at else ""
        label = "更新" if self._current else "上次建议"
        bind(self.updated, lambda: " ".join(filter(None, (updated_at, T(label)))))
        if result.get("status") in ("decision","wait"):
            self.set_status("等待你选择本轮意图。" if result["status"]=="decision" else "本轮暂不回复。")
        elif result.get("status") == "boundary":
            self.set_status("对方表达了明确边界，建议暂停联系。", "warning")
        elif result.get("status") == "uncertain":
            self.set_status("对话意图或事实不确定，建议先澄清或等待。", "warning")
        elif not self._current and self.cands:
            self.set_status("此建议已过期，可以复制并自行检查。", "warning")
        elif result.get("ranking_status") == "failed":
            self.set_status("已生成候选，排序不可用，请自行判断。", "warning")
        elif result.get("status") == "partial":
            self.set_status("只完成了部分分析，请自行判断。", "warning")
        elif self.cands:
            self.set_status("建议已更新，选一句适合你的回复", "success")
        else:
            self.set_status("未生成可用回复，请等待下一条新消息。", "error")

    def _clear_cards(self):
        for card in self.cards:
            self.replyBox.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []

    def after(self, ms, fn):
        QTimer.singleShot(ms, fn)

    def run(self):
        self.app.exec()
