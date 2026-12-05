package org.jevchat.mobile;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;
import android.view.View;
import android.widget.LinearLayout;

/** Debug only. Synthetic pixels, never an online model demo. Not exported. */
public final class SyntheticCaptureActivity extends Activity {
    public boolean permissionResultReceived;
    public int permissionResult = Integer.MIN_VALUE;
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root = Ui.column(this);
        Ui.button(root, "Synthetic · 系统录屏授权", v -> {
            permissionResultReceived = false; permissionResult = Integer.MIN_VALUE;
            startActivityForResult(getSystemService(MediaProjectionManager.class).createScreenCaptureIntent(), 81);
        });
        root.addView(new View(this) {
            private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
            @Override protected void onDraw(Canvas canvas) {
                super.onDraw(canvas); canvas.drawColor(Color.WHITE);
                paint.setColor(Color.BLACK); paint.setTextSize(42);
                canvas.drawText("Synthetic 离线构造画面", 20, 100, paint);
                canvas.drawText("你好，明天一起吃饭。", 20, 220, paint);
                canvas.drawText("好的，谢谢你的邀请。", 20, 320, paint);
            }
        }, new LinearLayout.LayoutParams(-1, -1));
        setContentView(root);
    }
    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == 81) { permissionResultReceived = true; permissionResult = result; }
        if (request == 81 && result == RESULT_OK && data != null)
            startForegroundService(new Intent(this, CaptureService.class).putExtra("result", result).putExtra("permission", data));
    }
}