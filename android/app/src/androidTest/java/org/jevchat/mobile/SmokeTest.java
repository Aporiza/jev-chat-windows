package org.jevchat.mobile;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.os.ParcelFileDescriptor;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import androidx.test.uiautomator.By;
import androidx.test.uiautomator.UiDevice;
import androidx.test.uiautomator.UiObject2;
import androidx.test.uiautomator.Until;
import com.google.android.gms.tasks.Tasks;
import com.google.mlkit.vision.common.InputImage;
import com.google.mlkit.vision.text.TextRecognition;
import com.google.mlkit.vision.text.TextRecognizer;
import com.google.mlkit.vision.text.chinese.ChineseTextRecognizerOptions;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.Rule;
import org.junit.rules.TestName;
import org.junit.runner.RunWith;
import static org.junit.Assert.*;
import static androidx.test.espresso.Espresso.onView;
import static androidx.test.espresso.action.ViewActions.click;
import static androidx.test.espresso.action.ViewActions.closeSoftKeyboard;
import static androidx.test.espresso.action.ViewActions.replaceText;
import static androidx.test.espresso.action.ViewActions.scrollTo;
import static androidx.test.espresso.assertion.ViewAssertions.matches;
import static androidx.test.espresso.matcher.RootMatchers.isDialog;
import static androidx.test.espresso.matcher.ViewMatchers.withContentDescription;
import static androidx.test.espresso.matcher.ViewMatchers.withId;
import static androidx.test.espresso.matcher.ViewMatchers.withText;

