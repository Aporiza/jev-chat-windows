package org.jevchat.mobile;

import android.app.KeyguardManager;
import android.app.AppOpsManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.ServiceInfo;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.IBinder;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.WindowManager;
import com.google.mlkit.vision.common.InputImage;
import com.google.mlkit.vision.text.TextRecognition;
import com.google.mlkit.vision.text.TextRecognizer;
import com.google.mlkit.vision.text.chinese.ChineseTextRecognizerOptions;
import java.nio.ByteBuffer;

public final class CaptureService extends Service {
    public static final String STOP = "org.jevchat.mobile.STOP";
    private Session s;
    private MediaProjection projection;
    private VirtualDisplay display;
    private ImageReader reader;
    private TextRecognizer recognizer;
    private Overlay overlay;
    private AppOpsManager appOps;
    private boolean closed, registered, waiting, armed, ocrBusy;
    private final CaptureVisibility visibility = new CaptureVisibility();
    private int width, height, epoch;
    private long lastTimestamp, barrierTimestamp, sampleStarted, sampleSequence;
    // Counts only, kept in memory; production never logs frames, text or pixel values.
    private long samples, frameCallbacks, frames, staleFrames, unarmedFrames, pixelErrors,
            frameTimeouts, cancellations, visibilityEvents, visibilityDuplicates,
            ocrStarts, ocrSuccesses, ocrFailures, ocrObsolete, ocrEmpty, ocrSubmitted;
    private Bitmap inFlight;
    private final Runnable tick = this::sample;
    private final Runnable visibilityCheck = this::checkContextLoss;
    private final Runnable frameTimeout = () -> {
        if (waiting) {
            frameTimeouts++;
            cancelFrame();
            s.unsafeFrame("没有新鲜录屏帧；不会复用截图。检查共享应用是否可见或恢复屏幕"); schedule();
        }
    };
    private final Runnable ocrTimeout = () -> {
        if (ocrBusy) stopCapture("本地 OCR 超时，已结束会话；请重新授权重试");
    };
    private final AppOpsManager.OnOpChangedListener permissionChanged = (op, packageName) -> {
        if (s != null) s.main.post(() -> {
            if (!closed && !Settings.canDrawOverlays(this)) stopCapture("悬浮窗权限已撤销，录屏与请求已停止");
        });
    };
    private final BroadcastReceiver screen = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) { stopCapture("设备锁屏/熄屏，已释放录屏和旧请求"); }
    };
    private final MediaProjection.Callback callback = new MediaProjection.Callback() {
        @Override public void onStop() { stopCapture("系统已撤销录屏，会话结束，请重新授权"); }
        @Override public void onCapturedContentResize(int w, int h) {
            if (!closed && display != null) resize(w, h);
        }
        @Override public void onCapturedContentVisibilityChanged(boolean isVisible) {
            sharedVisibilityChanged(isVisible);
        }
    };
    @Override public void onCreate() { super.onCreate(); s = ((JevApp) getApplication()).session; }
    @Override public IBinder onBind(Intent intent) { return null; }
    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null || STOP.equals(intent.getAction())) { stopCapture("已从通知停止录屏"); return START_NOT_STICKY; }
        if (projection != null || closed) return START_NOT_STICKY;
        try {
            NotificationManager nm = getSystemService(NotificationManager.class);
            nm.createNotificationChannel(new NotificationChannel("capture", "录屏与本地识别", NotificationManager.IMPORTANCE_LOW));
            PendingIntent stop = PendingIntent.getService(this, 1, new Intent(this, CaptureService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            PendingIntent open = PendingIntent.getActivity(this, 2, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            Notification notification = new Notification.Builder(this, "capture")
                    .setSmallIcon(android.R.drawable.ic_menu_view).setContentTitle("Jev 正在录屏 / 本地 OCR")
                    .setContentText("可在悬浮窗暂停，或点停止立即释放录屏").setContentIntent(open).setOngoing(true)
                    .addAction(new Notification.Action.Builder(null, "停止", stop).build()).build();
            if (Build.VERSION.SDK_INT >= 29) startForeground(11, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
            else startForeground(11, notification);
            if (!Settings.canDrawOverlays(this)) throw new IllegalStateException();
            Intent permission;
            if (Build.VERSION.SDK_INT >= 33) permission = intent.getParcelableExtra("permission", Intent.class);
            else permission = intent.getParcelableExtra("permission");
            if (permission == null) throw new IllegalStateException();
            projection = getSystemService(MediaProjectionManager.class).getMediaProjection(intent.getIntExtra("result", 0), permission);
            if (projection == null) throw new IllegalStateException();
            projection.registerCallback(callback, s.main);
            recognizer = TextRecognition.getClient(new ChineseTextRecognizerOptions.Builder().build());
            int[] size = screenSize(); allocate(size[0], size[1]);
            // Exactly one createVirtualDisplay for this authorization token.
            display = projection.createVirtualDisplay("Jev local OCR", width, height, getResources().getConfiguration().densityDpi,
                    DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, reader.getSurface(), null, s.main);
            overlay = new Overlay(this, s);
            appOps = getSystemService(AppOpsManager.class);
            appOps.startWatchingMode(AppOpsManager.OPSTR_SYSTEM_ALERT_WINDOW, getPackageName(), permissionChanged);
            IntentFilter filter = new IntentFilter(Intent.ACTION_SCREEN_OFF);
            if (Build.VERSION.SDK_INT >= 33) registerReceiver(screen, filter, Context.RECEIVER_NOT_EXPORTED);
            else registerReceiver(screen, filter);
            registered = true; s.capture = this; s.capturing = true; s.paused = false;
            if (s.uiVisible) visibility.controlsStarted();
            s.stable.reset(); s.status("录屏已启动，请打开获授权微信；每约两秒本地识别，说话人不确定");
            schedule();
        } catch (RuntimeException e) { stopCapture("录屏启动失败或权限不足；可使用手工文本，并重新授权"); }
        return START_NOT_STICKY;
    }
    private int[] screenSize() {
        WindowManager wm = getSystemService(WindowManager.class);
        if (Build.VERSION.SDK_INT >= 30) {
            Rect r = wm.getMaximumWindowMetrics().getBounds(); return new int[]{r.width(), r.height()};
        }
        DisplayMetrics m = new DisplayMetrics(); wm.getDefaultDisplay().getRealMetrics(m); return new int[]{m.widthPixels, m.heightPixels};
    }
    private void allocate(int w, int h) {
        float scale = Math.min(1f, 1280f / Math.max(w, h));
        width = Math.max(2, Math.round(w * scale)); height = Math.max(2, Math.round(h * scale));
        reader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 3);
        reader.setOnImageAvailableListener(this::image, s.main);
    }
    private void resize(int w, int h) {
        if (w < 2 || h < 2) return;
        float scale = Math.min(1f, 1280f / Math.max(w, h));
        if (Math.round(w * scale) == width && Math.round(h * scale) == height) return;
        epoch++; cancelFrame();
        if (closed) return;
        s.unsafeFrame("共享画面尺寸变化，正在重新同步识别区域");
        ImageReader old = reader;
        try {
            display.setSurface(null); allocate(w, h);
            display.resize(width, height, getResources().getConfiguration().densityDpi); display.setSurface(reader.getSurface());
            lastTimestamp = 0;
        } catch (RuntimeException e) { stopCapture("调整共享画面失败，已安全停止；请重新授权"); }
        finally { if (old != null && old != reader) old.close(); }
    }
    @Override public void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        if (Build.VERSION.SDK_INT < 34 && display != null && !closed) {
            int[] size = screenSize(); resize(size[0], size[1]);
        }
    }
    private void schedule() {
        s.main.removeCallbacks(tick);
        if (!closed) s.main.postDelayed(tick, Math.max(200, 2000 - (SystemClock.elapsedRealtime() - sampleStarted)));
    }
    private void sample() {
        if (closed) return;
        checkContextLoss();
        sampleStarted = SystemClock.elapsedRealtime();
        if (!Settings.canDrawOverlays(this) || getSystemService(KeyguardManager.class).isKeyguardLocked()) {
            stopCapture("悬浮窗权限被撤销或设备锁定，已停止"); return;
        }
        if (s.paused || s.uiVisible || !visibility.canSample(s.now()) || ocrBusy || waiting) { schedule(); return; }
        waiting = true; armed = false; overlay.hidden(true);
        samples++;
        final long thisSample = ++sampleSequence;
        try { display.setSurface(null); }
        catch (RuntimeException e) { stopCapture("录屏表面失效，请重新授权"); return; }
        // Detach, let the compositor hide our window, drain, then attach the SAME display.
        // Reattachment requests a fresh composition even when the captured chat is static.
        // Timestamps are compared only within this producer, not against another clock.
        s.main.postDelayed(() -> {
            if (closed || !waiting || thisSample != sampleSequence) return;
            try (Image stale = reader.acquireLatestImage()) {
                if (stale != null) lastTimestamp = Math.max(lastTimestamp, stale.getTimestamp());
            } catch (RuntimeException e) { stopCapture("录屏帧已失效，请重新授权"); return; }
            barrierTimestamp = lastTimestamp; armed = true;
            try { display.setSurface(reader.getSurface()); }
            catch (RuntimeException e) { stopCapture("录屏表面恢复失败，请重新授权"); }
        }, 250);
        s.main.postDelayed(frameTimeout, 1500);
    }
    private void image(ImageReader source) {
        frameCallbacks++;
        if (closed || source != reader) return;
        Bitmap bitmap = null;
        try (Image frame = source.acquireLatestImage()) {
            if (frame == null) return;
            frames++;
            long timestamp = frame.getTimestamp();
            if (!waiting || !armed) {
                unarmedFrames++;
                lastTimestamp = Math.max(timestamp, lastTimestamp); return;
            }
            if (timestamp <= barrierTimestamp || timestamp <= lastTimestamp) {
                staleFrames++;
                lastTimestamp = Math.max(timestamp, lastTimestamp); return;
            }
            lastTimestamp = timestamp;
            if (s.paused || s.uiVisible || !visibility.canSample(s.now())) { cancelFrame(); return; }
            bitmap = crop(frame);
        } catch (RuntimeException e) {
            pixelErrors++;
            cancelFrame(); s.unsafeFrame("录屏像素转换失败，下一帧重试"); schedule(); return;
        }
        if (bitmap == null) return;
        waiting = false; armed = false; s.main.removeCallbacks(frameTimeout); showOverlay();
        if (s.previewWanted) s.setPreview(bitmap.copy(Bitmap.Config.ARGB_8888, false));
        ocrBusy = true; inFlight = bitmap;
        final Bitmap owned = bitmap; final int capturedEpoch = epoch;
        s.main.postDelayed(ocrTimeout, 15000);
        try {
            ocrStarts++;
            recognizer.process(InputImage.fromBitmap(bitmap, 0)).addOnCompleteListener(task -> {
                if (task.isSuccessful()) ocrSuccesses++; else ocrFailures++;
                s.main.removeCallbacks(ocrTimeout); ocrBusy = false;
                if (inFlight == owned) inFlight = null;
                if (!owned.isRecycled()) owned.recycle();
                if (closed) return;
                if (capturedEpoch == epoch && !s.paused && !s.uiVisible && visibility.canSample(s.now())) {
                    if (task.isSuccessful()) {
                        ocrSubmitted++;
                        if (task.getResult().getText().trim().isEmpty()) ocrEmpty++;
                        s.ocr(task.getResult().getText());
                    }
                    else s.unsafeFrame("本地中文 OCR 失败，下一帧重试；未发送图像");
                } else ocrObsolete++;
                schedule();
            });
        } catch (RuntimeException e) {
            ocrBusy = false; inFlight = null; owned.recycle();
            stopCapture("本地 OCR 无法启动，已结束录屏");
        }
    }
    private Bitmap crop(Image image) {
        Image.Plane plane = image.getPlanes()[0]; ByteBuffer bytes = plane.getBuffer();
        int pixel = plane.getPixelStride(), row = plane.getRowStride();
        int x = image.getWidth() * s.left / 100, y = image.getHeight() * s.top / 100;
        int w = Math.max(1, image.getWidth() * s.right / 100 - x);
        int h = Math.max(1, image.getHeight() * s.bottom / 100 - y);
        int[] colors = PixelFrame.crop(bytes, pixel, row, x, y, w, h);
        return Bitmap.createBitmap(colors, w, h, Bitmap.Config.ARGB_8888);
    }
    private void showOverlay() {
        if (overlay != null) overlay.hidden(s.uiVisible || visibility.controlsActive(s.now()));
    }
    private void cancelFrame() {
        if (waiting) cancellations++;
        sampleSequence++; waiting = false; armed = false; s.main.removeCallbacks(frameTimeout);
        if (!closed && display != null && reader != null) {
            try { display.setSurface(reader.getSurface()); }
            catch (RuntimeException e) { stopCapture("共享表面已失效，请重新授权"); }
        }
        // Cancellation must itself own recovery: the old attach runnable and frame timeout
        // are now invalid, and there may be NO OCR completion left to schedule another tick.
        if (!closed) { showOverlay(); schedule(); }
    }
    public void prepareOwnUi() {
        if (closed) return;
        visibility.openingControls(s.now()); suspendControls();
        s.main.removeCallbacks(visibilityCheck);
        s.main.postDelayed(visibilityCheck, CaptureVisibility.TRANSITION_MS);
    }
    public void ownUiOpened() {
        if (closed) return;
        visibility.controlsStarted(); s.main.removeCallbacks(visibilityCheck); suspendControls();
    }
    private void suspendControls() {
        epoch++; cancelFrame();
        s.suspendForControls("控制界面：暂停采样并废弃候选，保留原文、纠正与试次；返回后重新核验两帧");
    }
    public void ownUiClosed() {
        if (closed) return;
        visibility.controlsStopped(s.now()); epoch++; cancelFrame();
        s.suspendForControls("已离开控制界面；等待共享画面重新可见并核验两帧，核验前不生成/复制");
        s.main.removeCallbacks(visibilityCheck);
        s.main.postDelayed(visibilityCheck, CaptureVisibility.TRANSITION_MS);
    }
    // Same entry used by the system callback and deterministic callback-order device tests.
    void sharedVisibilityChanged(boolean isVisible) {
        if (closed) return;
        visibilityEvents++;
        // Reattaching the same display restarts system content recording. A repeated
        // visible=true is NOT a context transition and must not disarm its fresh frame.
        if (!visibility.sharedVisibility(isVisible, s.now())) { visibilityDuplicates++; return; }
        epoch++; cancelFrame();
        s.main.removeCallbacks(visibilityCheck);
        if (!isVisible) {
            s.suspendForControls("共享画面暂不可见，暂停采样并废弃请求；正在判断是否进入本应用控制界面");
            // The projection callback may precede Activity.onCreate/onStart, including a
            // notification/launcher entry. Never irreversibly erase the trial in that race.
            s.main.postDelayed(visibilityCheck, CaptureVisibility.TRANSITION_MS);
        }
    }
    private void checkContextLoss() {
        if (closed) return;
        if (visibility.contextLost(s.now())) {
            visibility.acknowledgeLoss();
            s.unsafeFrame("共享上下文持续不可见且不在本应用控制界面，文字与试次已失效");
        }
        if (!waiting) showOverlay();
    }
    // Read-only observation for instrumentation; not a permission or capture bypass.
    boolean waitingForFreshFrame() { return waiting; }
    String diagnostics() {
        return "samples=" + samples + " callbacks=" + frameCallbacks + " frames=" + frames
                + " unarmed=" + unarmedFrames + " stale=" + staleFrames + " pixelErrors=" + pixelErrors
                + " frameTimeouts=" + frameTimeouts + " cancels=" + cancellations
                + " visibilityEvents=" + visibilityEvents + " visibilityDuplicates=" + visibilityDuplicates
                + " ocrStarts=" + ocrStarts + " ocrSuccesses=" + ocrSuccesses + " ocrFailures=" + ocrFailures
                + " ocrObsolete=" + ocrObsolete + " ocrEmpty=" + ocrEmpty + " ocrSubmitted=" + ocrSubmitted
                + " waiting=" + waiting + " armed=" + armed + " ocrBusy=" + ocrBusy + " closed=" + closed
                + " canSample=" + visibility.canSample(s.now()) + " size=" + width + "x" + height
                + " lastTimestamp=" + lastTimestamp + " barrierTimestamp=" + barrierTimestamp;
    }
    public void pause(boolean paused) {
        epoch++; cancelFrame(); s.paused = paused; s.unsafeFrame(paused ? "已暂停：不采样、不生成；可一键恢复" : "已恢复，等待两帧新文字");
        s.clearPreview(); schedule();
    }
    public void regionChanged() { epoch++; cancelFrame(); s.unsafeFrame("识别区域已更改，等待新帧"); s.clearPreview(); }
    public void stopCapture(String reason) {
        if (closed) return; closed = true; epoch++;
        s.invalidate(); s.interruptTrial();
        s.main.removeCallbacks(tick); s.main.removeCallbacks(frameTimeout); s.main.removeCallbacks(ocrTimeout);
        s.main.removeCallbacks(visibilityCheck);
        if (registered) { unregisterReceiver(screen); registered = false; }
        if (appOps != null) { appOps.stopWatchingMode(permissionChanged); appOps = null; }
        if (display != null) { display.release(); display = null; }
        if (reader != null) { reader.close(); reader = null; }
        if (recognizer != null) { recognizer.close(); recognizer = null; }
        // ML Kit may still be reading its bitmap; its completion listener owns final recycling.
        if (!ocrBusy && inFlight != null) { inFlight.recycle(); inFlight = null; }
        if (overlay != null) { overlay.close(); overlay = null; }
        if (projection != null) { projection.unregisterCallback(callback); projection.stop(); projection = null; }
        s.capture = null; s.capturing = false; s.paused = false; s.automatic = false;
        s.unsafeFrame(reason); s.clearPreview(); stopForeground(STOP_FOREGROUND_REMOVE); stopSelf();
    }
    @Override public void onDestroy() { stopCapture("录屏服务已结束，旧请求已废弃"); super.onDestroy(); }
    @Override public void onTaskRemoved(Intent rootIntent) { stopCapture("应用任务被移除，录屏已停止"); }
}