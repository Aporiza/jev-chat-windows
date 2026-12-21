package org.jevchat.mobile;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

public final class MainActivity extends Activity implements Session.Listener {
    private static final int CAPTURE = 40, EXPORT = 41, NOTIFICATIONS = 42;
    private Session s;
    private TextView status, transcript, details, studyStatus;
    private LinearLayout candidates;
    private CheckBox auto, preview;
    private ImageView image;
    private boolean rendering;
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        s = ((JevApp) getApplication()).session;
        // Mark control entry before layout work; projection visibility can arrive before onStart.
        if (s.capture != null) s.capture.prepareOwnUi();
        ScrollView scroll = new ScrollView(this);
        LinearLayout root = Ui.column(this); root.setBackgroundColor(0xfff5faf7); scroll.addView(root);
        // target 35 edge-to-edge: keep controls out of system bars and keyboard.
        scroll.setOnApplyWindowInsetsListener((v, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            } else v.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(), insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        setContentView(scroll);
        Ui.text(root, "Jev · 原生 Android 聊天辅助").setTextSize(24);
        Ui.text(root, "自动录屏 → 本地中文 OCR → 核对 → 候选 → 你点击复制。绝不自动填入或发送。截图与聊天只在内存；本应用界面可见时暂不采样，避免反馈。没有密钥也能识别。\n说话人不确定：不把左右气泡伪装为身份判断。");
        status = Ui.text(root, ""); status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        android.widget.Button api = Ui.button(root, "API 接入 · 服务商 / 模型 / 密钥", v -> settingsDialog());
        api.setTextColor(0xffffffff); api.setBackgroundTintList(android.content.res.ColorStateList.valueOf(0xff18794e));
        Ui.button(root, "1 · 授权在其他应用上层显示", v -> overlayPermission());
        Ui.button(root, "2 · 通知权限（Android 13+）", v -> notificationPermission());
        Ui.button(root, "3 · 开始自动录屏 / 系统授权", v -> captureConsent());
        Ui.button(root, "暂停 / 恢复自动采样", v -> {
            if (s.capture != null) s.capture.pause(!s.paused); else s.status("尚未开始录屏；先完成系统授权");
        });
        Ui.button(root, "停止录屏并废弃请求", v -> s.stop());
        Ui.button(root, "切换聊天 / 清空旧上下文", v -> s.switchChat());
        Ui.text(root, "识别内容（两帧稳定后接受；文字变化立即废弃旧候选）");
        transcript = Ui.text(root, ""); transcript.setTextIsSelectable(true);
        Ui.button(root, "编辑 / 群聊助手", v -> editDialog());
        Ui.button(root, "识别区域与内存预览", v -> regionDialog());
        preview = new CheckBox(this); preview.setText("显示最近裁剪帧预览（敏感，仅内存，不导出）"); root.addView(preview);
        image = new ImageView(this); image.setAdjustViewBounds(true); image.setMaxHeight(Ui.dp(this, 320));
        image.setContentDescription("最近一次裁剪识别区域预览；返回微信后更新"); root.addView(image);
        preview.setOnCheckedChangeListener((button, checked) -> {
            s.previewWanted = checked; if (!checked) s.clearPreview();
        });
        Ui.text(root, "生成：显式点击即将当前文字、目标/语气发送到设置中的服务。自动生成需另行确认。可能产生 API 费用。");
        auto = new CheckBox(this); auto.setText("自动生成（需确认向所选服务发送文字）"); root.addView(auto);
        auto.setOnCheckedChangeListener((button, checked) -> {
            if (rendering) return;
            if (!checked) { s.automatic = false; s.invalidate(); s.notifyChanged(); return; }
            auto.setChecked(false);
            new AlertDialog.Builder(this).setTitle("允许自动发送稳定聊天文字？")
                    .setMessage("目标服务：" + s.settings.endpoint() + "\n模型：" + s.settings.model()
                            + "\n仅发送识别文字和目标/语气，不发送截图。连续消息会在本机暂存，前一次请求结束后按最新稳定文字再生成，可能产生额外费用。请确保有权处理聊天。失败不自动循环重试。可随时取消勾选。A 条件始终禁用模型。")
                    .setNegativeButton("不允许", null).setPositiveButton("同意自动发送", (d, w) -> {
                        s.automatic = true; changed();
                    }).show();
        });
        Ui.button(root, "生成候选 / 手动重试", v -> s.generate(false));
        Ui.button(root, "取消生成并清除候选", v -> { s.invalidate(); s.status("已取消；旧响应不会显示"); });
        Ui.button(root, "C · 修改目标 / 语气", v -> preferenceDialog());
        candidates = Ui.column(this); root.addView(candidates);
        details = Ui.text(root, "");
        Ui.text(root, "日常 C 模式先在本机核对意图与事实。点「更像我」才会记住表达偏好，仅当前进程有效。手机无法确认联系人，换聊天请清空。");
        Ui.text(root, "手机研究 · 默认不记录").setTextSize(21);
        Ui.text(root, "A 人工（不调用模型） / B 普通 AI / C 同基础生成 + 证据与纠正。mobile-v1 独立 schema，不是 Windows schema2。仅元数据，日志保存在内存；离开进程前导出。复制不等于成功。任务/条件/画面变化会中断试次。");
        studyStatus = Ui.text(root, "");
        Ui.button(root, "选择 A / B / C 条件", v -> new AlertDialog.Builder(this).setTitle("选择条件（中断当前试次）")
                .setItems(new String[]{"A 人工 · 禁网络", "B 普通 AI · 仅候选", "C 解释与纠正"}, (d, which) -> s.changeCondition(new String[]{"A", "B", "C"}[which])).show());
        Ui.button(root, "同意并开始手机研究会话", v -> studyConsent());
        Ui.button(root, "开始任务试次", v -> trialDialog());
        Ui.button(root, "记录一次手工修改（自报）", v -> {
            if (!s.research.trial) { s.status("请先开始研究试次"); return; }
            s.research.event(Research.Event.manual_edit, s.now()); s.status("已记录一次自报修改；未记录修改内容");
        });
        Ui.button(root, "确认试次结果（不是复制结果）", v -> outcomeDialog());
        Ui.button(root, "结束研究会话", v -> {
            s.invalidate(); s.research.stop(s.now()); s.resetPreferences(); s.automatic = false;
            s.status("研究已结束；请导出内存日志，退出进程会丢失");
        });
        Ui.button(root, "经系统文件选择器导出 JSONL", v -> {
            if (s.research.export().isEmpty()) { s.status("没有研究事件；正常使用默认不记录"); return; }
            Intent export = new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType("application/jsonl").putExtra(Intent.EXTRA_TITLE, "jev-mobile-v1.jsonl");
            startActivityForResult(export, EXPORT);
        });
        Ui.text(root, "限制：共享全屏可能读取其他可见 App；请优先在 Android 14 系统选择器选择单个微信 App。无法自动可靠区分聊天身份；切聊天请点清空。受保护画面不能识别；无绕过。OEM 后台/悬浮窗策略可能影响运行。手机研究尚无真实实验数据，未实现 Windows 任务清单与评估器。");
        s.add(this); changed();
    }
    @Override protected void onStart() {
        super.onStart(); s.uiVisible = true; if (s.capture != null) s.capture.ownUiOpened();
    }
    @Override protected void onStop() {
        s.uiVisible = false;
        if (s.capture != null) s.capture.ownUiClosed();
        super.onStop();
    }
    @Override protected void onDestroy() { s.remove(this); super.onDestroy(); }
    @Override public void changed() {
        if (isFinishing()) return;
        rendering = true;
        status.setText(s.status + "\n悬浮窗：" + (Settings.canDrawOverlays(this) ? "已授权" : "未授权")
                + "；API 密钥：" + (s.settings.hasKey() ? "已加密保存" : "未配置"));
        transcript.setText(s.text.isEmpty() ? "暂无稳定文字；可以使用手工输入" : s.text);
        auto.setChecked(s.automatic); preview.setChecked(s.previewWanted);
        image.setImageBitmap(s.preview); image.setVisibility(s.previewWanted ? View.VISIBLE : View.GONE);
        ReplyControls.render(candidates, s);
        details.setText(s.reply != null && s.research.condition.equals("C") ? "动作：" + s.reply.actionLabel()
                + "\n不确定：" + (s.reply.uncertain ? "是" : "模型未标记（不代表正确）") + "\n逐字证据：" + s.reply.quotes + "\n" + Reply.LIMIT : "");
        studyStatus.setText("条件 " + s.research.condition + "；会话 " + (s.research.active ? "已同意" : "关闭")
                + "；试次 " + (s.research.trial ? "进行中" : "未开始")
                + (s.research.full ? "\n日志容量已满，数据不完整！请导出并结束会话。" : ""));
        rendering = false;
    }
    private void overlayPermission() {
        try { startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName()))); }
        catch (RuntimeException e) { s.status("无法打开权限页，请到系统设置为 Jev 授权悬浮窗"); }
    }
    private void notificationPermission() {
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, NOTIFICATIONS);
        else s.status("当前系统无需额外通知授权，或已授权");
    }
    private void captureConsent() {
        if (s.capturing) { s.status("录屏会话已存在；请使用暂停/恢复，停止后才可重新授权"); return; }
        if (!Settings.canDrawOverlays(this)) { s.status("先点击第 1 步明确授权悬浮窗；拒绝时仍可手工输入"); return; }
        new AlertDialog.Builder(this).setTitle("系统录屏授权与隐私")
                .setMessage((Build.VERSION.SDK_INT >= 34 ? "下一步优先选择“单个应用”，再选微信。每个新会话都需要新的系统授权。\n" : "此系统只能共享全屏，会读取其他可见 App，不是只能读取微信。\n")
                        + "全屏共享时请勿打开敏感内容。可在悬浮窗一键暂停或通知停止。截图不保存；本地 OCR 不上传图像。关闭/锁屏即停止。通知被拒绝时仍可从悬浮窗停止。")
                .setNegativeButton("取消", null).setPositiveButton("继续系统授权", (d, w) -> {
                    try { startActivityForResult(getSystemService(MediaProjectionManager.class).createScreenCaptureIntent(), CAPTURE); }
                    catch (RuntimeException e) { s.status("系统不支持录屏授权；请使用手工文本"); }
                }).show();
    }
    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] grants) {
        super.onRequestPermissionsResult(request, permissions, grants);
        if (request == NOTIFICATIONS) s.status(grants.length > 0 && grants[0] == PackageManager.PERMISSION_GRANTED
                ? "通知已授权；录屏通知提供停止按钮" : "通知权限已拒绝；仍可操作，请使用悬浮窗或主界面停止录屏");
    }
    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == CAPTURE) {
            if (result != RESULT_OK || data == null) { s.status("录屏授权已拒绝；仍可使用手工文本与设置"); return; }
            try { startForegroundService(new Intent(this, CaptureService.class).putExtra("result", result).putExtra("permission", data)); }
            catch (RuntimeException e) { s.status("系统拒绝启动前台服务；请保持应用前台重新授权"); }
        } else if (request == EXPORT && result == RESULT_OK && data != null && data.getData() != null) {
            try (OutputStream out = getContentResolver().openOutputStream(data.getData(), "wt")) {
                if (out == null) throw new java.io.IOException();
                out.write(s.research.export().getBytes(StandardCharsets.UTF_8)); s.status("已导出 mobile-v1 元数据；无聊天/候选/截图/密钥");
            } catch (Exception e) { s.status("导出失败，内存日志仍保留，请重试"); }
        }
    }
    private void editDialog() {
        s.invalidate(); s.notifyChanged();
        final long revision = s.contextRevision();
        LinearLayout box = Ui.column(this);
        Ui.text(box, "说话人不确定，请自行核对。录屏期间人工修改只保留到下一次画面变化；主流程仍为自动 OCR。");
        EditText input = Ui.edit(box, "聊天文本（最多12000字）", s.text, 12000); input.setMinLines(4);
        Ui.text(box, "群聊助手 · 日常 C 模式。每行写成「小林：内容」，自己发的用「我：内容」。多人提到你时，填一位回复对象。切换聊天前先清空旧上下文。");
        EditText alias = Ui.edit(box, "我的群昵称（可选，不含 @）", s.groupAlias, 16);
        EditText target = Ui.edit(box, "回复对象（留空智能识别）", s.groupTarget, 16);
        alias.setSingleLine(true);
        target.setSingleLine(true);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(box);
        new AlertDialog.Builder(this).setTitle("纠正消息 / 群聊助手").setView(scroll).setNegativeButton("取消", null)
                .setPositiveButton("使用此文本", (d, w) -> {
                    if (revision != s.contextRevision()) {
                        s.status("聊天内容已失效，请重新打开编辑窗口。");
                        return;
                    }
                    s.edit(input.getText().toString(), alias.getText().toString(), target.getText().toString());
                }).show();
    }
    private void preferenceDialog() {
        if (!s.research.condition.equals("C") || (s.research.active && !s.research.trial)) { s.status("仅 C 条件可修改目标/语气；研究中请先开始试次"); return; }
        s.invalidate(); s.notifyChanged();
        LinearLayout box = Ui.column(this);
        long revision = s.contextRevision();
        EditText goal = Ui.edit(box, "回复目标", s.goal, 300), tone = Ui.edit(box, "语气", s.tone, 200);
        new AlertDialog.Builder(this).setTitle("修改并使旧结果失效").setView(box).setNegativeButton("取消", null)
                .setPositiveButton("保存目标 / 语气", (d, w) -> {
                    if (s.contextRevision() != revision) {
                        s.status("聊天内容已变化，旧目标和语气未保存");
                        return;
                    }
                    s.preferences(goal.getText().toString(), tone.getText().toString());
                }).show();
    }
    private void settingsDialog() {
        if (s.research.active) { s.status("研究会话锁定接口、模型与密钥；请先结束会话"); return; }
        LinearLayout box = Ui.column(this);
        Ui.text(box, ApiConfiguration.PRIVACY);
        Ui.text(box, "仅 OpenAI-compatible Chat Completions；不支持 Anthropic/Gemini 原生协议。填写完整 HTTPS URL（含 /chat/completions）。换端点会清除旧密钥，必须重新输入。");
        EditText endpoint = Ui.edit(box, "服务商 HTTPS 地址（完整 endpoint）", s.settings.endpoint(), 500);
        endpoint.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        EditText model = Ui.edit(box, "模型 ID", s.settings.model(), 150);
        EditText key = Ui.edit(box, "新的运行时 API key（留空保留；不显示旧值）", "", 2048);
        key.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        key.setTransformationMethod(android.text.method.PasswordTransformationMethod.getInstance());
        endpoint.addTextChangedListener(new android.text.TextWatcher() {
            @Override public void beforeTextChanged(CharSequence text, int start, int count, int after) { }
            @Override public void onTextChanged(CharSequence text, int start, int before, int count) { key.setText(""); }
            @Override public void afterTextChanged(android.text.Editable text) { }
        });
        if (Build.VERSION.SDK_INT >= 26) key.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        CheckBox delete = new CheckBox(this); delete.setText("删除本地密钥（不等于服务商吊销）"); box.addView(delete);
        delete.setOnCheckedChangeListener((button, checked) -> { if (checked) key.setText(""); key.setEnabled(!checked); });
        CheckBox consent = new CheckBox(this); consent.setText(ApiConfiguration.ACK); consent.setSaveEnabled(false); box.addView(consent);
        TextView feedback = Ui.text(box, ""); feedback.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        ScrollView scroll = new ScrollView(this); scroll.addView(box);
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle(ApiConfiguration.TITLE).setView(scroll)
                .setNegativeButton("取消", null).setPositiveButton("保存设置", null).create();
        dialog.setOnDismissListener(d -> key.setText(""));
        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            try {
                ApiConfiguration.validate(s.settings.endpoint(), s.settings.model(), endpoint.getText().toString().trim(),
                        model.getText().toString().trim(), key.getText().toString(), delete.isChecked(), consent.isChecked());
                s.invalidate(); s.automatic = false;
                s.settings.save(endpoint.getText().toString().trim(), model.getText().toString().trim(), key.getText().toString(), delete.isChecked(), consent.isChecked());
                key.setText(""); dialog.dismiss(); s.status("设置已保存；自动发送同意已重置。"
                        + (delete.isChecked() ? "本地密钥已删除；不等于服务商吊销，也不能撤回已发请求。" : "更换地址不会复用旧密钥。模型是否可用取决于所选服务"));
            } catch (IllegalArgumentException e) {
                feedback.setText("未保存：请检查 HTTPS 地址、模型与密钥格式，并勾选已阅读并了解声明。");
                scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
            } catch (Exception e) {
                feedback.setText("保存失败：检查设备密钥库；未回显敏感内容。请重试，不能视为删除成功。");
                scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
            }
        }));
        dialog.show();
        dialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
    }
    private void regionDialog() {
        LinearLayout box = Ui.column(this);
        Ui.text(box, "按共享画面百分比设置左/上/右/下。默认排除顶部状态区和底部输入区；不同布局请调整。预览是上一次裁剪帧，勾选预览后返回微信等待采样，再返回查看。");
        EditText left = Ui.edit(box, "左边界 %", "" + s.left, 3), top = Ui.edit(box, "上边界 %", "" + s.top, 3);
        EditText right = Ui.edit(box, "右边界 %", "" + s.right, 3), bottom = Ui.edit(box, "下边界 %", "" + s.bottom, 3);
        for (EditText e : new EditText[]{left, top, right, bottom}) e.setInputType(InputType.TYPE_CLASS_NUMBER);
        new AlertDialog.Builder(this).setTitle("调整 OCR 区域").setView(box).setNegativeButton("取消", null)
                .setPositiveButton("应用区域", (d, which) -> {
                    try {
                        int l = Integer.parseInt(left.getText().toString()), t = Integer.parseInt(top.getText().toString());
                        int r = Integer.parseInt(right.getText().toString()), b = Integer.parseInt(bottom.getText().toString());
                        if (l < 0 || t < 0 || r > 100 || b > 100 || r - l < 10 || b - t < 10) throw new IllegalArgumentException();
                        s.left = l; s.top = t; s.right = r; s.bottom = b;
                        if (s.capture != null) s.capture.regionChanged(); else s.unsafeFrame("区域已设置");
                    } catch (IllegalArgumentException e) { s.status("区域无效：0–100 且宽高至少 10%"); }
                }).show();
    }
    private void studyConsent() {
        if (s.research.active) { s.status("研究会话已开启"); return; }
        new AlertDialog.Builder(this).setTitle("手机研究单独同意")
                .setMessage("仅记录随机会话/试次 ID、受控任务编号、条件、时间、生成/纠正/复制事件与自报结果；无聊天、候选、截图、密钥、自由文本。正常使用不记录。日志仅内存，导出前退出进程会丢失；新会话会替换旧内存日志。模型仍需单独发送文字。此版本不是 Windows 完整实验协议，不计算错误采纳率；无真实实验数据。")
                .setNegativeButton("不同意", null).setPositiveButton("同意并开启", (d, w) -> {
                    s.invalidate(); s.automatic = false; s.resetPreferences(); s.research.start(true, s.now()); s.status("研究会话已开始；请核对稳定文字并显式开始试次");
                }).show();
    }
    private void trialDialog() {
        if (!s.research.active || s.research.trial) { s.status("请先开启会话，或先确认/中断当前试次"); return; }
        LinearLayout box = Ui.column(this);
        EditText id = Ui.edit(box, "任务 case ID（CASE-0001 / SYN-0001）",
                Boolean.FALSE.equals(s.research.sessionSynthetic()) ? "CASE-0001" : "SYN-0001", 9);
        Ui.text(box, "同一会话只能使用一种任务类型。切换前请结束会话、导出日志，再开启新会话。");
        Ui.text(box, "SYN 表示 synthetic 离线构造任务，不是真实数据。请确认屏幕与任务对应，程序无法自动证明。A 不联网；B/C 统一基线目标/语气。");
        new AlertDialog.Builder(this).setTitle("开始一个任务试次").setView(box).setNegativeButton("取消", null)
                .setPositiveButton("确认任务并开始", (d, w) -> {
                    try { s.invalidate(); s.resetPreferences(); s.research.begin(id.getText().toString(), s.now()); s.status("试次开始；复制仅记录操作，完成后请确认结果"); }
                    catch (IllegalArgumentException e) { s.status(e.getMessage()); }
                }).show();
    }
    private void outcomeDialog() {
        if (!s.research.trial) { s.status("没有进行中的研究试次"); return; }
        new AlertDialog.Builder(this).setTitle("请自报任务结果；复制不等于成功")
                .setItems(new String[]{"任务成功（自报）", "任务失败（自报）", "结果未知", "中断试次"}, (d, which) -> {
                    s.invalidate(); s.research.end(new Research.Outcome[]{Research.Outcome.success, Research.Outcome.failure, Research.Outcome.unknown, Research.Outcome.aborted}[which], s.now());
                    s.resetPreferences(); s.status("已记录自报结果；未推断发送、采纳或错误采纳");
                }).show();
    }
}
