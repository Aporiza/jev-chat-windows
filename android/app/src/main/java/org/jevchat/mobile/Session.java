package org.jevchat.mobile;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.graphics.Bitmap;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import java.util.ArrayList;
import java.util.List;

/** All mutable state is owned by the main looper. No chat persistence. */
public final class Session {
    public interface Listener { void changed(); }
    private final Context context;
    public final Handler main = new Handler(Looper.getMainLooper());
    public final SettingsStore settings;
    public final Research research = new Research();
    public final StableText stable = new StableText();
    public final GenerationGate gate = new GenerationGate();
    private final ModelClient client = new ModelClient();
    private final List<Listener> listeners = new ArrayList<>();
    public String text = "", status = "尚未录屏：可以先授权，或使用手工文本备用入口";
    private static final String DEFAULT_GOAL = "准确、尊重边界地回应";
    private static final String DEFAULT_TONE = "礼貌简短";
    public String goal = DEFAULT_GOAL, tone = DEFAULT_TONE;
    public boolean capturing, paused, automatic, previewWanted, uiVisible, revalidating;
    public int left = 0, top = 12, right = 100, bottom = 82;
    public Reply reply;
    private final java.util.concurrent.ExecutorService planningWorker =
            java.util.concurrent.Executors.newSingleThreadExecutor();
    private long planRevision;
    private boolean planning;
    NativeAdvisor.Plan decision;
    private String styleMemory = "{}";
    private final java.util.Map<String,String> groupMemory = new java.util.HashMap<>();
    private String currentSpeaker = "";
    String groupAlias = "", groupTarget = "";
    boolean voted;
    public long generation;
    public Bitmap preview;
    public CaptureService capture;
    private String autoAttempt = "";
    // An intentionally empty edit must survive revalidation of the same screen.
    private boolean manualOverride;
    private long contextRevision;
    long contextRevision() { return contextRevision; }
    private Runnable timeout;
    // One latest stable snapshot, never a growing list of API requests.
    private Runnable queuedGeneration;
    boolean hasQueuedGeneration() { return queuedGeneration != null; }

    private void clearQueuedGeneration() {
        if (queuedGeneration != null) main.removeCallbacks(queuedGeneration);
        queuedGeneration = null;
    }

    private void queueGeneration(long delay, boolean auto, String intent, int reserve) {
        if (queuedGeneration != null) return;
        final long revision = contextRevision;
        final String snapshot = text;
        final long expires = now() + 35000;
        queuedGeneration = new Runnable() {
            public void run() {
                if (queuedGeneration != this) return;
                if (revision != contextRevision || !snapshot.equals(text) || research.active
                        || (capturing && (paused || (revalidating && !uiVisible)))
                        || (auto && (!automatic || !capturing || uiVisible || manualOverride))) {
                    clearQueuedGeneration();
                    return;
                }
                long remaining = gate.delayMillis(now());
                if (now() >= expires) {
                    clearQueuedGeneration();
                    autoAttempt = snapshot;
                    status("新消息仍在本机，上一请求未退出，请手动生成。");
                    return;
                }
                if (gate.busy() || client.busy() || planning || remaining > 0) {
                    main.postDelayed(this, Math.max(200L, remaining));
                    return;
                }
                clearQueuedGeneration();
                generate(auto, intent, reserve, null);
            }
        };
        main.postDelayed(queuedGeneration, Math.max(200L, delay));
        status("新消息已暂存，当前请求和等待间隔结束后会合并生成。");
    }
    public Session(Context context) { this.context = context; settings = new SettingsStore(context); }
    public long now() { return SystemClock.elapsedRealtime(); }
    public void add(Listener l) { listeners.add(l); }
    public void remove(Listener l) { listeners.remove(l); }
    public void notifyChanged() { for (Listener l : new ArrayList<>(listeners)) l.changed(); }
    public void status(String value) { status = value; notifyChanged(); }
    public void invalidate() {
        if (hasQueuedGeneration()) autoAttempt = text;
        clearQueuedGeneration();
        if (gate.busy()) research.generated(generation, 0, Research.Event.generate_obsolete, now());
        planRevision++;
        planning = false; decision = null; voted = false;
        gate.cancel(); client.cancel(); reply = null; research.clearCandidates();
        if (timeout != null) main.removeCallbacks(timeout);
    }
    public void interruptTrial() {
        boolean hadTrial = research.trial;
        research.end(Research.Outcome.aborted, now());
        if (hadTrial) resetPreferences();
    }
    public void resetPreferences() {
        goal = DEFAULT_GOAL;
        tone = DEFAULT_TONE;
    }

