# Android 原生纵向版本设计（2026-12-05）

## 决策与边界

保留 Windows；独立 `android/` Java + Android Views 工程，min 26 / target、compile 35，AGP 8.7.3 / Gradle 8.9 / JDK 17。不是网页、小程序或 WebView。使用 bundled ML Kit 中文 16.0.1，不依赖下载识别模型。开发环境不安装 Android 工具，不读取开发密钥、不 push；用户负责提交、CI 与 APK 下载。

主流程：明确悬浮窗/通知/系统录屏授权 → 非粘性 mediaProjection 前台服务 → 每约两秒隐藏悬浮层、清除排队帧、等待新 timestamp → 降采样/区域裁剪 → 单帧本地 OCR → 两帧稳定 → 人工确认生成或单独同意自动发送 → 严格校验 JSON/引用 → 最多三个候选，仅按钮复制。

Android 14 每次会话重新请求系统许可，优先引导单 App 共享微信；旧系统/全屏共享会读取其他可见应用，不能保证仅微信。不得绕过 FLAG_SECURE。只创建一次 VirtualDisplay；尺寸变化使用 resize/setSurface。onStop、锁屏、停止、权限丢失释放资源并作废异步结果。暂停停止采样和生成，恢复沿用尚有效的同一会话；完全停止后须重新授权。

## 模块

- 纯 Java：严格 JSON、证据/边界规则、稳定去重、generation/deadline、白名单 mobile-v1 研究事件。
- Android 状态协调器：所有 UI/状态提交在主线程；输入、条件、目标、配置、试次和采集变化均使旧 token 失效；网络 worker 单线程，30 秒总预算，断连取消，晚到结果丢弃。
- CaptureService：ImageReader stride 转换、最长边 1280、区域百分比、单 OCR 在途、超时丢帧、悬浮层采样屏障、旋转处理、通知停止。
- MainActivity/Overlay：中文状态、权限入口、编辑 OCR、区域预览、设置、研究会话；悬浮层拖动/收起/展开、候选/复制/暂停/停止。无 key 可用 OCR；拒绝权限可用手工输入。
- HTTPS Chat Completions：仅 OpenAI-compatible 协议，不冒称支持原生 Anthropic/Gemini。endpoint 为完整 `/chat/completions` URL，用户填写模型 ID（可用 gpt-6-astra，是否支持以所选服务为准）。禁止重定向，密钥 AndroidKeyStore AES-GCM，禁备份，不记录原始错误。

## 研究与隐私

默认关闭；显式同意开始会话/试次，case ID 限定 CASE/SYN 四位编号，A 不联网，B/C 完全相同基础 pipeline，B 隐藏解释，C 展示证据/局限并允许目标/语气纠正。研究中锁定服务设置，试次基线统一；不声称与 Windows 完整协议等价。移动版不实现任务清单/冻结 hash/平衡顺序/Windows 评估器。

mobile-v1/platform=android 仅记录随机 ID、条件、受控事件、时间、生成索引、用户确认结果；不接收正文/候选/截图/key/端点/自由文本。会话日志内存保存，系统 CreateDocument 显式导出 JSONL；退出进程未导出会丢失，界面明确提示。复制不等于成功。OCR 变化可能是换聊天：保守中断当前试次，不宣称准确识别联系人或左右气泡。正常文本、截图仅内存，预览显式开启且不可导出。

## 验证与交付

纯 Java 单测覆盖解析、伪证据、边界、稳定两帧、失效/预算、A 禁网络、研究脱敏。设备 smoke 覆盖 Activity、拒绝权限/无 key、设置、用户点击复制、Canvas synthetic 中文 OCR；独立 debug synthetic 屏幕供 MediaProjection 系统 UI 自动许可测试。CI 构建/lint/unit/APK/androidTest APK，Android 34 x86_64 emulator 跑设备测试，always 上传报告与 logcat。不得把未执行 CI 称为构建成功，不关闭 lint 严重问题。

官方依据（仅开发资料，运行时不访问）：
```text
https://developer.android.com/media/grow/media-projection
https://developer.android.com/about/versions/14/behavior-changes-14
https://developer.android.com/build/releases/agp-8-7-0-release-notes
https://developers.google.com/ml-kit/vision/text-recognition/v2/android
```