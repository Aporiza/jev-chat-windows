# 基于上下文感知与用户偏好学习的人机协同智能回复推荐系统设计与实现

**应语（ReplyWeave）** 是一套人机协同的智能回复推荐系统。它结合聊天上下文和用户偏好，调用用户选择的语言模型生成回复建议。用户可以核对、修改或放弃建议，最终由本人决定是否发送。

系统提供独立的回复评测网站、Windows 客户端和 Android 客户端。三端共用一套候选核验和排序规则。

- 按说话人、事件和属性检查时间、星期、数量和变更，在支持的场景中列出推算依据。
- 按关系、意图和场景隔离风格偏好，可从主动选择和本人认可的改写学习，可撤销和重置。
- 按需确认意图，生成不同沟通策略的候选。合成场景可开启随机盲评，对比同一批草稿的两种排序。

## 更新记录与汇报资料

| 想了解什么 | 直接查看 |
| --- | --- |
| 每次修了什么、新增了什么 | [main 逐次更新记录](CHANGELOG.md)按问题、改动与验证入口列出微信适配以来的 25 次提交。[更早的 71 次提交](docs/HISTORY.md)用于区分已有基础和本项目工作。 |
| 怎样准备答辩 PPT 和报告 | [8 页汇报提纲与实验数据指南](docs/REPORT_GUIDE.md)含研究问题、三项设计、正反案例、结果段落和复核命令。 |
| 需要直接插入幻灯片的图表 | [四组实验图](docs/experiments/briefing/main-effects.png) · [群聊分组图](docs/experiments/briefing/group-results.png) · [可编辑的对比数据 CSV](docs/experiments/briefing/comparisons.csv) |

最近的功能更新包括群聊中追踪尚未回复的单独提及，以及[连续消息短期记忆](docs/NATIVE_REPLY.md)。同一会话在生成中收到后续消息时，系统暂存新内容并合并更新建议，防止迟到结果覆盖新消息。

## 微信群聊助手

[使用方法与合成评测](docs/GROUP_REPLY.md)涵盖单独 @、多人追问、群通知和指定成员。Windows 在群聊中点「开启群聊助手」，Android 在日常 C 模式打开「编辑 / 群聊助手」。两个客户端都由本人确认后发送。运行 `python3 -m tools.group_checks` 可离线复核 600 个群聊样本及 240 组模型评审。

## 四组自动对照实验

本实验使用合成对话和模拟偏好，未测量真人满意度。研究模式的人工、普通 AI、解释与纠正三条件另见[真人研究协议](docs/RESEARCH_PROTOCOL.md)。

[实验设计与操作](docs/SCALE_STUDY.md)覆盖 2,000 条虚构对话、四组方案和三次重复。[本轮结果](docs/SCALE_RESULTS.md)列出命中数、差值和使用限制。运行 `python3 -m tools.scale_run status` 查看进度，`python3 -m tools.scale_run report` 在数据齐备时生成可离线筛选、逐轮查看的报告。两项操作均不调用付费接口。

[下载实验数据与离线报告](docs/experiments/scale-v1/results.zip)后解压，用浏览器打开 `results/report.html` 即可查看四组逐轮对比。也可以直接查看[统计表](docs/experiments/scale-v1/metrics.csv)、[报告预览](docs/experiments/scale-v1/preview.png)和[前一轮代码审查记录](docs/experiments/review-7f47793/README.md)。

## 回复评测网站

仅在本机使用时运行 `python3 -m tools.reply_site --open`。如要邀请异地测试者，安装 cloudflared 后运行 `python3 -m tools.share_reply`，也可以在 Mac 上双击[启动脚本](Jev-Lab.command)。只分享命令生成的访客链接。本机管理端为 `http://127.0.0.1:8765/`。测试者先选择密钥对应的服务商。异地版可直接选 DeepSeek、OpenAI、Claude、Gemini 等，也可使用支持浏览器跨域访问的自定义 HTTPS 文本模型接口。密钥由浏览器直发所选服务，确认提交后评分和完整正文写入研究者电脑。详见[运行说明、实验方案和隐私边界](docs/REPLY_STUDY.md)。