    // Explicit chat changes and all projection stops end the previous consent scope.
    private void resetConversation() {
        automatic = false;
        styleMemory = "{}";
        groupAlias = ""; groupTarget = ""; currentSpeaker = "";
        groupMemory.clear();
        resetPreferences();
    }

    void switchChat() {
        resetConversation();
        if (capture != null) {
            capture.regionChanged();
        } else {
            unsafeFrame("上下文已清空，请重新核对聊天内容");
        }
        status("已清除旧聊天、目标、语气及偏好，自动生成已关闭");
    }

    void captureEnded(String reason) {
        resetConversation();
        unsafeFrame(reason);
        clearPreview();
    }

    void captureStarted() {
        // Manual input must not mask the first stable OCR result of a new projection.
        if (manualOverride || !text.isEmpty() || planning || gate.busy()) {
            resetConversation();
            clearContext();
        }
        stable.reset();
        revalidating = false;
        status("录屏已启动，请打开获授权微信；每约两秒本地识别，说话人不确定");
    }
    public void unsafeFrame(String reason) {
        revalidating = false;
        stable.reset(); clearContext(); status(reason);
    }
    private void clearContext() {
        contextRevision++;
        manualOverride = false;
        invalidate(); text = ""; autoAttempt = ""; interruptTrial();
    }
    public void suspendForControls(String reason) {
        invalidate(); stable.revalidate(); revalidating = true;
        // Keep text, corrections, goals, trial and auto dedup. No disk snapshot is made.
        status(reason);
    }
    public void ocr(String value) {
        if (!capturing || paused) return;
        if (value.length() > 12000) { unsafeFrame("文字过长，请缩小识别区域"); return; }
        String accepted = stable.offer(value);
        if (stable.changed) {
            boolean followup = stable.appended && !manualOverride && !research.active && !revalidating;
            revalidating = false;
            if (followup) {
                // Hide old controls immediately, but let the already sent request finish.
                clearQueuedGeneration();
                contextRevision++;
                planRevision++;
                planning = false;
                decision = null;
                reply = null;
                voted = false;
                text = "";
                research.clearCandidates();
                status = "收到后续消息，正在核对新画面…";
            } else {
                clearContext();
                status = "画面文字变化，旧候选已废弃；等待两帧稳定（如有试次已中断）";
            }
        }
        if (accepted != null && revalidating) {
            revalidating = false;
            status = "返回后两帧已核验：屏幕文字未变，保留人工纠正与当前试次";
        }
        if (accepted != null && !manualOverride && text.isEmpty()) { text = accepted; status = "本地 OCR 已稳定；说话人不确定，请核对后生成"; }
        else if (value.trim().isEmpty()) status = "未识别到文字：可能空白、受保护画面或区域不合适";
        notifyChanged();
        if (accepted != null && !manualOverride && automatic && !text.isEmpty()
                && !hasQueuedGeneration() && !autoAttempt.equals(text)) generate(true);
    }
    public void edit(String value) {
        edit(value, "", "");
    }
    void edit(String value, String nickname, String target) {
        String alias = nickname.trim();
        if (!alias.equals(groupAlias) || !value.trim().equals(text)) groupMemory.clear();
        currentSpeaker = "";
        groupAlias = alias;
        groupTarget = target.trim();
        invalidate(); contextRevision++; manualOverride = true;
        text = value.trim(); autoAttempt = text;
        // Even a transient OCR change must not re-enable transmission after clearing.
        if (text.isEmpty()) automatic = false;
        research.event(Research.Event.manual_edit, now());
        status(text.isEmpty() ? "文本已清空，自动生成已关闭。画面未变时不会恢复原文。"
                : "文本已人工纠正；本次请显式点击生成，下一次画面变化会使其失效");
    }
    public void preferences(String nextGoal, String nextTone) {
        if (!research.condition.equals("C") || (research.active && !research.trial)) {
            status("研究中仅 C 当前试次可改目标/语气"); return;
        }
        invalidate(); goal = nextGoal; tone = nextTone;
        research.event(Research.Event.correct, now()); status("目标/语气已修改，请重新生成");
    }
    public void generate(boolean auto) { generate(auto, "", -1, null); }

