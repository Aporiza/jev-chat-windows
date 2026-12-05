package org.jevchat.mobile;

import android.content.Intent;
import android.graphics.PixelFormat;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

final class Overlay implements Session.Listener {
    private final CaptureService service;
    private final Session s;
    private final WindowManager wm;
    private final WindowManager.LayoutParams params;
    private final LinearLayout root, body, candidates;
    private final TextView status, text, evidence;
    private final Button pause;
    private boolean added, expanded = true;
    Overlay(CaptureService service, Session session) {
        this.service = service; s = session;
        wm = service.getSystemService(WindowManager.class);
        root = Ui.column(service); root.setBackgroundColor(0xf5edf7f2);
        params = new WindowManager.LayoutParams(Ui.dp(service, 300), WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_SECURE,
                PixelFormat.TRANSLUCENT);
        params.gravity = Gravity.TOP | Gravity.START; params.x = 8; params.y = Ui.dp(service, 100);
        Button handle = Ui.button(root, "Jev · 拖动 / 点按收起", v -> toggle());
        handle.setOnTouchListener(new View.OnTouchListener() {
            float x, y; int startX, startY; boolean moved;
            @Override public boolean onTouch(View v, MotionEvent event) {
                switch (event.getActionMasked()) {
                    case MotionEvent.ACTION_DOWN:
                        x = event.getRawX(); y = event.getRawY(); startX = params.x; startY = params.y; moved = false; return true;
                    case MotionEvent.ACTION_MOVE:
                        float dx = event.getRawX() - x, dy = event.getRawY() - y;
                        moved |= Math.abs(dx) + Math.abs(dy) > Ui.dp(service, 8);
                        if (moved) {
                            int maxX = Math.max(0, service.getResources().getDisplayMetrics().widthPixels - root.getWidth());
                            int maxY = Math.max(0, service.getResources().getDisplayMetrics().heightPixels - Ui.dp(service, 64));
                            params.x = Math.max(0, Math.min(maxX, startX + (int) dx));
                            params.y = Math.max(0, Math.min(maxY, startY + (int) dy));
                            if (added) wm.updateViewLayout(root, params);
                        }
                        return true;
                    case MotionEvent.ACTION_UP: if (!moved) v.performClick(); return true;
                    default: return true;
                }
            }
        });
        body = Ui.column(service);
        ScrollView scroll = new ScrollView(service); scroll.setFillViewport(false);
        scroll.addView(body); root.addView(scroll, new LinearLayout.LayoutParams(-1, Ui.dp(service, 390)));
        status = Ui.text(body, ""); status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        text = Ui.text(body, "");
        Ui.button(body, "生成 / 手动重试", v -> s.generate(false));
        candidates = Ui.column(service); body.addView(candidates);
        evidence = Ui.text(body, "");
        pause = Ui.button(body, "暂停", v -> service.pause(!s.paused));
        Ui.button(body, "取消生成", v -> { s.invalidate(); s.status("已取消生成；旧结果不会显示"); });
        Ui.button(body, "纠正文字 / 目标 / 设置", v -> {
            service.prepareOwnUi();
            service.startActivity(new Intent(service, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        });
        Ui.button(body, "停止录屏并关闭悬浮窗", v -> s.stop());
        wm.addView(root, params); added = true; hidden(s.uiVisible); s.add(this); changed();
    }
    private void toggle() {
        expanded = !expanded; ((View) body.getParent()).setVisibility(expanded ? View.VISIBLE : View.GONE);
        params.width = Ui.dp(service, expanded ? 300 : 180); wm.updateViewLayout(root, params);
    }
    void hidden(boolean hide) { if (added) root.setVisibility(hide ? View.INVISIBLE : View.VISIBLE); }
    @Override public void changed() {
        status.setText(s.status); text.setText("说话人不确定\n" + s.text);
        pause.setText(s.paused ? "恢复自动采样" : "暂停自动采样");
        candidates.removeAllViews();
        if (s.reply != null) for (int i = 0; i < s.reply.candidates.size(); i++) {
            final int index = i;
            final Reply displayed = s.reply;
            Ui.text(candidates, (i + 1) + ". " + s.reply.candidates.get(i));
            Ui.button(candidates, "复制候选 " + (i + 1), v -> s.copy(index, displayed));
        }
        evidence.setText(s.reply != null && s.research.condition.equals("C")
                ? "动作：" + s.reply.actionLabel() + "；不确定：" + (s.reply.uncertain ? "是" : "模型未标记，不代表正确") + "\n逐字引用：" + s.reply.quotes + "\n" + Reply.LIMIT : "");
    }
    void close() {
        s.remove(this);
        if (added) { added = false; wm.removeView(root); }
    }
}