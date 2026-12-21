# main 更新记录

[项目首页](README.md) · [汇报提纲和实验数据](docs/REPORT_GUIDE.md) · [早期项目历史](docs/HISTORY.md)

从微信适配起点 [`a2b3870`](https://github.com/Aporiza/jev-chat-windows/commit/a2b3870c3855dc60a17e54daad608006da58d71b) 到连续消息修复 [`84ea108`](https://github.com/Aporiza/jev-chat-windows/commit/84ea108da06b32252139e39e58b0f7b0249ca977)，共 25 次提交。时间段由近到远，每个时间段内按提交先后排列，日期取自 Git 作者日期。点提交号可以核对当时的改动，最后一列指向当前仓库的验证方法或说明。仅调整格式、补文档和增加测试的提交单独标明。

**本次文档更新** 补齐逐次变更、实验口径、复核输出和可直接用于汇报的图表。客户端逻辑沿用 [`84ea108`](https://github.com/Aporiza/jev-chat-windows/commit/84ea108da06b32252139e39e58b0f7b0249ca977)。后文的功能和指标都有对应版本。

## 2026 年 12 月 21 日 · 群聊和连续消息

| 日期与提交 | 使用时遇到的问题 | 修复与新增功能 | 验证入口 |
| --- | --- | --- | --- |
| 12-21 [`7b325bb`](https://github.com/Aporiza/jev-chat-windows/commit/7b325bb62fe14aedd97299529033e5f54a5ad209) | 群里另一人插话后，按末条选择成员会回错人。多人提问时也可能漏掉未答的一位。 | 新增本群昵称、单独提及识别、待回复成员选择和按成员隔离的偏好。仅提交选定对话。群通知、转述、已答或明确停止的请求先在本机处理。Android 可纠正发言人。 | [群聊操作和 600 条合成样本](docs/GROUP_REPLY.md) · [成员隔离测试](tests/test_group_reply.py) |
| 12-21 [`84ea108`](https://github.com/Aporiza/jev-chat-windows/commit/84ea108da06b32252139e39e58b0f7b0249ca977) | 对方在生成中继续发言，旧请求失效后可能没有新建议。Windows 重绘会使建议失效，Android 忙碌或冷却时可能消耗掉新消息的生成机会。 | 同一对话的连续消息在内存里合并，已发出的请求可结束，只保留一个待处理任务。新内容使旧结果失效。相同文字重绘可重新绑定已核对的结果。Android 在两帧稳定且满足 5 秒间隔后处理队列，手动模式仅授权选定内容。 | [短期记忆与限制](docs/NATIVE_REPLY.md) · [Windows 调度](tests/test_reliability.py) · [Android 队列](android/app/src/androidTest/java/org/jevchat/mobile/SmokeTest.java) |

**如何演示** 在 Windows 测试聊天中依次发「明天的课」「提前了一节」「改到东楼了」，让第一条先进入生成，再补两条。预期只展示考虑最新信息的建议。再试一次，在等待时切换会话，确认不能把旧建议填到新窗口。使用自动生成可能增加模型请求。Android 换群前请点「切换聊天 / 清空旧上下文」。

## 2026 年 12 月 19 日 · 审查、上下文与四组实验

| 日期与提交 | 原问题或需求 | 修复与新增功能 | 验证入口 |
| --- | --- | --- | --- |
| 12-19 [`46ea9e5`](https://github.com/Aporiza/jev-chat-windows/commit/46ea9e50dd0000591b7351d219cd8f0cb948d829) | 手机缺少密钥时反馈滞后，手工改文后可能继续确认旧意图。 | 在启动本地推荐流程前检查配置。增加设备测试，确认修改文字后旧意图失效。 | [设备流程测试](android/app/src/androidTest/java/org/jevchat/mobile/SmokeTest.java) |
| 12-19 [`c9f11fe`](https://github.com/Aporiza/jev-chat-windows/commit/c9f11fe3d960a288e0aad1d1ca7010ad5311cba1) | 「九点左右到」容易被写成「九点准时见」，互相矛盾的时间容易被当成定论。 | 区分估计、改期和已确认的约定。冲突时转交核对，限制凭空作出的准时承诺。 | [时间核验](core/reply_evidence.py) · [手机样例](android/app/src/androidTest/java/org/jevchat/mobile/NativeAdvisorTest.java) |
| 12-19 [`e914e96`](https://github.com/Aporiza/jev-chat-windows/commit/e914e9607c7f62a48eea16ea1d0f86abd39888ab) | 旧会话的偏好、选择、评分或同意可能沿用到新内容。重试可能重复保存，填入前剪贴板可能被替换。 | Windows 按成员隔离约束并再次核对剪贴板。Android 换聊天清空偏好及自动授权。网页改选后重置原评价，重试复用原提交。修正边界、数字混用和矛盾试次计数。 | [逐项复现与修复](docs/experiments/review-7f47793/README.md) |
| 12-19 [`4258243`](https://github.com/Aporiza/jev-chat-windows/commit/4258243e8be6df2edf04680c748d4d69e3f948a4) | 界面辅助代码和跨模块依赖不易追踪。 | **维护** 整理辅助函数、导入关系及测试依赖，清理未使用的导入。 | [界面](app/overlay.py) · [评分服务](research/reply_service.py) |
| 12-19 [`7f47793`](https://github.com/Aporiza/jev-chat-windows/commit/7f4779394b9c41bd55400b9989bc807ecb85bc7b) | 共用模块排版不统一，干扰审查业务差异。 | **格式调整** 统一排序、证据核验和客户端模块的代码格式，无新增推荐策略。 | [审查与使用量](docs/experiments/review-7f47793/README.md) |
| 12-19 [`5834542`](https://github.com/Aporiza/jev-chat-windows/commit/583454234ab36f3b17097ca16bab2de11a11e940) | 缺乏大规模可复算对照，事件改名、时间更正和已回答请求也容易被混淆。 | 新增八类 2,000 条场景的四组实验、批处理续跑、请求追踪和分层报告。增强事件别名、改期和追问判断，更新两端候选界面。 | [实验设计](docs/SCALE_STUDY.md) · [上下文测试](tests/test_context_upgrade.py) |
| 12-19 [`66ec7de`](https://github.com/Aporiza/jev-chat-windows/commit/66ec7de81c9a575b65ddfb6b671ef3f9a5930039) | 只有汇总数字时，读者难以检查分母、失败样本和每轮候选。 | **数据发布** 公开 24,000 轮脱敏归档、交互报告、CSV、统计摘要和审查记录。用摘要替换供应商响应编号。 | [六项结果](docs/SCALE_RESULTS.md) · [归档](docs/experiments/scale-v1/results.zip) |

## 2026 年 12 月 17 至 18 日 · 从评测网站到真实客户端

| 日期与提交 | 原问题或需求 | 修复与新增功能 | 验证入口 |
| --- | --- | --- | --- |
| 12-17 [`f089ac7`](https://github.com/Aporiza/jev-chat-windows/commit/f089ac73f2eb74e28316c3069b31935833dbe2a7) | 安装副本可能沿用旧密钥，晚到响应或失效的编辑窗口可能恢复旧内容。移动研究日志也缺少严格校验。 | Windows 按安装和目标服务隔离密钥、核对版本。Android 保留主动清空状态并拒绝过期编辑。补充移动研究会话校验。 | [密钥测试](tests/test_api_settings.py) · [移动日志](tests/test_evaluate_mobile.py) |
| 12-17 [`62c0a25`](https://github.com/Aporiza/jev-chat-windows/commit/62c0a25fdb42b4660dc540ce486d1c06d3a6b25e) | 真实招募前缺少标准化题库、分配和统计演练。 | 新增 120 条合成场景、模拟席位分配、自动评分、配对分析与可筛选的离线报告。 | [实验室操作](docs/LAB.md) · [统计测试](tests/test_lab_stats.py) |
| 12-17 [`4429aef`](https://github.com/Aporiza/jev-chat-windows/commit/4429aef9c306629a416bdf8c5e8aa9bfe63212bd) | 外地测试者难以试用，消息、回复和人工评价散落。 | 新增 Jev Lab 邀请链接、访客提交、研究者本机 SQLite 数据库和私有看板。支持消息、回复、星级、标签和意见的配对记录，结合上下文与偏好排序。 | [网页操作与授权范围](docs/REPLY_STUDY.md) · [数据存储测试](tests/test_reply_store.py) |
| 12-18 [`139bbbe`](https://github.com/Aporiza/jev-chat-windows/commit/139bbbeb93739563ade5087cd6b4828d20fc7cc0) | 单一服务入口会把其他平台的密钥发往错误目标。只看最后一句也容易选错事件，无法分辨生成与排序问题。 | 增加服务商和兼容端点选择、浏览器直连、事件证据和短对话重排、偏好控制与候选盲评。自定义端点需支持浏览器跨域请求。 | [接入测试](tests/model_api.cjs) · [留出集](docs/DIALOGUE_EVAL.md) |
| 12-18 [`14f618a`](https://github.com/Aporiza/jev-chat-windows/commit/14f618aad3132dc76a45d3fa8d68809ef49af4ce) | 网页已能确认意图和核对事实，微信客户端缺少同样的交互。 | Windows 和 Android 日常模式共用本地推荐逻辑。生成前按需确认接受、婉拒或澄清，生成后核对引用、时间与偏好。正式研究条件单独保留。 | [客户端流程](docs/NATIVE_REPLY.md) · [共用策略测试](tests/test_native_reply.py) |

## 2026 年 12 月 5 至 7 日 · Android 采集与 API 配置

| 日期与提交 | 原问题或需求 | 修复与新增功能 | 验证入口 |
| --- | --- | --- | --- |
| 12-05 [`febd959`](https://github.com/Aporiza/jev-chat-windows/commit/febd959b7379221092478440e770a509ad569363) | 桌面应用不能直接在手机使用。 | 新建原生 Android 工程、悬浮窗、系统授权录屏、裁剪与本地中文 OCR，支持手工纠正和复制建议。 | [Android 工程](android/README.md) |
| 12-05 [`1bc087e`](https://github.com/Aporiza/jev-chat-windows/commit/1bc087eee79da27135814b42befb2165e9561d05) | 切入控制界面、旋转或调整尺寸后，采样可能停住。构建依赖的 SDK 安装也不稳定。 | 修复取消等帧后的采样恢复，区分共享画面可见性和控制页状态，调整 CI 安装步骤。 | [采集服务](android/app/src/main/java/org/jevchat/mobile/CaptureService.java) · [构建配置](.github/workflows/android.yml) |
| 12-05 [`2d715ee`](https://github.com/Aporiza/jev-chat-windows/commit/2d715eec10b6f65f08442ac490e408e82f26578c) | 重复收到相同的可见回调时会误判为切换，打断采样。 | 相同状态不重复重置上下文，补充可见性回归测试。 | [可见性测试](android/app/src/test/java/org/jevchat/mobile/CaptureVisibilityTest.java) |
| 12-05 [`0d9c91d`](https://github.com/Aporiza/jev-chat-windows/commit/0d9c91d347654fbad4d1d9a42f66ad87356ed3eb) | 权限测试主动恢复界面，干扰了系统授权结果。 | **测试修复** 直接观察权限返回，减少测试本身引起的生命周期变化。 | [权限场景](android/app/src/androidTest/java/org/jevchat/mobile/SmokeTest.java) |
| 12-05 [`bf86b45`](https://github.com/Aporiza/jev-chat-windows/commit/bf86b456511172f46af16e6056501fc979db5e45) | 设置页和取消系统录屏授权的测试不稳定。 | **测试修复** 改进控件操作及对真实系统权限对话框的检查。 | [首次通过的构建](https://github.com/Aporiza/jev-chat-windows/actions/runs/47499589136) |
| 12-05 [`4e0998d`](https://github.com/Aporiza/jev-chat-windows/commit/4e0998d0fc4235818c2f78e199e9f14639a3e4e3) | 缺少可以追溯到具体 APK 的验收说明。 | **文档** 记录首版构建、校验值、43 项 Java 测试和 9 项模拟器测试，列出真机待验证项。 | [首版 Android 验收](docs/ANDROID_VALIDATION_2026-12-05.md) |
| 12-06 [`de52968`](https://github.com/Aporiza/jev-chat-windows/commit/de52968faeab71ade859d85bd2833a9c3c1c8320) | 用户不易区分自己的模型密钥和开发配置，接入时缺少保存与使用说明。 | 两端新增 API 接入、同意提示、保留与删除操作。说明本地凭据与发送给所选模型服务的内容。 | [接入设置](app/settings.py) · [移动端存储](android/app/src/main/java/org/jevchat/mobile/SettingsStore.java) |
| 12-07 [`294e0cb`](https://github.com/Aporiza/jev-chat-windows/commit/294e0cbf9a5ca0d3a547ba465f8b965b2e09f5e3) | 自动验收可能在文字尚未稳定时断言，系统栏也会干扰采集区域。 | 调整稳定帧前置条件和系统栏处理，补充诊断信息。 | [采集场景测试](android/app/src/androidTest/java/org/jevchat/mobile/SmokeTest.java) |

## 2026 年 11 月至 12 月 4 日 · 微信适配、可靠性和研究设计

| 日期与提交 | 原问题或需求 | 修复与新增功能 | 验证入口 |
| --- | --- | --- | --- |
| 11-01 [`a2b3870`](https://github.com/Aporiza/jev-chat-windows/commit/a2b3870c3855dc60a17e54daad608006da58d71b) | 早期项目同时包含不同聊天应用与语言的适配。 | 收敛到微信，移除韩语 OCR、界面和相关依赖，重写说明。原有 Windows 截图、OCR 和指定成员能力见[早期历史](docs/HISTORY.md)。 | [支持的聊天应用](app/chatapps.py) |
| 11-10 [`bebd2ab`](https://github.com/Aporiza/jev-chat-windows/commit/bebd2abfbc8ce6f7258d798a4be03e0a2bae4285) | 重复或否定消息可能误去重，切换聊天后仍可能填入旧结果，排序失败也可能误报首选。 | 用有序重叠识别新增气泡，按会话与画面核验建议，增加超时和异常降级处理。 | [去重、失效和降级测试](tests/test_reliability.py) |
| 12-04 [`ee6a391`](https://github.com/Aporiza/jev-chat-windows/commit/ee6a39120df37e4772a0eb267c87ee563e989478) | 缺少 Jev 账号时难以运行，研究模式缺少可复查的交互记录。 | 增加通用模型判断后端，保留可选 Jev。建立人工、普通 AI、解释与纠正三条件流程，支持任务清单、匿名事件和离线评估。 | [研究协议](docs/RESEARCH_PROTOCOL.md) · [历史验收](docs/HCI_VALIDATION_2026-12-04.md) |

## 后续如何记录

每次更新补一行，写明日期、提交、用户遇到的问题、改动后的行为和可复查的测试或样例。只改文档或测试时标明类型。新实验另记数据版本、样本单位、基线、分母、失败样本和复核入口，保留旧结果。
