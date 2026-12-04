# 实施与离线验收记录（2026-12-04）

> 下列 58 项为首轮实现验收历史，不是 schema 2 必修修订的最终结果。合并修订验证结果在文末追加；本轮不重新查量表、不推送或提交。

## 环境与边界

工作目录 `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push`，分支 `codex/reliability-fixes`，基于 `bebd2ab` 已有可靠性修复继续实施。改动留在工作区，未提交、推送或发布。未安装依赖，未新增运行依赖，未使用开发工具密钥作为运行时模型配置。

本机 macOS，Python 3.9.6。探测未发现 Python 3.10/3.11/3.12 可执行命令，以及 PySide6、qfluentwidgets、openai、anthropic、google 模块。项目正式运行要求仍为 Windows + Python 3.10–3.12；当前结果仅证明这些标准库离线路径在本机可运行，不等于完整运行环境通过。

## 实际验证

以下命令在工作目录执行，无真实模型请求：

| 命令 | 实际结果 |
| --- | --- |
| 改动前 `python3 -m unittest discover -s tests -v` | 原 26 项 OK，0.192 秒 |
| 改动后 `python3 -m unittest discover -s tests -v` | 58 项 OK，0.264 秒（耗时随重跑略变） |
| `python3 -m compileall -q core app main.py tools tests` | 退出 0 |
| `python3 core/engine.py` | engine ok |
| `python3 -m core.draft` | draft._parse_three ok |
| `python3 -m core.providers` | providers ok |
| `python3 -m tools.synthetic_demo --output tests/fixtures/synthetic-events.jsonl` | 成功创建明确 synthetic 的确定性固定样本 |
| `python3 -m tools.evaluate --input tests/fixtures/synthetic-events.jsonl --csv .validation/synthetic.csv --output .validation/synthetic-metrics.json` | 退出 0；CSV/JSON 成功写入 |
| `git diff --check` | 退出 0 |
| 对 capture/fill/ocr/worker/llm/jev_client 的 `git diff --quiet` | 退出 0，原文件未改 |

新增 32 项覆盖：通用 judge 严格 JSON/非法枚举/重复字段/引用/索引、不生成置信度、失败保守回退、无 Jev、截止时间/取消、A 双层禁止模型、B/C 初始生成策略一致、配置冻结与纠正内存隔离、条件/聊天切换废弃候选、晚到操作跨试次隔离、opt-in、日志白名单/磁盘失败、指标分母/缺失、CSV/坏数据退出码、synthetic 重现与禁止混合、Qt 方法桩的获取模型/保存限制和复制事件。

原 Jev 回归仅补充显式后端参数，不删除原测试或削弱原断言。测试不使用真实凭据值；新模型测试全部传 dummy 并 mock 服务边界。Qt 方法桩不代表真实 Qt 信号/布局可用。

synthetic 指标核对：A 开始 1、B 开始 1、C 开始 2；C 缺失结果 1、生成失败 1。这些是人为固定的工具测试输入，不是参与者或模型表现，更不能报告为改进比例。真实语料收集数仍为 0。

CI 新增编译与 synthetic CLI 步骤，现有 3.10/3.11/3.12 matrix 保留；未推送，因此远端 CI 结果未知。

## 实际修改文件

### 管线与交互
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/core/judge.py`（新增）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/core/engine.py`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/core/questions.py`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/core/research.py`（新增）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/core/evaluation.py`（新增）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/app/settings.py`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/app/overlay.py`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/main.py`

### 工具、测试与 CI
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/tools/evaluate.py`（新增）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/tools/synthetic_demo.py`（新增）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/tools/demo.py`（在线旧示例说明与默认后端同步；未在线运行）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/tests/test_research.py`（新增）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/tests/test_reliability.py`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/tests/fixtures/synthetic-events.jsonl`（新增）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/.github/workflows/test.yml`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/.gitignore`

### 文档
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/README.md`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/docs/KICKOFF.md`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/docs/RESEARCH_PROTOCOL.md`（新增）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/docs/HCI_VALIDATION_2026-12-04.md`（本文，新增）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/docs/superpowers/specs/2026-12-04-hci-research-design.md`（新增）
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/docs/superpowers/plans/2026-12-04-hci-research.md`（新增）

本地 `.validation` 目录保存本次测试和 CLI 输出，已忽略，不属于研究真实数据。默认研究日志目录也已忽略。

## 明确未验收 / 研究限制

