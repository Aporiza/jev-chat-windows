# Jev 原生 Android（mobile-v1）

**交付状态（2026-12-05）：HEAD `1bc087e` 云端 build 成功、42 项 JUnit 通过、lint 无 errors，APK 已由主代理下载；Android 34 设备测试 9 项中 7 项通过、2 项失败，尚未完成可用性验收。本轮修复待下一次 CI，不能把已有 APK 等同全流程通过。** 本机没有 Java/Gradle/Android SDK，未本机构建。保留 Windows 产品实现。不是微信小程序、网页或 WebView；Java + Android Views。

### 第二轮设备失败修复（待第三轮 CI）

- 授权取消：实际 SystemUI 启动了 MediaProjectionPermissionActivity，但没有测试假定的 `android:id/button2`。改为确认 SystemUI 的许可界面及确认按钮存在，保存 hierarchy，再按 Back；必须实际收到 `RESULT_CANCELED` 且录屏服务未启动。没有绕过许可。
- 采样：日志显示每两秒 OFF/ON 与 content recording 重启；录屏阶段没有 OCR process，独立 bundled Canvas OCR 成功。代码中重复 visible=true 也会 cancelFrame/disarm，这是 reattach 后丢弃待采样帧的错误路径；现改为仅真正可见性变化才取消，并增加重复通知回归。旧日志没有帧/回调计数，修复效果仍以新 CI 为准，不声称已实证排除所有像素或 timestamp 问题。
- 增加仅内存、无正文的 samples/frames/unarmed/stale/pixelErrors/timeouts/visibility/OCR 计数；生产不打印。只有 instrumentation synthetic 测试读取状态并保存 hierarchy，超时在 Activity 清理前保存。CI 拉取到已有 device report artifact 下的 `synthetic-diagnostics`，不写截图、原文或密钥日志。
- 本轮新增 1 项 JUnit（合计 43），设备仍为 9 项，保持 30 秒及“你好/明天”核心 OCR 断言，不 skip。下方“待执行”列表描述首轮计划，`1bc087e` 的实际执行状态以本节为准。

## 构建与 APK

工程绝对路径：`/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/android`。

主代理负责审查、提交/推送 `codex/android-mobile`、跟进云构建并下载 APK；本产品代码代理不提交或 push，也不要求终端用户手工执行。分支推送后，工作流 `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/.github/workflows/android.yml` 自动运行；也支持 `workflow_dispatch`（新工作流首次出现在非默认分支时，优先使用分支 push 触发）。

固定环境：Ubuntu、JDK 17、Gradle 8.9、AGP 8.7.3、compile/target SDK 35、min SDK 26。CI 使用 `gradle/actions/setup-gradle` 安装指定版本，**没有 Gradle wrapper，不能运行 `./gradlew`**。CI 工作区根目录运行：

```sh
gradle -p "$GITHUB_WORKSPACE/android" --no-daemon --stacktrace --continue \
  :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest
gradle -p "$GITHUB_WORKSPACE/android" --no-daemon --stacktrace :app:connectedDebugAndroidTest
```

第二条需已启动 Android 34 x86_64 emulator，由独立 emulator job 执行。已配置严重 lint 错误阻断构建，不提供 baseline 或关闭检查。设备用 AOSP `default` 系统镜像，OCR 使用 bundled 中文模型，不下载运行时识别模型。

构建 artifact：`jev-android-apk-<commit SHA>`，包含应用 `app-debug.apk`、测试 APK 和 SHA-256。只安装应用 APK；`app-debug-androidTest.apk` 是测试包，不是给用户单独打开的产品。CI 产物位置为 `$GITHUB_WORKSPACE/android/app/build/outputs/apk/debug/app-debug.apk`。报告 artifacts 为 `jev-android-build-reports-<SHA>` 与 `jev-android-device-reports-<SHA>`；即使失败也保存已有报告、构建日志、设备 logcat 与服务状态。

Debug APK 是开发验收包，不是正式商店签名版本。不同 CI runner 的临时 debug 签名可能不同，升级提示签名冲突时需先导出研究日志、卸载旧包再安装，密钥配置也需重填。未配置发布签名或读取任何真实凭据。

## 手机安装与权限步骤