/** No real API keys, paid requests, personal chats or online model demo. */
@RunWith(AndroidJUnit4.class)
public class SmokeTest {
    @Rule public final TestName testName = new TestName();
    private int diagnosticSequence;
    private final Instrumentation instrumentation = InstrumentationRegistry.getInstrumentation();
    private final Context context = instrumentation.getTargetContext();
    private Session session() { return ((JevApp) context.getApplicationContext()).session; }
    private void main(Runnable action) { instrumentation.runOnMainSync(action); }
    /** Main-thread snapshot only; no text, credentials or blocking UI hierarchy dump. */
    private String captureState() {
        Session s = session();
        return "capturing=" + s.capturing + " paused=" + s.paused + " uiVisible=" + s.uiVisible
                + " revalidating=" + s.revalidating + " textPresent=" + !s.text.isEmpty()
                + " stableChanged=" + s.stable.changed + " trial=" + s.research.trial
                + "\n" + (s.capture == null ? "service=absent" : s.capture.diagnostics());
    }
    /** Test APK only. Emit before UTP uninstalls the app; never depend on adb pull afterwards. */
    private String diagnostics(String stage) {
        java.util.concurrent.atomic.AtomicReference<String> snapshot = new java.util.concurrent.atomic.AtomicReference<>();
        main(() -> snapshot.set("synthetic=true stage=" + stage + " " + captureState()));
        String state = snapshot.get();
        String name = testName.getMethodName() + "-" + (++diagnosticSequence) + "-" + stage;
        emitDiagnostic(name + "-state", state);
        try {
            try (java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream()) {
                UiDevice.getInstance(instrumentation).dumpWindowHierarchy(out);
                emitDiagnostic(name + "-hierarchy", out.toString(java.nio.charset.StandardCharsets.UTF_8.name()));
            }
        } catch (Exception e) {
            emitDiagnostic(name + "-hierarchy", "synthetic hierarchy unavailable");
        }
        return state;
    }
    private void emitDiagnostic(String name, String value) {
        // Under logcat's per-entry byte limit even for Chinese; indexed chunks are reassemblable.
        int chunks = (value.length() + 899) / 900;
        for (int i = 0; i < chunks; i++) {
            String line = "synthetic=true " + name + " part=" + (i + 1) + "/" + chunks + " "
                    + value.substring(i * 900, Math.min(value.length(), (i + 1) * 900));
            android.util.Log.i("JevSyntheticTest", line);
            android.os.Bundle report = new android.os.Bundle();
            report.putString(Instrumentation.REPORT_KEY_STREAMRESULT, line + "\n");
            instrumentation.sendStatus(2, report);
        }
    }
    private void shell(String command) throws Exception {
        ParcelFileDescriptor fd = instrumentation.getUiAutomation().executeShellCommand(command);
        try (java.io.InputStream in = new ParcelFileDescriptor.AutoCloseInputStream(fd)) {
            byte[] buffer = new byte[1024]; while (in.read(buffer) != -1) { /* drain command completion */ }
        }
    }
    @Before public void reset() throws Exception {
        main(() -> {
            Session s = session(); s.stop(); s.research.stop(s.now()); s.changeCondition("C");
            s.previewWanted = false; s.left = 0; s.top = 12; s.right = 100; s.bottom = 82;
        });
        new SettingsStore(context).save(SettingsStore.DEFAULT_ENDPOINT, "gpt-6-astra", "", true, true);
        shell("cmd appops set " + context.getPackageName() + " SYSTEM_ALERT_WINDOW deny");
        shell("pm revoke " + context.getPackageName() + " android.permission.POST_NOTIFICATIONS");
        UiDevice.getInstance(instrumentation).setOrientationNatural();
    }
    @After public void cleanup() throws Exception {
        diagnostics("before-cleanup");
        main(() -> session().stop());
        new SettingsStore(context).save(SettingsStore.DEFAULT_ENDPOINT, "gpt-6-astra", "", true, true);
        UiDevice.getInstance(instrumentation).unfreezeRotation();
    }
    private View find(View root, String label) {
        if (root instanceof android.widget.TextView && label.contentEquals(((android.widget.TextView) root).getText())) return root;
        if (root instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) root).getChildCount(); i++) {
            View found = find(((ViewGroup) root).getChildAt(i), label); if (found != null) return found;
        }
        return null;
    }
    @Test public void launchWithoutKeyAndDeniedOverlayRemainsUsable() {
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(activity -> {
                assertFalse(session().settings.hasKey());
                View start = find(activity.getWindow().getDecorView(), "3 · 开始自动录屏 / 系统授权");
                assertNotNull(start); start.performClick();
                assertTrue(session().status.contains("先点击第 1 步"));
                session().edit("Synthetic：你好，明天见");
                session().generate(false);
                assertTrue(session().status.contains("未配置运行时密钥"));
                assertFalse(session().gate.busy());
                assertNotNull(find(activity.getWindow().getDecorView(), "API 接入 · 服务商 / 模型 / 密钥"));
            });
        }
    }
    @Test public void switchingChatsDiscardsPrivatePreferencesAndAutoConsent() {
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(activity -> {
                Session s = session();
                s.edit("Synthetic：上一个聊天");
                s.preferences("上一个聊天的目标", "上一个聊天的语气");
                s.automatic = true;
                long previous = s.contextRevision();
                find(activity.getWindow().getDecorView(), "切换聊天 / 清空旧上下文").performClick();
                assertTrue(s.contextRevision() > previous);
                assertFalse(s.automatic);
                assertEquals("", s.text);
                assertEquals("准确、尊重边界地回应", s.goal);
                assertEquals("礼貌简短", s.tone);
                assertNull(s.reply);
                assertNull(s.decision);
                assertFalse(s.gate.busy());
            });
        }
    }

    @Test public void confirmationStaysLocalAndExpiresOnManualCorrection() throws Exception {
        new SettingsStore(context).save("https://example.invalid/v1/chat/completions",
                "synthetic-only", "synthetic-not-a-real-api-key", false, true);
        main(() -> {
            session().edit("对方：明天你能替我值班吗？");
            session().generate(false);
        });
        AtomicBoolean ready = new AtomicBoolean();
        long limit = SystemClock.elapsedRealtime() + 15000;
        while (!ready.get() && SystemClock.elapsedRealtime() < limit) {
            main(() -> ready.set(session().decision != null));
            if (!ready.get()) SystemClock.sleep(80);
        }
        assertTrue("Expected an intent decision before any provider request", ready.get());
        main(() -> {
            Session s = session();
            NativeAdvisor.Plan previous = s.decision;
            assertFalse(s.gate.busy());
            s.edit("对方：我自己来吧");
            assertNull(s.decision);
            s.decide(previous, "accept", -1);
            assertFalse(s.gate.busy());
            assertNull(s.reply);
            assertEquals("对方：我自己来吧", s.text);
        });
    }
    @Test public void settingsSaveEncryptsFakeKeyAndDestinationChangeClearsIt() throws Exception {
        SettingsStore settings = new SettingsStore(context);
        settings.save("https://example.invalid/v1/chat/completions", "synthetic-only", "synthetic-not-a-real-api-key", false, true);
        assertEquals("synthetic-only", new SettingsStore(context).model());
        assertEquals("synthetic-not-a-real-api-key", settings.key());
        String encrypted = context.getSharedPreferences("settings", Context.MODE_PRIVATE).getString("ciphertext", "");
        assertFalse(encrypted.contains("synthetic-not-a-real-api-key"));
        settings.save(SettingsStore.DEFAULT_ENDPOINT, "synthetic-only", "", false, true);
        assertFalse(settings.hasKey());
        assertFalse(SettingsStore.validEndpoint("http://example.invalid"));
        assertFalse(SettingsStore.validEndpoint("https://key@example.invalid"));
    }
    @Test public void settingsButtonSavesWithoutAnyKey() {
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            try {
                onView(withText("API 接入 · 服务商 / 模型 / 密钥")).perform(scrollTo(), click());
                onView(withText(ApiConfiguration.TITLE)).inRoot(isDialog()).check(matches(withText(ApiConfiguration.TITLE)));
                onView(withContentDescription("模型 ID")).inRoot(isDialog())
                        .perform(scrollTo(), replaceText("synthetic-settings-test"), closeSoftKeyboard())
                        .check(matches(withText("synthetic-settings-test")));
                diagnostics("settings-input-verified");
                onView(withId(android.R.id.button1)).inRoot(isDialog()).perform(click());
                assertEquals("gpt-6-astra", new SettingsStore(context).model());
                onView(withText(ApiConfiguration.ACK)).inRoot(isDialog()).perform(scrollTo(), click());
                onView(withId(android.R.id.button1)).inRoot(isDialog())
                        .check(matches(withText("保存设置"))).perform(click());
                waitFor(() -> "synthetic-settings-test".equals(session().settings.model())
                        && session().status.startsWith("设置已保存"), 5000);
                assertEquals("synthetic-settings-test", new SettingsStore(context).model());
                assertFalse(new SettingsStore(context).hasKey());
                // Reopen via the actual button: persistence must also populate the real field.
                onView(withText("API 接入 · 服务商 / 模型 / 密钥")).perform(scrollTo(), click());
                onView(withContentDescription("模型 ID")).inRoot(isDialog())
                        .check(matches(withText("synthetic-settings-test")));
                onView(withId(android.R.id.button2)).inRoot(isDialog()).perform(click());
            } catch (AssertionError | RuntimeException failure) {
                diagnostics("settings-failure-before-close");
                throw failure;
            }
        }
    }
    @Test public void copyRequiresActualButtonAndDoesNotLogSuccess() {
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(activity -> {
                Session s = session();
                s.reply = Reply.parse("{\"action\":\"reply\",\"uncertain\":true,\"quotes\":[\"你好\"],\"candidates\":[\"Synthetic 测试复制\"]}", "你好");
                s.notifyChanged();
                View copy = find(activity.getWindow().getDecorView(), "复制候选 1"); assertNotNull(copy);
                copy.performClick();
                android.content.ClipboardManager cm = activity.getSystemService(android.content.ClipboardManager.class);
                assertNotNull(cm.getPrimaryClip());
                assertEquals("Synthetic 测试复制", cm.getPrimaryClip().getItemAt(0).getText().toString());
                assertTrue(s.status.contains("未自动发送"));
            });
        }
    }
    private static final String API_ENTRY = "API 接入 · 服务商 / 模型 / 密钥";
    private static final String KEY_FIELD = "新的运行时 API key（留空保留；不显示旧值）";
    private void openApi() {
        onView(withText(API_ENTRY)).perform(scrollTo(), click());
    }
    private void saveApi() {
        onView(withId(android.R.id.button1)).inRoot(isDialog()).perform(click());
    }
    @Test public void apiUiSyntheticKeyConsentBlankRetentionAndDeletion() throws Exception {
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            openApi();
            onView(withText(ApiConfiguration.PRIVACY)).inRoot(isDialog()).check(matches(withText(ApiConfiguration.PRIVACY)));
            onView(withContentDescription(KEY_FIELD)).inRoot(isDialog())
                    .perform(scrollTo(), replaceText("synthetic-ui-only-key"), closeSoftKeyboard());
            saveApi();
            assertFalse(new SettingsStore(context).hasKey());
            onView(withText(ApiConfiguration.ACK)).inRoot(isDialog()).perform(scrollTo(), click());
            saveApi();
            assertEquals("synthetic-ui-only-key", new SettingsStore(context).key());
            openApi();
            onView(withContentDescription(KEY_FIELD)).inRoot(isDialog()).check(matches(withText("")));
            onView(withText(ApiConfiguration.ACK)).inRoot(isDialog())
                    .check(matches(org.hamcrest.Matchers.not(androidx.test.espresso.matcher.ViewMatchers.isChecked())));
            saveApi(); // No API change: blank keeps the old key without demanding fresh consent.
            assertEquals("synthetic-ui-only-key", new SettingsStore(context).key());
            openApi();
            onView(withText("删除本地密钥（不等于服务商吊销）")).inRoot(isDialog()).perform(scrollTo(), click());
            saveApi(); // Deletion alone does not require consent to send anything.
            assertFalse(new SettingsStore(context).hasKey());
            assertFalse(context.getSharedPreferences("settings", Context.MODE_PRIVATE).contains("iv"));
            assertFalse(context.getSharedPreferences("settings", Context.MODE_PRIVATE).contains("ciphertext"));
            assertTrue(session().status.contains("不等于服务商吊销"));
            assertFalse(session().research.export().contains("synthetic-ui-only-key"));
        }
    }
    @Test public void apiUiDestinationChangeClearsTypedAndSavedKey() throws Exception {
        new SettingsStore(context).save(SettingsStore.DEFAULT_ENDPOINT, "gpt-6-astra", "synthetic-old", false, true);
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            openApi();
            onView(withContentDescription(KEY_FIELD)).inRoot(isDialog())
                    .perform(scrollTo(), replaceText("synthetic-typed-for-old"), closeSoftKeyboard());
            onView(withContentDescription("服务商 HTTPS 地址（完整 endpoint）")).inRoot(isDialog())
                    .perform(scrollTo(), replaceText("https://example.invalid/new/chat/completions"), closeSoftKeyboard());
            onView(withContentDescription(KEY_FIELD)).inRoot(isDialog()).check(matches(withText("")));
            saveApi(); // Rejected before any storage change.
            assertEquals(SettingsStore.DEFAULT_ENDPOINT, new SettingsStore(context).endpoint());
            assertEquals("synthetic-old", new SettingsStore(context).key());
            onView(withText(ApiConfiguration.ACK)).inRoot(isDialog()).perform(scrollTo(), click());
            saveApi();
            assertEquals("https://example.invalid/new/chat/completions", new SettingsStore(context).endpoint());
            assertFalse(new SettingsStore(context).hasKey());
            assertFalse(session().automatic);
            assertFalse(session().gate.busy());
        }
    }
    @Test public void apiUiCancelDoesNotPersistSyntheticKeyAndStoreEnforcesConsent() throws Exception {
        SettingsStore store = new SettingsStore(context);
        try {
            store.save(SettingsStore.DEFAULT_ENDPOINT, "synthetic-changed", "synthetic-key", false, false);
            fail("store must enforce consent too");
        } catch (IllegalArgumentException expected) { }
        assertFalse(store.hasKey()); assertEquals("gpt-6-astra", store.model());
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            openApi();
            onView(withContentDescription(KEY_FIELD)).inRoot(isDialog())
                    .perform(scrollTo(), replaceText("synthetic-cancelled"), closeSoftKeyboard());
            onView(withId(android.R.id.button2)).inRoot(isDialog()).perform(click());
            assertFalse(store.hasKey());
            openApi();
            onView(withContentDescription(KEY_FIELD)).inRoot(isDialog()).check(matches(withText("")));
            onView(withId(android.R.id.button2)).inRoot(isDialog()).perform(click());
        }
    }
    @Test public void manualConditionBlocksModelEvenWithFakeConfiguredKey() throws Exception {
        new SettingsStore(context).save("https://example.invalid/v1/chat/completions", "synthetic", "fake-offline-key", false, true);
        main(() -> {
            Session s = session(); s.changeCondition("A"); s.edit("Synthetic 你好"); s.generate(false);
            assertFalse(s.gate.busy()); assertTrue(s.status.contains("禁止模型请求"));
        });
    }
    @Test public void bundledChineseOcrRecognizesSyntheticCanvas() throws Exception {
        Bitmap bitmap = Bitmap.createBitmap(900, 300, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bitmap); canvas.drawColor(Color.WHITE);
        Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG); paint.setColor(Color.BLACK); paint.setTextSize(70);
        canvas.drawText("你好，明天一起吃饭", 35, 130, paint);
        TextRecognizer recognizer = TextRecognition.getClient(new ChineseTextRecognizerOptions.Builder().build());
        try {
            String text = Tasks.await(recognizer.process(InputImage.fromBitmap(bitmap, 0)), 30, TimeUnit.SECONDS).getText();
            assertTrue("Bundled synthetic Chinese OCR must recognize Chinese", text.contains("你好") && text.contains("明天"));
        } finally { recognizer.close(); bitmap.recycle(); }
    }
    private void waitFor(java.util.function.BooleanSupplier predicate, long timeout) {
        long end = SystemClock.elapsedRealtime() + timeout;
        while (SystemClock.elapsedRealtime() < end) {
            AtomicBoolean result = new AtomicBoolean(); main(() -> result.set(predicate.getAsBoolean()));
            if (result.get()) return;
            SystemClock.sleep(250);
        }
        fail("Timed out waiting for synthetic capture state\n" + diagnostics("state-timeout"));
    }
    private void duringFreshFrameWait(Runnable action) {
        duringFreshFrameWait("fresh-frame", () -> true, action);
    }
    private void duringFreshFrameWait(String stage, java.util.function.BooleanSupplier ready, Runnable action) {
        long until = SystemClock.elapsedRealtime() + 10000;
        String[] beforeAction = {""}, lastRejected = {"no fresh-frame wait observed"};
        while (SystemClock.elapsedRealtime() < until) {
            AtomicBoolean ran = new AtomicBoolean();
            main(() -> {
                if (session().capture != null && session().capture.waitingForFreshFrame()) {
                    if (!ready.getAsBoolean()) {
                        lastRejected[0] = captureState();
                        return;
                    }
                    // Check and act in one callback: no OCR completion may run between them.
                    beforeAction[0] = captureState();
                    action.run(); ran.set(true);
                }
            });
            if (ran.get()) {
                emitDiagnostic(testName.getMethodName() + "-" + stage + "-before-action", beforeAction[0]);
                return;
            }
            SystemClock.sleep(10);
        }
        fail("Never entered fresh-frame wait with required precondition: " + stage
                + "\nLast rejected state: " + lastRejected[0] + "\n" + diagnostics(stage + "-wait-timeout"));
    }
    @Test public void controlsPreserveCorrectionAndTrialUntilReturnedScreenActuallyChanges() {
        main(() -> {
            Session s = session(); s.capturing = true;
            try {
                s.ocr("原始 OCR 你好"); s.ocr("原始 OCR 你好");
                s.research.start(true, s.now()); s.research.begin("SYN-0001", s.now());
                s.suspendForControls("synthetic control entry"); s.uiVisible = true;
                assertEquals("原始 OCR 你好", s.text); assertTrue(s.research.trial);
                s.edit("人工纠正：你好"); s.preferences("保留目标", "保留语气");
                s.uiVisible = false; s.suspendForControls("synthetic control return");
                s.generate(false); assertFalse(s.gate.busy()); assertTrue(s.revalidating);
                s.ocr("原始 OCR 你好"); assertTrue(s.revalidating);
                assertEquals("人工纠正：你好", s.text); assertTrue(s.research.trial);
                s.ocr("原始 OCR 你好"); assertFalse(s.revalidating);
                assertEquals("人工纠正：你好", s.text); assertEquals("保留目标", s.goal);
                assertTrue(s.research.trial);
                s.suspendForControls("synthetic second return"); s.ocr("另一聊天");
                assertFalse(s.research.trial); assertEquals("", s.text);
            } finally { s.capturing = false; s.uiVisible = false; s.research.stop(s.now()); s.stop(); }
        });
    }
    @Test public void clearingOcrSurvivesReturnAndDoesNotRegenerate() {
        main(() -> {
            Session s = session();
            s.capturing = true;
            try {
                s.ocr("原文"); s.ocr("原文");
                assertEquals("原文", s.text);
                s.suspendForControls("synthetic entry");
                s.automatic = true;
                s.edit("  ");
                assertFalse(s.automatic);
                // Even if the user re-enables automation, do not restore the cleared text.
                s.automatic = true;
                s.suspendForControls("synthetic return");
                s.ocr("原文"); s.ocr("原文"); s.ocr("原文");
                assertEquals("", s.text);
                assertFalse(s.status.contains("未配置运行时密钥"));
                assertFalse(s.gate.busy());
                s.automatic = false;
                s.ocr("新画面"); s.ocr("新画面");
                assertEquals("新画面", s.text);
            } finally { s.capturing = false; s.stop(); }
        });
    }
    @Test public void incomingBurstWaitsForBusyRequestThenDrainsOnlyLatestText() throws Exception {
        Session s = new Session(context);
        main(() -> {
            s.capturing = true;
            s.ocr("第一条"); s.ocr("第一条");
            long id = s.gate.begin(s.now() - 6000, "C", false, false);
            assertTrue(id > 0);
            s.automatic = true;
            for (String frame : new String[]{"第一条\n第二条", "第一条\n第二条\n第三条"}) {
                s.ocr(frame);
                assertTrue(s.gate.busy());
                assertNull(s.reply);
                s.ocr(frame);
                assertTrue(s.hasQueuedGeneration());
            }
            assertEquals("第一条\n第二条\n第三条", s.text);
            assertTrue(s.gate.finish(id, s.now()));
        });
        // Missing test credentials make the one deferred attempt visible without any network.
        waitFor(() -> !s.hasQueuedGeneration(), 5000);
        main(() -> {
            assertFalse(s.hasQueuedGeneration());
            assertTrue(s.status.contains("未配置运行时密钥"));
            s.status("无重复");
            s.ocr("第一条\n第二条\n第三条");
            assertEquals("无重复", s.status);
            s.stop();
        });
    }

    @Test public void manualGenerationDoesNotAuthorizeFutureMessages() {
        main(() -> {
            Session s = new Session(context);
            s.capturing = true;
            s.ocr("第一条"); s.ocr("第一条");
            s.gate.begin(s.now(), "C", false, false);
            s.ocr("第一条\n改到明天"); s.ocr("第一条\n改到明天");
            assertTrue(s.gate.busy());
            assertFalse(s.hasQueuedGeneration());
            s.generate(false);
            assertTrue(s.hasQueuedGeneration());
            s.invalidate();
            assertFalse(s.hasQueuedGeneration());
            s.stop();
        });
    }

    @Test public void switchingChatsCancelsDeferredGeneration() {
        main(() -> {
            Session s = new Session(context);
            s.capturing = true;
            s.ocr("你好"); s.ocr("你好");
            s.gate.begin(s.now(), "C", false, false);
            s.automatic = true;
            s.ocr("你好\n在吗"); s.ocr("你好\n在吗");
            assertTrue(s.hasQueuedGeneration());
            s.switchChat();
            assertFalse(s.hasQueuedGeneration());
            assertFalse(s.gate.busy());
            assertTrue(s.text.isEmpty());
            s.stop();
        });
    }

    @Test public void groupEditorClearsMemberWhenSwitchingChats() {
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            main(() -> session().edit("小林：@小禾 车票拿到了吗？"));
            onView(withText("编辑 / 群聊助手")).perform(scrollTo(), click());
            onView(withContentDescription("我的群昵称（可选，不含 @）")).inRoot(isDialog())
                    .perform(scrollTo(), replaceText("小禾"), closeSoftKeyboard());
            onView(withContentDescription("回复对象（留空智能识别）")).inRoot(isDialog())
                    .perform(scrollTo(), replaceText("小林"), closeSoftKeyboard());
            onView(withText("使用此文本")).inRoot(isDialog()).perform(click());
            main(() -> {
                Session s = session();
                assertEquals("小禾", s.groupAlias);
                assertEquals("小林", s.groupTarget);
                s.switchChat();
                assertEquals("", s.groupAlias);
                assertEquals("", s.groupTarget);
                assertEquals("", s.text);
            });
        }
    }
    @Test public void staleEditDialogCannotRestoreTextAfterStop() {
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            main(() -> session().edit("Synthetic 已过期"));
            onView(withText("编辑 / 群聊助手")).perform(scrollTo(), click());
            onView(withText("使用此文本")).inRoot(isDialog()).check(matches(withText("使用此文本")));
            main(() -> session().stop());
            onView(withText("使用此文本")).inRoot(isDialog()).perform(click());
            main(() -> {
                assertEquals("", session().text);
                assertNull(session().reply);
                assertFalse(session().gate.busy());
            });
            onView(withText("编辑 / 群聊助手")).perform(scrollTo(), click());
            onView(withContentDescription("聊天文本（最多12000字）")).inRoot(isDialog())
                    .perform(replaceText("synthetic-new"), closeSoftKeyboard());
            onView(withText("使用此文本")).inRoot(isDialog()).perform(click());
            main(() -> assertEquals("synthetic-new", session().text));
        }
    }
    @Test public void rejectingSystemProjectionDoesNotStartService() throws Exception {
        UiDevice device = UiDevice.getInstance(instrumentation);
        Intent intent = new Intent().setClassName(context, "org.jevchat.mobile.SyntheticCaptureActivity").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try (ActivityScenario<Activity> scenario = ActivityScenario.launch(intent)) {
            java.util.concurrent.atomic.AtomicReference<SyntheticCaptureActivity> target = new java.util.concurrent.atomic.AtomicReference<>();
            scenario.onActivity(activity -> target.set((SyntheticCaptureActivity) activity));
            UiObject2 begin = device.wait(Until.findObject(By.text("Synthetic · 系统录屏授权")), 5000);
            assertNotNull(begin); begin.click();
            // Actual CI shows MediaProjectionPermissionActivity and button1, not button2.
            UiObject2 permission = device.wait(Until.findObject(By.pkg("com.android.systemui").res("android", "button1")), 5000);
            diagnostics("system-permission-before-back");
            assertNotNull("Must be the real SystemUI permission dialog before pressing Back", permission);
            assertEquals("com.android.systemui", device.getCurrentPackageName());
            // UIAutomator may return false after its accessibility-event timeout even when
            // Back closed SystemUI. The Activity result below is the authoritative outcome.
            device.pressBack();
            waitFor(() -> target.get().permissionResultReceived, 5000);
            main(() -> assertEquals(Activity.RESULT_CANCELED, target.get().permissionResult));
            main(() -> { assertFalse(session().capturing); assertNull(session().capture); });
            diagnostics("system-permission-canceled-callback-verified");
        }
        try (ActivityScenario<MainActivity> scenario = ActivityScenario.launch(MainActivity.class)) {
            scenario.onActivity(activity -> assertNotNull(find(activity.getWindow().getDecorView(), "编辑 / 群聊助手")));
        }
    }
    @Test public void realSystemProjectionPermissionStaticFramesRotationAndStop() throws Exception {
        shell("cmd appops set " + context.getPackageName() + " SYSTEM_ALERT_WINDOW allow");
        UiDevice device = UiDevice.getInstance(instrumentation);
        // 共享仍全屏，OCR 区域裁掉动态系统栏，避免分钟变化使“静态画面”失效。
        // SyntheticCaptureActivity 中文基线为画布 y=220/320；CI 竖/横屏均位于此区域内。
        main(() -> {
            session().top = 12;
            session().bottom = 82;
            session().edit("Synthetic：录屏前的手工文本");
        });
        Intent intent = new Intent().setClassName(context, "org.jevchat.mobile.SyntheticCaptureActivity").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try (ActivityScenario<Activity> scenario = ActivityScenario.launch(intent)) {
            UiObject2 begin = device.wait(Until.findObject(By.text("Synthetic · 系统录屏授权")), 5000);
            assertNotNull(begin); begin.click();
            // Android 34 AOSP: explicit UI approval, never bypassed with appops/project grant.
            UiObject2 mode = device.wait(Until.findObject(By.res("com.android.systemui", "screen_share_mode_spinner")), 1500);
            if (mode != null) {
                mode.click();
                UiObject2 entire = device.wait(Until.findObject(By.textContains("Entire screen")), 3000);
                if (entire == null) entire = device.wait(Until.findObject(By.textContains("entire screen")), 1500);
                assertNotNull("Select full screen explicitly for synthetic smoke", entire); entire.click();
            }
            UiObject2 approve = device.wait(Until.findObject(By.res("android", "button1")), 5000);
            assertNotNull("System MediaProjection consent must be present", approve); approve.click();
            waitFor(() -> session().capturing, 10000);
            waitFor(() -> session().text.contains("你好") && session().text.contains("明天"), 30000);
            diagnostics("first-stable-ocr");
            main(() -> assertFalse(session().text.contains("生成 / 手动重试")));
            // A repeated visible=true during the detached wait must not cancel the frame.
            duringFreshFrameWait(() -> {
                CaptureService capture = session().capture;
                capture.sharedVisibilityChanged(true);
                assertTrue("Repeated visibility must preserve the fresh-frame wait", capture.waitingForFreshFrame());
            });
            // Reproduce the worst callback order during the 250ms detached-surface wait.
            // Visibility injection is a state regression, NOT a claimed single-App UI test.
            // The earlier waitFor/visibility check does not pin OCR text. A later OCR
            // variation can invalidate it before entry, even with system bars cropped out.
            java.util.concurrent.atomic.AtomicReference<String> entryText = new java.util.concurrent.atomic.AtomicReference<>();
            duringFreshFrameWait("controls-entry-stable-text", () -> {
                Session s = session();
                return s.capturing && !s.paused && !s.uiVisible && !s.revalidating && !s.stable.changed
                        && s.text.contains("你好") && s.text.contains("明天");
            }, () -> {
                Session s = session();
                entryText.set(s.text);
                assertFalse("Stable entry text must exclude the overlay", s.text.contains("生成 / 手动重试"));
                s.research.start(true, s.now());
                s.research.begin("SYN-0001", s.now());
                s.capture.sharedVisibilityChanged(false);
                assertEquals("Visibility suspension must preserve entry text; " + captureState(), entryText.get(), s.text);
                assertTrue("Visibility suspension must preserve trial; " + captureState(), s.research.trial);
                context.startActivity(new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            });
            waitFor(() -> session().uiVisible, 5000);
            main(() -> {
                assertTrue("Controls must retain stable text; " + captureState(), session().text.contains("你好"));
                assertEquals("Controls must retain all entry text; " + captureState(), entryText.get(), session().text);
                assertTrue("Controls must retain trial; " + captureState(), session().research.trial);
                session().edit("Synthetic 人工纠正保留"); session().preferences("纠正目标", "纠正语气");
            });
            device.pressBack(); waitFor(() -> !session().uiVisible, 5000);
            main(() -> session().capture.sharedVisibilityChanged(true));
            waitFor(() -> !session().revalidating, 30000);
            main(() -> {
                assertEquals("Synthetic 人工纠正保留", session().text);
                assertEquals("纠正目标", session().goal); assertTrue(session().research.trial);
                assertEquals("纠正语气", session().tone);
                session().research.end(Research.Outcome.success, session().now());
            });
            // A visibility cancellation must recover even with no Activity or OCR callback
            // left to schedule a tick. Keep this within the context-loss transition window.
            duringFreshFrameWait(() -> {
                CaptureService capture = session().capture;
                capture.sharedVisibilityChanged(false);
                session().main.postDelayed(() -> capture.sharedVisibilityChanged(true), 100);
            });
            waitFor(() -> !session().revalidating, 30000);
            main(() -> assertEquals("Synthetic 人工纠正保留", session().text));
            device.unfreezeRotation();
            java.util.concurrent.atomic.AtomicReference<Activity> screen = new java.util.concurrent.atomic.AtomicReference<>();
            scenario.onActivity(screen::set);
            duringFreshFrameWait(() -> screen.get().setRequestedOrientation(android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE));
            SystemClock.sleep(2000);
            waitFor(() -> session().capturing && session().text.contains("你好"), 30000);
            main(() -> { session().capture.pause(true); assertTrue(session().text.isEmpty()); assertNull(session().reply); });
            main(() -> session().capture.pause(false));
            waitFor(() -> session().text.contains("你好"), 30000);
            // Same service STOP action used by the foreground notification.
            context.startService(new Intent(context, CaptureService.class).setAction(CaptureService.STOP));
            waitFor(() -> !session().capturing && session().capture == null && session().text.isEmpty(), 5000);
            main(() -> assertNull(session().reply));
        }
    }
}