[Windows 和 Android 使用说明](docs/NATIVE_REPLY.md)介绍识别后的意图选择、时间核对与偏好反馈。运行 `python3 -m tools.reply_checks` 可以查看合成反例检验结果。运行 `python3 -m tools.dialogue_checks --split holdout` 可复跑[短对话排序对照](docs/DIALOGUE_EVAL.md)。

## 原生 Android 独立工程

Android 工程和安装步骤见 [android/README.md](android/README.md)。独立原生 APK，支持悬浮窗、用户授权后的自动截图、本地中文 OCR 和候选复制。Android 8.0 及以上可安装。`84ea108` 的 [Android 构建与设备测试](https://github.com/Aporiza/jev-chat-windows/actions/runs/50787416900)通过 52 项 Java 单元测试和 24 项 Android 14 模拟器测试，lint 有 14 条警告。首版结果见[历史验收记录](docs/ANDROID_VALIDATION_2026-12-05.md)。具体手机和微信单应用共享仍需真机验证。

## Windows 客户端

Windows 微信聊天回复辅助工具。程序截取当前微信窗口，在本地识别聊天文字，调用配置的模型生成回复建议，并将选中的文字填入微信输入框。发送操作始终由用户完成。

### 功能

- 识别 Windows 微信主窗口（`Weixin.exe` / `WeChat.exe`），使用 Windows Graphics Capture 截图、RapidOCR 离线识别中英文消息。
- 根据气泡颜色区分自己与对方的消息，识别群聊发言人，并按会话在内存中保留本次运行的聊天上下文和建议。
- 收到新消息后，日常模式先检查对方是否要求暂停联系、是否提出请求，以及用户已有的安排。需要生成时，调用已配置的语言模型，在本机核验并排序最多三条草稿。
- 系统校验模型返回的 JSON 格式，并将引用与消息原文逐字比对，供用户核对建议的依据和不确定性。
- 支持指定群聊回复对象，按对象重新生成建议；填入时可附加纯文本 `@名字`，这不会触发微信的正式 @ 提醒。
- 在置顶悬浮窗中查看候选、复制或填入、浏览识别到的聊天记录、暂停采集，并打开调试视图检查 OCR 框。
- 可为单个会话设置关系、说话风格和沟通目标。也可设置全局默认偏好、参考上下文条数（3–30）、模型和启动更新检查。

## 环境要求

- Windows 10 1903 或更新版本，或 Windows 11。
- Python 3.10–3.12。`rapidocr-onnxruntime` 1.4.x 不支持 Python 3.13 及更新版本。
- 已打开的微信主窗口。窗口可以被遮挡，但不能保持最小化；程序检测到最小化后会无激活还原并置于底层。
- 在「API 接入」填写所选语言模型服务的 API Key 和模型 ID。客户端与开发工具的密钥配置相互独立。

## 源码运行

在项目目录中执行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

首次运行会打开设置页。之后也可以点击首页的「API 接入 · 服务商 / 模型 / 密钥」修改配置。

1. 选择语言模型服务商，填写对应的 API Key。支持 OpenAI、Anthropic、Gemini 接口协议及兼容的自定义 HTTPS 地址。
2. 填写模型 ID，阅读并勾选「API 接入与隐私声明」后保存。如需查询可用模型，先勾选声明，再点击「获取模型」。查询时会将密钥发送给所选服务商进行认证。
3. 保存后可在微信测试会话中查看回复建议。请勿将 API Key 写入仓库。

在设置页的「回复偏好」选择全局默认或打开设置时正在浏览的会话。新安装的默认关系为「未指定」，已有全局偏好仍会生效。普通设置写入 `config.json`，其中会话偏好以标题摘要为索引，只保存手工填写的偏好。仅保存普通偏好且 API 配置未变时，不需重新勾选声明，也不要求先填密钥。

### API 接入与隐私声明（两端）

- **密钥只在本机保存，项目不收集密钥、不上传项目方服务器。** 调用时会把密钥发送给用户所选 API 服务商用于认证，请确认并信任该地址；对话内容会发送给所选服务商处理，可能产生费用。
- **不承诺除本人外任何人绝不取得密钥。** 设备被入侵、其他有权限程序以及服务商仍有风险。这是功能信息告知，不是法律认证或绝对安全承诺。
- Windows 将密钥保存在当前用户的 `HKCU\Software\JevChat-Windows\Credentials` 下，按安装路径和用途分开，以服务商、端点和随机版本标识核验归属。**注册表值未加密**，同一用户下有权限的程序仍可读取。Android 使用 AndroidKeyStore 和 AES-GCM，详见 Android README。
- 密钥不回显，留空保留；更换服务商或地址（包括同主机路径变化）会清除旧密钥，需重新输入。修改地址时，界面也会清空尚未保存的密钥，避免误发。模型变更仍需本次勾选，但同地址可留空保留密钥。自定义地址须为 HTTPS，不能在地址中填写账号、密码、查询参数或片段。
- 勾选“删除本地…密钥”后保存，删除优先于填写新密钥；仅删除而未修改其他 API 字段时，不要求同意发送数据。**删除本地密钥不等于在服务商处吊销**，不能撤回已发送的请求；需吊销请到服务商管理页操作。研究期间配置冻结，须先退出研究。
- **升级后请在 Windows 的 API 接入窗口重新填写密钥。** 移动程序目录、丢失配置或绑定不一致也需要重新填写。删除只清理本安装的对应密钥，操作失败会提示。移动前请先在原目录删除不再需要的密钥。应用不会自动沿用或删除旧版本写入共享环境变量的密钥。请先核实其他程序是否仍在使用这些密钥，再自行清理。旧 HTTP 地址不能继续发起请求，请先改为 HTTPS。
- `config.json`、应用错误提示/日志和研究导出不保存 API 密钥；服务错误不显示响应正文。配置文件仍包含地址、模型和手工偏好，不要把密钥粘贴到这些普通文本字段。换钥请通过 API 接入重新保存。
- `openai-native:gpt-6-astra` 若是开发工具的计费配置，并不自动成为应用凭据；本项目不读取 Cline SecretStorage。应用请填写自己所选服务实际支持的模型 ID 与兼容地址，不保证任意服务支持该名称。

## 处理流程

```text
微信窗口截图
  -> 像素定位消息区域与会话标题
  -> RapidOCR 识别并按气泡颜色区分发言人
  -> 按相邻帧的有序重叠确认新增消息，短暂等待合并连续到达的消息
  -> 本机识别边界与意图 -> 按需确认 -> 模型生成 -> 核对引用与事实 -> 本机排序
  -> 悬浮窗展示候选 -> 用户点击复制或核验后填入 -> 用户手动发送
```

截图和 OCR 在独立子进程中运行，模型调用在线程中运行，界面由 Qt 主线程更新。截图、调试画面及聊天记录只保存在内存中；分析时，最近的聊天文本、关系背景、沟通目标和用于模仿语气的样本会发送到用户选择的模型接口。启动更新检查只请求 GitHub Releases 的版本信息，可在设置中关闭。

正常使用中，收到自己的回复、切换会话或失去标题识别后，旧候选仍可复制但不可填入。填入前仍核验最新窗口图像、布局与焦点。日常协同模式下，无法解析或引用不符的回复不展示。模型标记不确定时只可复制核对。明确勿扰边界不生成可填入候选。出处核对不是解释正确性的证明，OCR 和模型均可能错。

分析默认总时限为 30 秒。日常模式在确认意图后开始计时。生成期间收到后续消息时，系统会暂存新内容，待当前请求结束后按最新上下文更新建议。切换会话或修改设置后，旧结果失效。结果记录各阶段耗时及服务返回的用量，缺失的成本不估算。

## 交互实验室

在仓库根目录运行 `python -m tools.lab --out research-data/demo`，打开新目录中的 `index.html`。首次演练只需 Python 3.9+，无需密钥或联网。再次生成时换一个目录名。

- 浏览 120 条 AI 构造对话，按类别、分区、模拟席位筛选，逐题核对证据与评分要求。
- 评测动作、边界、证据与 OCR，查看异常样例。可选择本地 RapidOCR 实测、外部预测或显式付费的桌面引擎。
- 分平台校验 Windows / Android 日志，合并问卷，计算 A/B/C 配对差、区间和校正 p 值，导出 CSV、JSON 与离线网页。

[操作与指标说明](docs/LAB.md) · [实验设计](docs/RESEARCH_PROTOCOL.md)。无日志时生成 24 个模拟会话、432 个模拟试次，供流程验收。

## 研究模式（显式 opt-in，默认关闭）

手机端的 `mobile-v1` 与 Windows 日志分别统计。可在仓库根目录运行 `python3 -m tools.evaluate_mobile --input tests/fixtures/synthetic-mobile.jsonl` 查看手机端合成示例，详见[手机端 A/B/C 指标与验算表](android/README.md#离线比较手机端-abc)。以下步骤适用于 Windows。

本项目提供研究工具，**尚未执行真实被试实验，合成场景未按正式语料协议审核冻结，不报告实证提升比例**。详细方法、指标分母、收集/冻结与隐私安排见仓库内 `docs/RESEARCH_PROTOCOL.md`。

1. 在首页展开“研究模式”，导入严格脱敏任务清单，填写研究者模型/版本登记编号（MODEL-0001 / REV-0001 形状）；阅读协议并勾选同意，选择预分配顺序后开启会话。正式清单可导入 120 例（30 dev/90 test），测试夹具 4 例及实验室导出的 120 例清单均为 synthetic。
2. 选择 case_id 与条件并显式开始试次：**A 人工**不调用模型；**B 普通 AI**仅候选；**C 可解释可纠正 AI**额外展示证据与局限，仅支持目标/语气纠正，不是 OCR/事实纠错。每个任务的 baseline goal/style/relationship 从统一清单定义冻结。
3. B/C 使用相同的服务商、模型和基础策略。研究会话期间不能保存设置或获取模型。C 纠正仅当前试次内存有效。切条件/任务、切聊天/丢标题、暂停/丢窗口/采集进程退出均废弃候选并中断试次；同聊天恢复也必须显式重新开始。
4. 结束时确认任务结果，并针对界面显示的 generation_id/candidate_index 回答该候选有无错误及最终实际内容（原样采用/修改后采用/未采用/未知）。新生成清空旧归属，未选候选或修改后采用的错误采纳记未知；指标明确叫“自报错误采纳率”。**复制、填入、选择不等于发送、采纳或成功**。
5. 本地事件 schema 2 记录匿名编号、任务 case_id/版本/清单摘要/难度/组/split、实际 block/position、稳定 profile、轮次候选关联、时间与结果；可导出 CSV。默认不存聊天/标题/截图/密钥/端点/实际模型自由文本/模型原始回复/完整候选/纠正原文。模型服务仍接收生成所需文本，需告知。

日志失败只提示、不阻断操作。数据不加密、不上传，退出不自动删除，重启不恢复研究。profile 是受控参数和 MODEL/REV 登记编号规范 JSON 的稳定 SHA-256，session_start 包含白名单登记；不包含 key/base_url/模型自由文本或其摘要。研究者必须维护实际模型版本与编号一对一对照并核对配置；指纹不证明服务端身份，程序无法检测换模型却沿用旧编号。量表、盲评和最终文本另行授权收集。

## 离线 synthetic 评估

从仓库根目录执行；不联网、不需要模型 SDK 或密钥：

```shell
python -m tools.evaluate --input tests/fixtures/synthetic-events.jsonl --tasks tests/fixtures/synthetic-tasks.json
python -m tools.evaluate --input tests/fixtures/synthetic-events.jsonl --tasks tests/fixtures/synthetic-tasks.json --csv research-data/synthetic.csv --output research-data/synthetic-metrics.json
```

第二条命令前请自行创建 `research-data` 目录。也可用 `python -m tools.synthetic_demo --output research-data/demo.jsonl` 创建同一确定性演示（拒绝覆盖已有文件）。固定样本每行均 `synthetic: true`，只有 4 个虚构试次，用于验证成功/失败/中断/缺失分母，不代表模型性能或真实参与者。

CLI 校验 schema、任务/轮次归属、profile 摘要、顺序、匿名字段和 synthetic 隔离，输出指标分子/分母及 QC：实际顺序、order_deviation、未闭合会话/试次/生成。sequence 缺口明确报错退出 2，不当完整数据；未给 `--tasks` 明示清单未核验。schema 1 不猜测升级。空分母为 `null`；正式 120 例仍只是收集计划，未用 synthetic 充数。清单字段格式见研究协议。

## 测试

在 Python 3.10–3.12 下可直接运行标准库离线回归测试。

```shell
python -m unittest discover -s tests -v
python -m compileall -q core app main.py tools tests
```

CI 在这三个 Python 版本运行离线测试，Windows 发布构建也在打包前运行该套件。[Windows 手工验收步骤](docs/KICKOFF.md#windows-手工验收)覆盖实际采集、焦点、界面和打包。

## 项目结构

| 路径 | 用途 |
| --- | --- |
| `main.py` | 启动界面和采集子进程，按会话维护上下文并触发分析 |
| `app/capture.py` | 查找微信窗口、截图和定位消息区域 |
| `app/ocr.py` | 本地 OCR、发言人分类与消息去重 |
| `app/worker.py` | 截图及 OCR 子进程 |
| `app/overlay.py`、`app/debugwin.py` | 悬浮窗、设置和识别调试视图 |
| `app/fill.py` | 使用剪贴板把候选填入输入框，不发送 |
| `app/settings.py` | 保存配置及读取密钥 |
| `core/engine.py` | 判断、起草和排序流程 |
| `core/judge.py` | 语言模型判断、JSON 格式及原文引用校验 |
| `core/research.py`、`core/evaluation.py` | 研究状态机、白名单日志、校验、CSV 和缺失感知指标 |
| `tools/evaluate.py`、`tools/synthetic_demo.py` | 无网络评估 CLI 与明确 synthetic 的演示 |
| `core/providers.py`、`core/llm.py` | 语言模型服务配置与接口调用 |
| `core/questions.py`、`core/draft.py` | 判断问题、起草提示词与候选过滤 |
| `tools/`、`probe/` | 界面预览、端到端示例及开发探针，不属于日常运行流程 |

## 打包

在 Windows 上双击 `build.bat`，或执行：

```powershell
python -m pip install -r requirements.txt pyinstaller
pyinstaller --noconfirm --clean jev.spec
```

产物位于 `dist\jev-chat-windows\`。这是 PyInstaller 的 onedir 构建，运行时需要保留整个目录。`.github/workflows/release.yml` 使用 Windows runner 在 `v*` 标签推送时构建压缩包；手动触发工作流只生成构建 artifact。

## 已知限制

- OCR 依赖微信当前界面的像素布局、气泡颜色和字体。界面缩放、主题或微信版本变化可能影响识别。
- 会话按 OCR 读到的精确标题区分。显示标题相同的两个联系人无法可靠区分，群人数等显示标题变化可能建立新会话。
- 群聊发言人名漏识时可能不显示姓名。可见气泡之间缺少连续重叠时会重新同步，期间可能跳过建议。例如首次打开一个空聊天时，收到第一条消息也可能只建立基线。
- 候选经过解析与过滤后可能少于三条。模型判断和回复都需要人工确认。
- 聊天上下文与建议只保存在进程内存中，退出后不恢复。关闭悬浮窗即退出程序，目前没有系统托盘。
- Windows 10 的窗口采集提示黄框由系统显示；暂停采集后会消失。
- 离线测试与打包不覆盖用户电脑上的真实微信窗口、截图识别、焦点和填入。请先在文件传输助手等测试会话中核对，仍需人工确认发送。

## 项目来源

应语基于 [jev-chat-windows](https://github.com/jev-chat/jev-chat-windows) 二次开发。上游版权和许可信息见 [NOTICE](NOTICE) 与 [LICENSE](LICENSE)。