1. 从成功 CI artifact 中取出 `app-debug.apk`，传到 Android 8.0/API26 或以上手机，在系统提示中仅为安装来源允许“安装未知应用”，安装后可撤回该来源权限。首次打开不要求 API key。
2. 点击“1 · 授权在其他应用上层显示”，在系统设置授权 Jev。拒绝时界面仍可用，可使用手工文本备用。
3. Android 13+ 点击通知权限入口并选择允许；拒绝不致崩溃，但通知停止入口可能不可见，仍可用悬浮窗/主界面停止。
4. 点击“3 · 开始自动录屏 / 系统授权”。Android 14+ 优先在系统选择器选择**单个应用 → 微信**；选全屏或旧系统时可能读取其他可见 App，绝不声称只能读微信。每次**新会话**重新授权，不是每次截图授权。
5. 返回微信，悬浮窗显示状态，约两秒自动采样；连续两帧文字相同才接受。首次约数秒，有 OCR 初始化时间。无需手动截图。拖动标题移动悬浮窗，点标题收起/展开；面板含复制、暂停/恢复和停止。
6. 核对 OCR：说话人不确定，不按左右气泡假定身份。可从面板进入主界面编辑文字、调整百分比区域并勾选预览；返回微信采样，再回主界面看最近裁剪帧。默认顶部 12%、底部 18% 不识别，用于减少状态栏和输入区干扰。预览只有内存，不支持保存或分享截图。
7. 设置完整 HTTPS Chat Completions endpoint、模型 ID 和**用户自己的运行时 key**。默认模型文本 `gpt-6-astra` 只是可编辑配置，不保证默认 OpenAI endpoint 支持该 ID；应填写实际兼容服务提供的端点/模型。代理不能切换开发工具底层模型，也未读取或复制其计费凭据。
8. 显式点“生成”即向所选服务发送当前文字、目标和语气。自动生成默认关闭，必须勾选并再次确认端点/模型及发送范围；停止、切条件、改设置或网络失败会关闭或失效自动流程。没有 key 时 OCR 照常运行，不自动试用其他服务。
9. 只通过按钮复制候选，随后自行粘贴、核对、发送；不会自动填入、点击发送、读取微信数据库或使用无障碍服务。明确勿扰会阻止回复/追问候选。复制不代表采纳、发送或任务成功。

## 采集、安全与限制

- MediaProjection 前台服务、通知停止、每会话一次 `createVirtualDisplay`；旋转以 `resize/setSurface` 调整，不复用许可创建第二个显示。`START_NOT_STICKY`，没有 BOOT 接收器。
- 采样前隐藏整个悬浮层，暂时 detach Surface，等待合成、清空旧帧，再 attach **同一个 VirtualDisplay**，仅接受更新 timestamp；取得帧后恢复悬浮层。这个过程也用于获取静止聊天的新鲜画面，不把同一截图当第二帧。OEM 的重新合成行为仍需真机验证，取不到新帧会明确报错而非复用截图。
- 等帧取消不依赖 OCR 完成回调：所有非 closed 的 `cancelFrame()` 都恢复同一显示的 Surface、恢复安全的悬浮层状态并重新调度 tick。旧的 250ms attach 通过 sampleSequence 失效；切控制界面、旋转/resize、可见性变化不会把采样停在无后续回调的状态。
- 最长边 1280，按 pixel/row stride 裁剪；最多一帧 OCR 在途。OCR 本地错误/空帧会作废旧内容并重试；OCR 超时会终止会话。本应用界面可见时不采样，悬浮窗也暂隐藏，避免反馈/遮挡设置。
- Android 14 单应用共享可见性与控制 Activity 生命周期分开跟踪。进入本应用控制界面暂停采样、废弃生成和候选，但保留已确认文字、人工纠正、目标/语气与试次，允许在该界面确认结果或显式生成；自动生成不运行。返回共享页后必须重新取得两张新帧，比对**原始 OCR 基线**而非人工纠正文案；核验前禁止共享页生成/复制。原始内容相同则保留纠正和试次；首帧文字变化立即失效。
- 悬浮窗打开控制界面前标记进入意图；Activity onCreate/onStart 也更新状态。针对系统 `visibility=false` 先于 Activity 回调、或 onStop 先于共享页可见回调的顺序，使用最多 2 秒过渡判别窗口；期间不采样、不保留旧候选，不进行不可逆的试次清空。持续不可见且不在控制界面则判定共享上下文丢失并清空/中断。撤销、锁屏、停止不等待过渡期。极慢 OEM 生命周期可能超过窗口，按保守丢失处理，需实机验收。全屏共享不能可靠自动确认前台 App 或同名/同文本聊天，换聊天请按“切换聊天 / 清空旧上下文”。
- 撤销录屏、锁屏/熄屏、通知停止、移除任务、悬浮权限撤销均释放服务资源并取消请求。ML Kit 正在读取的 bitmap 只在它的完成回调后回收，避免 native use-after-free；识别器和录屏资源立即关闭，迟到结果绝不提交。
- 尊重 FLAG_SECURE；本应用含敏感文字/设置的窗口也设置 FLAG_SECURE，系统截图或录屏可能显示黑块，这是保护行为，不提供绕过。
- 仅 OpenAI-compatible **Chat Completions**，不实现 Responses API、Anthropic 原生 Messages、Gemini 原生接口。支持能提供该协议及 JSON object 输出的自定义 HTTPS 服务；不自动发现模型、不自动换服务、不探测付费 API。兼容服务拒绝 `response_format=json_object` 时会报 HTTP 错误，不偷偷降级到不严格格式。
- HTTPS、系统证书验证、禁止自动 redirect；不回显服务正文、请求、异常细节。AES-GCM 密文保存 key，AES key 在 AndroidKeyStore；禁云备份/设备迁移。端点变更清除旧 key，防止跨服务泄漏。端点和模型本身属于设置，会保存在应用私有偏好中；不进入研究日志。
- 单物理网络请求、至少五秒间隔、30 秒总预算、token 失效；取消会断连，服务端可能已经收到请求并计费，不能保证远端取消。网络失败关闭自动生成，需手动重试；晚到响应不展示。没有缓存聊天磁盘文件。
- 严格 JSON 拒绝未知/重复字段、非法类型、超长内容及伪造引用；引用逐字匹配输入。边界词规则保守且不完备，可能误判；模型/引用都不证明真实意图，无心理概率。B/C 共用相同请求、解析和过滤，C 仅额外显示解释并开放目标/语气。
- 手工编辑不保存，录屏画面下次变化使其失效。同一裁剪文字来自另一聊天且未变化时无法自动检测；不能把候选当可自动发送的可靠判断。
- 依赖 bundled ML Kit 库的第三方隐私条款仍适用；本应用没有自己的内容遥测上传。不要把“本地 OCR”理解成整部手机或第三方依赖绝对无任何网络活动。