1. Windows WGC、DPI、实际微信布局、焦点与剪贴板、Qt 窗口信号/可访问性、仅填入不发送、PyInstaller 打包：均须实机执行清单。
2. 真实 provider/model SDK 兼容性、模型质量、真实响应延迟/成本、通用 judge 格式遵从性：未在线验证。来源和模型由用户选，不强制开发工具模型。
3. 引用只做逐字出处核对，无法证明推断正确；Jev 不返回同等引用时诚实显示无可核对证据。心理置信度没有生成；界面也不把服务概率包装成百分比推荐。
4. B/C 同策略不同界面，随机生成不保证完全相同候选；C 只纠正当前任务目标/语气。schema 2 使用稳定受控 profile 指纹；实际模型与 MODEL/REV 编号必须研究者核对，不能检测同编号下私自改模型。顺序偏离有 QC，不自动强制遵从。
5. 错误采纳与成功当前来自用户明确判断，不是专家真值。手工修改是自报次数；SUS/NASA-TLX、内容盲评、参与者映射及内容收集需另行授权与管理。
6. 日志未加密、退出不自动删除；写入失败只提示且可能形成缺失/坏尾行。严格校验拒绝损坏文件，不可当作完整数据。已发出的 SDK 请求在取消后可能仍完成，但不能恢复过期候选或计入下一试次。
7. 120 例（30 开发/90 冻结）只是方案；约 24 人先导尚未执行，正式样本量须先导后论证，无实证效果或提升比例。

## 合并必修修订实现（schema 2）

- 任务清单与任务选择：严格 ID/枚举、冻结清单哈希、case/版本/难度/组/split、实际 block/position；正式 120 清单须通过 30/90 校验。附带 4 例 synthetic 清单，不是正式样本。
- baseline goal/style/relationship 按任务统一定义，不沿用日常偏好。C 覆盖仅当前试次；暂停/采集死亡/丢窗口先废弃候选并 abort，再清标题；同聊天恢复也不自动续试次。
- 稳定 profile SHA-256 + 白名单登记写入 session_start；只记录受控 provider/protocol、MODEL/REV 编号、judge 和参数/策略，禁止原始模型/端点/密钥及其摘要。实际模型与编号人工登记的限制已写入协议。
- generation_id/candidate_index 绑定结果；未选、旧轮、修改后采用/未知均不算已知错误采纳。界面及 CLI 明确自报，不当专家真值。
- CLI 核验 task manifest（可选 `--tasks`）、profile 摘要、任务/轮次归属，QC 报实际顺序、偏离、未闭合会话/试次/生成；sequence 缺口明确拒绝。旧 schema 1 不猜测升级。

新增文件：
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/core/study.py`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/tests/study_support.py`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/tests/test_study_revision.py`
- `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/tests/fixtures/synthetic-tasks.json`

原有 26 项兼容测试保留，未削弱断言或取消/时限覆盖。合并修订后的测试、编译、synthetic CLI、diffcheck 统一执行后记入下一节。

## 合并修订最终验证结果

2026-12-04 在同一 macOS / Python 3.9.6 环境执行；合并修订首次统一验证全部通过，未因失败重测：

| 命令 | 实际结果 |
| --- | --- |
| `python3 -m unittest discover -s tests -v` | 78 tests / OK，0.320 秒；退出 0 |
| `python3 -m compileall -q core app main.py tools tests` | 退出 0 |
| `python3 -m tools.evaluate --input tests/fixtures/synthetic-events.jsonl --tasks tests/fixtures/synthetic-tasks.json --csv .validation/synthetic.csv --output .validation/synthetic-metrics.json` | 退出 0；CSV 与 JSON 导出成功 |
| `git diff --check` | 退出 0 |
| `git branch --show-current` | codex/reliability-fixes |
| 原 capture/fill/ocr/worker/llm/jev_client 的 diff 检查 | 未修改 |

本轮新增 20 项 regression，累计 78（原 26 + 前轮 32 + 本轮 20）。包括：清单严格 ID/未知字段/重复 JSON/30-90 数量校验，稳定 profile 与敏感字段隔离，生产状态机必须显式清单和登记，任务基线与跨任务纠正隔离，同任务 B/C 基线一致，跨生成结果归属/修改后内容保守未知/无选择未知，CLI sequence 明确错误、清单哈希核验、顺序偏离/未闭合 QC、CSV 关联字段，以及暂停换聊恢复/同聊恢复/child dead/无消息进程退出/晚到结果与旧 copy/fill。

固定 synthetic 仍只有 4 个虚构试次：清单核验 true，实际区块 A→B→C，order_deviation=0，order_deviation_blocks=0，unclosed_sessions/trials/generations 均为 0。失败/中断和缺失结果仍在演示内；偏离/开放生命周期由回归构造验证。固定样本由生成器更新为 schema 2，不是新增真实数据。正式 120 例校验测试只在内存构造，不写出或当作已收集语料。

日志结果在 `/Users/liu/Documents/ChatGPT/人机交互 2/jev-chat-push/.validation/tests.txt` 和同目录 synthetic 导出文件（git 忽略）。未启动在线模型、Qt 或 Windows 采集，未安装软件、提交、推送或发布；Windows/真实模型/真实被试验收限制不变。