    void decide(NativeAdvisor.Plan displayed, String intent, int reserve) {
        if (decision == null || decision != displayed || research.active || !research.condition.equals("C")) return;
        generate(false, intent, reserve, null);
    }

    void vote(Reply displayed, int index) {
        if (reply == null || reply != displayed || voted || research.active || revalidating
                || reply.scope.isEmpty() || index < 0 || index >= reply.candidates.size()) return;
        try {
            String updated = NativeAdvisor.prefer(context, memoryFor(currentSpeaker), displayed, index);
            if (currentSpeaker.isEmpty()) styleMemory = updated;
            else groupMemory.put(currentSpeaker, updated);
            voted = true;
            status("已记住本次使用的表达偏好，切换聊天请清空。");
        } catch (RuntimeException e) { status("未能更新偏好，原有设置保留"); }
    }

    private String memoryFor(String sender) {
        return sender.isEmpty() ? styleMemory : groupMemory.getOrDefault(sender, "{}");
    }

    void forgetStyle() {
        if (currentSpeaker.isEmpty()) styleMemory = "{}";
        else groupMemory.remove(currentSpeaker);
        invalidate();
        status("已清除本次偏好和旧候选");
    }

    private void prepare(boolean auto, String intent, int reserve) {
        final long ticket = ++planRevision;
        final String snapshot = text, nickname = groupAlias, selected = groupTarget;
        decision = null; reply = null; planning = true;
        status("正在本机核对意图与时间…");
        planningWorker.execute(() -> {
            try {
                NativeAdvisor.Plan plan = NativeAdvisor.plan(context, snapshot, intent, reserve, nickname, selected);
                main.post(() -> {
                    if (ticket != planRevision) return;
                    planning = false;
                    if (!text.equals(snapshot) || research.active || !research.condition.equals("C")) return;
                    if (plan.status.equals("ready")) {
                        generate(auto, intent, reserve, plan);
                    } else {
                        if (plan.status.equals("decision")) decision = plan;
                        if (plan.status.equals("boundary")) reply = Reply.boundaryReply();
                        status(plan.note);
                    }
                });
            } catch (RuntimeException | LinkageError e) {
                main.post(() -> {
                    if (ticket != planRevision) return;
                    planning = false; automatic = false;
                    status("本机核对未通过，未调用模型。请检查识别结果、密钥字样或预留时间。");
                });
            }
        });
    }

