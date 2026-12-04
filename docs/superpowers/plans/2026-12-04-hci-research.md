# 执行计划（2026-12-04）

1. 阅读 README、核心管线、设置、overlay、采集与测试；先跑原有 26 项离线测试。
   - 已完成：26 tests / OK，0.192 秒；分支 codex/reliability-fixes。
2. 增加通用 judge 和严格出处验证，默认配置改用 LLM，保留 Jev 路径与时限/取消机制。
3. 增加独立研究状态机、显式 opt-in、A/B/C、冻结配置、试次生命周期、白名单日志。
4. 将状态机接入主调度与 Qt：条件变化废弃候选，A 禁模型，C 解释/纠正，独立任务结果确认及 CSV 导出。
5. 增加离线校验/指标 CLI、synthetic 样本、研究协议与 README。
6. 回归覆盖解析/失败/无 Jev、条件切换/A、日志隐私/失败、分母/缺失和既有可靠性。
7. 运行全套离线测试、编译检查、synthetic CLI；审查 diff，记录实际结果与未完成验收。

## 验证策略

使用标准库 unittest 与 mock，不读取真实凭据、不发模型请求、不安装软件。Qt 若本机依赖不可用则仅做离线行为测试和编译检查，不能视作 Windows 实机通过。所有生成耗时包含失败等待；中断试次不强行填零或视作成功。工具可运行不等于研究已执行。

## 执行完成记录

- 步骤 2–6 已落实：通用 judge、Jev 可选设置、研究状态机/Qt 入口、冻结配置、试次日志/CSV、离线 CLI、synthetic 固定样本、研究协议。
- 原 26 项保留；其中原 Jev 专项显式指定 judge_backend=jev，断言未削弱。新增 32 项，总计 58 项通过。
- 最终验证：`python3 -m unittest discover -s tests -v` → 58 tests / OK（0.264 秒）；编译检查退出 0；synthetic CLI 和 CSV/JSON 导出退出 0；`git diff --check` 退出 0。
- 额外模块自测：engine、draft、providers 通过；未运行需要真实 SDK/密钥或 Qt 的在线/界面入口。
- 已有 capture/fill/ocr/worker/llm/jev_client 文件未修改，原有可靠性回归全部通过。
- 本机 macOS 的 python3 为 3.9.6；没有可用的 Python 3.10–3.12 命令、Qt 或模型 SDK。CI 继续声明 3.10–3.12，新增编译/CLI 检查，但远端 CI 未执行。
- 未推送、发布、安装软件、写入开发密钥或运行真实模型调用。真实数据 0、真实被试实验未执行，Windows 实机和打包未验收。
- 详细交付清单与限制：同目录上两级的 HCI_VALIDATION_2026-12-04.md。

## 合并必修修订

1. 严格任务清单、任务选择与 case/版本/难度/实际区块位置；任务 baseline goal/style 冻结，C 仅覆盖本试次。
2. 稳定受控 profile 指纹及 MODEL/REV 人工登记关联，敏感自由文本不写入、不作哈希。
3. clear_capture 清标题前中断研究，覆盖暂停换聊恢复/同聊恢复/child dead/晚到生成和 copy/fill。
4. outcome 绑定 generation_id/candidate_index 与最终实际内容自报；先错误后纠正不得混归属。
5. QC 输出实际顺序、order_deviation、未闭合会话/试次/生成；sequence 缺口明确拒绝；协议不把目标/语气纠正说成 OCR/事实纠错。
6. 实现与文档完成后统一执行 unittest、compileall、synthetic CLI（含清单核对）、diffcheck；仅失败时修复重测。58 项为前一轮历史结果，不代替本次验证。

完成结果：上述 1–5 已实施；统一验证首次全部通过，78 tests / OK（0.320 秒），compileall/CLI/diffcheck 退出 0。本轮新增 20 项，不削弱原 26 项兼容断言及取消/期限覆盖。synthetic 4 试次任务清单核验 true，实际 A→B→C，顺序偏离和三类未闭合均为 0；异常路径由新增回归验证。详细命令与仍待 Windows/真实实验验证项目见验收记录最终节。未提交或推送。