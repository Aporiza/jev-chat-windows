# Android 构建与验收记录

构建提交：`bf86b456511172f46af16e6056501fc979db5e45`，分支 `codex/android-mobile`。

- [Android APK 与设备测试：成功](https://github.com/Aporiza/jev-chat-windows/actions/runs/47499589136)
- [桌面端回归：成功](https://github.com/Aporiza/jev-chat-windows/actions/runs/47499589171)
- Android 43 项纯 Java 单元测试通过；lint 无阻断错误，仍有依赖版本、图标、国际化等警告。
- Android 14 / API 34 x86_64 AOSP 模拟器全部 9 项 instrumentation 测试通过，无跳过。使用 synthetic 内容，无真实 API key、付费模型请求或私人聊天。
- JDK 17 / Gradle 8.9 / AGP 8.7.3，compile/target SDK 35，min SDK 26。原有 78 项桌面测试保留，Python 3.10–3.12 CI 通过。

## 安装包

产物：`app-debug.apk`，交付文件名 `JevChat-Android-0.1-debug.apk`；47,044,322 字节（约 44.9 MiB）。应用包名 `org.jevchat.mobile`，版本 `0.1-mobile`。支持 arm64-v8a、armeabi-v7a、x86、x86_64。

应用 APK SHA-256：

```text
16709650173bc0aa7a08c0acbceabb9214b24165d3128e5938fa475e6dee3bbd
```

[GitHub APK artifact](https://github.com/Aporiza/jev-chat-windows/actions/runs/47499589136/artifacts/15924525615) 包含应用 APK、测试 APK 和校验文件。只安装应用 APK。下载的压缩包及解压后的应用 APK 均已与 CI 校验值核对。Debug 签名用于开发验收，不是商店发行签名；不同构建的 debug 签名可能不同。

## 实际验证范围

设备测试验证：无密钥/拒绝悬浮窗时可用、真实系统录屏授权取消回调、设置保存后重新打开回读、假密钥加密及端点变更清除、点击复制、A 条件禁模型、bundled 中文 OCR、全屏共享静止构造画面自动识别、控制页切换、人工纠正与研究试次保留、可见性回调乱序、旋转、暂停恢复及停止释放。

单应用共享的回调状态用可重复注入测试；这不等同于真实微信单应用共享的端到端实测。真实微信、Android 8/13/15 及各厂商后台策略、锁屏与系统撤销等仍需真机验证。模型服务未使用真实密钥在线验收；用户需在手机中填写自己的兼容服务配置，开发 Cline API 密钥未嵌入 APK。

修复过的实际问题包括 SDK 插件安装过时 tools 包、取消等帧后采样不恢复、控制页误清上下文，以及重复可见性回调取消新截图。最终成功构建保留完整录屏断言，没有跳过失败用例。

安装与权限步骤见 [Android 使用说明](../android/README.md)。没有真实用户实验结果，不据此声称交互效率或回复质量提升。