    private void generate(boolean auto, String intent, int reserve, NativeAdvisor.Plan plan) {
        if (capturing && ((auto && uiVisible) || (revalidating && !uiVisible))) {
            status("返回共享页后需两帧重新核验；控制界面只允许显式生成，不自动发送"); return;
        }
        if (!GenerationGate.allowed(research.condition, research.active, research.trial)) {
            status("A 人工条件禁止模型请求；研究 B/C 请先开始试次"); return;
        }
        if (text.trim().isEmpty()) { status("请等待稳定文字或先输入文本"); return; }
        if (paused && capturing) { status("采样已暂停，请恢复或停止录屏后使用手工模式"); return; }
        if ((!groupAlias.isEmpty() || !groupTarget.isEmpty()) && (research.active || !research.condition.equals("C"))) {
            status("请切换到日常 C 模式再使用群聊助手。"); return;
        }
        boolean waiting = planning || client.busy() || gate.busy() || gate.delayMillis(now()) > 0;
        // Manual users authorize only the snapshot they explicitly selected.
        if (!research.active && waiting && (auto || !autoAttempt.equals(text)
                || !intent.isEmpty() || (manualOverride && !gate.busy() && !planning))) {
            queueGeneration(gate.delayMillis(now()), auto, intent, reserve);
            return;
        }
        if (!waiting) clearQueuedGeneration();
        autoAttempt = text; // explicit generation also consumes automatic dedup; failures never loop
        if (planning || client.busy() || gate.busy()) { status("上一请求仍在执行或取消中，请稍后手动重试"); return; }
        // Missing credentials are a synchronous UI state, even before the local runtime starts.
        boolean configured = settings.hasKey();
        boolean cooperative = !research.active && research.condition.equals("C");
        if ((!configured || !cooperative) && Reply.boundary(text)) {
            invalidate(); reply = Reply.boundaryReply(); status("检测到明确勿扰，不生成追问或候选"); return;
        }
        if (!configured) { status("未配置运行时密钥；OCR 和手工操作仍可用，请到设置填写"); return; }
        if (cooperative && plan == null) {
            prepare(auto, intent, reserve); return;
        }
        long id = gate.begin(now(), research.condition, research.active, research.trial);
        if (id < 0) { status("生成至少间隔 5 秒；请稍后手动重试"); return; }
        final long requestRevision = contextRevision;
        voted = false; reply = null; generation = id;
        research.generated(id, 0, Research.Event.generate_start, now());
        status("正在生成，最多 30 秒；可随时取消");
        timeout = () -> {
            if (gate.busy() && generation == id) {
                research.generated(id, 0, Research.Event.generate_failed, now());
                gate.cancel(); client.cancel(); reply = null;
                if (requestRevision != contextRevision) return;
                automatic = false;
                status("已达 30 秒总预算；请求已废弃，可手动重试");
            }
        };
        main.postDelayed(timeout, 30000);
        currentSpeaker = plan == null ? "" : plan.target;
        String scoped = plan == null || plan.chat == null ? text : plan.chat;
        boolean started = client.request(context, settings, scoped, goal, tone, plan,
                memoryFor(currentSpeaker), main, (result, error) -> {
            if (generation != id || !gate.busy()) return;
            main.removeCallbacks(timeout);
            long receivedAt = now();
            boolean timely = gate.finish(id, receivedAt);
            if (requestRevision != contextRevision) return;
            if (!timely) {
                research.generated(id, 0, Research.Event.generate_failed, receivedAt);
                automatic = false;
                status("响应超出 30 秒预算，已丢弃；请手动重试");
                return;
            }
            reply = result;
            if (result == null) automatic = false;
            research.generated(id, result == null ? 0 : result.candidates.size(),
                    result == null ? Research.Event.generate_failed : Research.Event.generate_ok, now());
            status(result == null ? error : "候选仅供核对；复制不代表发送或成功");
        });
        if (!started) { invalidate(); status("上一网络请求尚未退出，请稍后重试"); }
    }
    public void copy(int index, Reply displayed) {
        if (capturing && revalidating && !uiVisible) return;
        if (reply == null || reply != displayed || index < 0 || index >= reply.candidates.size()) return;
        ClipboardManager cm = (ClipboardManager) context.getSystemService(Context.CLIPBOARD_SERVICE);
        ClipData clip = ClipData.newPlainText("Jev 候选（请人工核对）", reply.candidates.get(index));
        if (android.os.Build.VERSION.SDK_INT >= 33) {
            android.os.PersistableBundle extras = new android.os.PersistableBundle();
            extras.putBoolean(android.content.ClipDescription.EXTRA_IS_SENSITIVE, true); clip.getDescription().setExtras(extras);
        }
        cm.setPrimaryClip(clip);
        research.copy(generation, index, now()); status("已由你点击复制；请自行粘贴核对，未自动发送");
    }
    public void changeCondition(String condition) {
        invalidate(); research.condition(condition, now()); resetPreferences(); automatic = false;
        status("条件已更改，旧结果及试次失效");
    }
    public void clearPreview() {
        Bitmap previous = preview; preview = null; notifyChanged();
        if (previous != null && !previous.isRecycled()) previous.recycle();
    }
    public void setPreview(Bitmap bitmap) {
        Bitmap old = preview; preview = bitmap; notifyChanged();
        if (old != null && !old.isRecycled()) old.recycle();
    }
    public void stop() {
        if (capture != null) capture.stopCapture("已停止录屏，资源已释放；重新开始须系统授权");
        else captureEnded("已停止并废弃旧结果");
    }
}