## 手机研究支持范围

默认不记录。单独同意后开启会话，输入 `CASE-0001` 或 `SYN-0001` 格式任务 ID，显式开始试次；SYN 必须用于 synthetic 构造任务，不冒充真实实验。会话中锁定服务配置；试次开始使用统一基线目标/语气，C 当前试次才允许改目标/语气。A 始终不调用模型。

事件包括会话/试次开始结束、生成开始/成功/失败/作废、纠正、手工修改自报、复制索引和最终任务成功/失败/未知自报。选择条件、暂停、停止、文字变化均使试次与候选失效；恢复后必须显式重新开始试次。手工 OCR 纠正作为 manual_edit，不以此自动断言换了聊天。

`schema="mobile-v1"`、`platform="android"`，**不是 Windows schema2**。白名单只含随机 ID、任务 ID、条件、序号、相对会话毫秒时间、事件枚举、generation_id/candidate_index、outcome 和 synthetic 标识；没有原文、候选、截图、key、endpoint、实际模型名、自由文本或其 hash。synthetic 是任务级标识；不带 case 的会话行不用于任务数据分类。

日志只在内存，显式经系统 `ACTION_CREATE_DOCUMENT` 导出 JSONL；无自动上传。导出文件位于用户所选文档提供者（选云盘可能由该提供者同步），请按研究同意要求保存。两百万字符上限，满后提示“不完整”，不静默当完整数据；进程退出前不导出会丢失，开始新会话会替换旧内存日志。

本版不实现 Windows 任务清单/哈希冻结、MODEL/REV 登记、顺序平衡、错误采纳归因或 Windows CLI 评估。不报告错误采纳率、真实实验数据或提升比例。研究者需另行预注册手机研究设计、核对模型配置和任务。复制事件不能当成功分母。

## 测试与尚待验收

- **已实际运行**：Windows 原有离线 unittest 78 项通过；XML 可解析；shell `bash -n`；`git diff --check`。
- **已编写、待 CI 执行**：42 项纯 Java JUnit 覆盖 JSON/证据/边界/stride/稳定去重/超时/取消/单在途/A 禁网络/研究白名单，以及可见性先后两种生命周期顺序、返回过渡期、真正上下文丢失、两新帧重验证。9 项设备测试覆盖无 key/拒绝悬浮权限、拒绝系统录屏权限、设置保存与加密、复制按钮、A 禁网络、bundled Canvas synthetic 中文识别、实际 MediaProjection 系统 UI 许可、静态画面采样、等待帧时进入 MainActivity/可见性取消/请求旋转、返回后恢复 OCR、暂停/恢复、停止。
- 可见性顺序回归用实际服务入口注入 false/true，配合真实系统授权的**全屏 synthetic** 录屏及真实 Activity 切换；另有 Session 状态测试验证人工纠正/目标/试次保留与真实内容变化时中断。这不是自动化微信单 App 选择器实测，后者仍待 Android 14+ 真机验证。
- synthetic 屏幕 Activity 仅 debug 存在且不 exported，无在线模型演示；测试密钥只有固定无效假值，测试绝不请求付费模型。仿真系统 UI 选择器变化会使 smoke 明确失败，不能 skip 或伪称通过，需根据保留日志修复。
- **待真机**：Android 26/33/34/35、微信单 App 分享、全屏反馈隔离、旋转/分屏、锁屏/系统撤销/后台杀进程、不同厂商权限、电量策略、字体和无 GMS 手机。本地静态检查不能证明这些通过。

云构建失败请提供失败任务名、完整 Gradle error 段和上述报告 artifact；不需要真实 API key。首次成功产出 APK 后仍要检查 emulator job 与手机安装结果。