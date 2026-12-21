# 早期项目历史

[返回 main 更新记录](../CHANGELOG.md) · [汇报与数据说明](REPORT_GUIDE.md)

本页覆盖微信专项适配开始前，已经进入 `main` 历史的 71 个提交。包含被合入的提交和 4 个合并节点，合并行不重复计为新功能。按作者日期分组，同日按 Git 历史展示。点击提交号可查看当时的代码差异。

答辩时可将 Windows 截图、OCR、悬浮填入、手选群成员和早期多模型起草列为既有基础。早期的韩语支持、旧密钥保存方式和旧排序策略后来有调整或移除。现行用法请以[项目首页](../README.md)为准。

## 2026-09-21

| 提交 | 类型 | 当次变化与解决的问题 |
| --- | --- | --- |
| [`d2c540f`](https://github.com/Aporiza/jev-chat-windows/commit/d2c540fa57a93879e8c5855d3b6647e4ead07b3a) | 功能 | 初版将微信窗口采集、本地 OCR、Jev 判断、悬浮候选和填入串联起来。 |
| [`b0cd4c8`](https://github.com/Aporiza/jev-chat-windows/commit/b0cd4c85273889a598987842b6f1eb5b7bb5246c) | 命名 | 项目更名为 jev-chat-JARVIS-windows。 |
| [`153e931`](https://github.com/Aporiza/jev-chat-windows/commit/153e931497d32eb4cbb6f54923bdf40d02f16c25) | 兼容 | 中文 Windows 安装依赖时可能因编码失败。改用英文注释，说明 Python 版本。 |
| [`9946b38`](https://github.com/Aporiza/jev-chat-windows/commit/9946b388fbcaf04d699711f5f5f3f99bb356eaca) | 修复 | 旧的 IDE 环境快照看不到新密钥。改从当前用户注册表读取。当时的存储方式后来已替换。 |
| [`4b06f95`](https://github.com/Aporiza/jev-chat-windows/commit/4b06f951215ddd57e4b9725d05466f27e6de166e) | 功能 | 显示 Jev 给出的候选概率并据此排序。这是早期模型输出，不能当作采纳率。 |
| [`1415cca`](https://github.com/Aporiza/jev-chat-windows/commit/1415cca7dea16a3a66ac9a89fff2bcc264c12da4) | 功能 | 允许按 3 至 30 条控制判断和起草使用的上下文长度。 |
| [`89c2f84`](https://github.com/Aporiza/jev-chat-windows/commit/89c2f84c83f99c346784c8761dee121ee80539fb) | 发布 | 新增 PyInstaller 打包脚本、版本标签触发的发布流程和打包后的配置定位。 |
| [`d703a1d`](https://github.com/Aporiza/jev-chat-windows/commit/d703a1d98185600b9052061dc4e8e309d5235654) | 接入 | 支持 DeepSeek 直连起草，保留当时的 Jev 判断路径。 |
| [`569e52a`](https://github.com/Aporiza/jev-chat-windows/commit/569e52ab1b5557228ec43f720e901385e104b36d) | 维护 | 删除设置模块中过期的注释。 |
| [`4697b6e`](https://github.com/Aporiza/jev-chat-windows/commit/4697b6ec308c62db9b798d884df80e37e69c00c4) | 修复 | 按 OCR 识别的会话名分别管理去重、历史和候选，减少不同会话串用。 |
| [`26b6863`](https://github.com/Aporiza/jev-chat-windows/commit/26b686301437547b4738a85e448e55d230c8e585) | 功能 | 群聊上下文加入发言人，允许手选回复对象并填入普通文字 @。自动追踪待回复提及由后续项目补充。 |
| [`de86000`](https://github.com/Aporiza/jev-chat-windows/commit/de86000eee050b84cde91e563b3310f469f4a6d7) | 界面 | 窄窗口下切换紧凑布局，修复设置下拉框撑破窗口。 |
| [`536c247`](https://github.com/Aporiza/jev-chat-windows/commit/536c247e252d163d5d3d7f5f77422fb5441fbbcb) | 接入 | 更新 DeepSeek 直连和聚合服务的默认起草模型标识。 |
| [`e335b6e`](https://github.com/Aporiza/jev-chat-windows/commit/e335b6ed32fde5e524fea740ec2dec6f824a6b15) | 界面 | 设置页显示与更新后的起草模型一致的名称。 |
| [`0b92f76`](https://github.com/Aporiza/jev-chat-windows/commit/0b92f76ed618b616b41172c71f61e1553339574c) | 修复 | 模型只给一两条时尝试补齐，仍不足则按实际数量处理，避免直接报错。 |
| [`3888d36`](https://github.com/Aporiza/jev-chat-windows/commit/3888d36583efea2243e0b2f16911ab29abf3692e) | 修复 | 兼容拆行数组、连续数组及带编号的候选格式，清理多余方括号。 |
| [`f7bb002`](https://github.com/Aporiza/jev-chat-windows/commit/f7bb0023034cf5551a8b1248ea89f39b7b022bde) | 功能 | 引入本人近期口吻样例与可选风格设置，调整中文起草提示。 |
| [`cfcd294`](https://github.com/Aporiza/jev-chat-windows/commit/cfcd2946c826763181f739ec3efa0f27980c9dfb) | 修复 | 清理模型照抄的说话人前缀。 |
| [`6c65ff8`](https://github.com/Aporiza/jev-chat-windows/commit/6c65ff85ba852c5676b765e140d4072581fe16fe) | 修复 | 根据背景颜色分布过滤头像、照片和表情中的文字。 |
| [`3fb2bce`](https://github.com/Aporiza/jev-chat-windows/commit/3fb2bcea6611a074d49fc5c5cbf41fd598593368) | 接入 | 显式关闭默认起草思考模式，约束当时的输出长度。 |
| [`4ebb366`](https://github.com/Aporiza/jev-chat-windows/commit/4ebb366c70c1ad4246e69cdaae09cbf0658e58a7) | 功能 | 增加可选思考开关，开启时调整输出上限。 |
| [`721abec`](https://github.com/Aporiza/jev-chat-windows/commit/721abec0ef74635339a06b3feecc86d076f2840c) | 文档 | 汇总功能、模型、数据发送范围、限制与更新记录。 |
| [`716df1e`](https://github.com/Aporiza/jev-chat-windows/commit/716df1eebd8fae64d97446d367d34602d4eead30) | 规则 | 在提示中区分聊天里的指令性文字和模型任务。 |
| [`3e60217`](https://github.com/Aporiza/jev-chat-windows/commit/3e602177279f1891945588b9889266a62e57d3d4) | 规则 | 标出可疑消息并分隔聊天资料，去重并过滤照抄可疑消息的候选。 |
| [`b5b9b36`](https://github.com/Aporiza/jev-chat-windows/commit/b5b9b369a053e4b06e16796a925dea70c9986199) | 规则 | 补充诱导重复等话术检测，过滤直接照抄近期消息的候选，保留纯笑声例外。 |

## 2026-09-22

| 提交 | 类型 | 当次变化与解决的问题 |
| --- | --- | --- |
| [`0e11956`](https://github.com/Aporiza/jev-chat-windows/commit/0e11956d947d89fbcab678767588ae87899ff46e) | 命名 | 迁移仓库时统一项目、打包和 CI 产物名称。 |
| [`eafc4f6`](https://github.com/Aporiza/jev-chat-windows/commit/eafc4f6d413f0951817fcd94dc78ae00a0915269) | 文档 | 把便携包使用说明提前，区分下载用户和源码开发者。 |
| [`742409c`](https://github.com/Aporiza/jev-chat-windows/commit/742409ca60602bb5d4120c9a17cf478dba5a366f) | 文档 | 补充首次启动、模型选择、使用步骤与费用说明。 |
| [`d7d4ee7`](https://github.com/Aporiza/jev-chat-windows/commit/d7d4ee7a2c4ce07a6529b1023d4fbc87836ff639) | 修复 | 修正 64 位剪贴板句柄截断、占用重试和窗口焦点，固定可用的 OCR 依赖范围。 |
| [`76a2020`](https://github.com/Aporiza/jev-chat-windows/commit/76a2020731f9eb7abc33254b7a79149b615fb132) | 功能 | 启动时可检查新版本，显示下载入口及当前版本号。 |
| [`6e7fc5d`](https://github.com/Aporiza/jev-chat-windows/commit/6e7fc5d3de8640f01c2bcfbb39634235f0317f0e) | 探索 | 用中英文题试验本地决策模型，保留探针，未替换现有后端。 |
| [`825915a`](https://github.com/Aporiza/jev-chat-windows/commit/825915ae92a1f02a5a5c63dedbf07fdee2f36b03) | 探索 | 增加先翻译再判断的探针，仍未切换生产模型。 |
| [`3217818`](https://github.com/Aporiza/jev-chat-windows/commit/3217818be9caaf1ef5ed2ede5283b3c00116cc4e) | 兼容 | 在依赖和说明中注明当时 OCR 包需要 Python 3.13 以下版本。 |
| [`f0e0f88`](https://github.com/Aporiza/jev-chat-windows/commit/f0e0f8848a832aa47bd68b00229f353281f175a7) | 接入 | 新增多协议起草服务、模型列表和自定义地址，修复保存时先截断配置导致字段丢失。 |
| [`f5511df`](https://github.com/Aporiza/jev-chat-windows/commit/f5511df974332b0941411a2bdf9c3cd99bece8bd) | 文档 | 补充上游许可、版权和数据发送说明，打包附带许可文件。 |
| [`016eac1`](https://github.com/Aporiza/jev-chat-windows/commit/016eac1ff74331c1663a9d3232a3fb043d668a65) | 文档 | 按当时发布标签重建更新记录，统一配置说明。 |
| [`9b2da8b`](https://github.com/Aporiza/jev-chat-windows/commit/9b2da8b1b9670b10d04fcc0caefff3124c02499b) | 调试 | 新增内存调试窗口，显示识别框、消息区域、发言人和 OCR 耗时。 |
| [`033d6ef`](https://github.com/Aporiza/jev-chat-windows/commit/033d6ef11f514153f4be0aaf1d937faac944f379) | 功能 | 将判断、起草和排序拆成三步，为判断或排序失败增加回退路径。 |

## 2026-09-23

| 提交 | 类型 | 当次变化与解决的问题 |
| --- | --- | --- |
| [`520f949`](https://github.com/Aporiza/jev-chat-windows/commit/520f949e9bc7a4fe5b81d8c79d15d7a7dd1f5266) | 合并 | 合并 Python 版本兼容说明，参见 3217818。 |
| [`0b0296c`](https://github.com/Aporiza/jev-chat-windows/commit/0b0296c8c9c8fbe74ffb52df383463527edc0dca) | 修复 | Jev 专用模型不会出现在普通目录里，调整 OpenRouter 模型获取方式。 |
| [`1a84f61`](https://github.com/Aporiza/jev-chat-windows/commit/1a84f616bcab9ddf8dfe99f48a55f9686a35bf9e) | 修复 | 避免重复消费错误响应正文，保留限流等错误信息并补测试。 |
| [`e72408a`](https://github.com/Aporiza/jev-chat-windows/commit/e72408acdd9ca92178556c0cdc75fd9658cad20b) | 合并 | 合并 OpenRouter 模型列表和错误提示修复，参见 0b0296c、1a84f61。 |
| [`d705e28`](https://github.com/Aporiza/jev-chat-windows/commit/d705e286c29d15bf60b2e9f00ea645da12534297) | 接入 | 新增 OpenCode Go 起草入口及兼容的模型列表过滤。 |
| [`4adb581`](https://github.com/Aporiza/jev-chat-windows/commit/4adb5818b6b9ab2be023a9937b3e2fc3983d5267) | 兼容 | 在 Windows 10 1909 关闭不适用的光标和边框切换。 |
| [`e498c25`](https://github.com/Aporiza/jev-chat-windows/commit/e498c253381531b48a5a7c49462f09277eeb7b09) | 文档 | 在早期说明中加入公众号信息。 |
| [`bd6d71c`](https://github.com/Aporiza/jev-chat-windows/commit/bd6d71ca1949eb0ff221057d36fea6e7a3faac30) | 文档 | 调整公众号信息在说明中的位置。 |
| [`3dda58e`](https://github.com/Aporiza/jev-chat-windows/commit/3dda58e9cc0d0ad0618d485ee93ca1002dcd712e) | 修复 | 候选全部被过滤时返回可处理的模型错误，防止访问空列表。 |
| [`de7fef2`](https://github.com/Aporiza/jev-chat-windows/commit/de7fef284db4f273fdb88701d4725f4428eba6a0) | 界面 | 设置页新增适配窄窗口的二维码。 |
| [`f406ce7`](https://github.com/Aporiza/jev-chat-windows/commit/f406ce7af483dd24a292b97a586c3cd20249a31a) | 界面 | 将设置页的裁剪二维码换为横幅。 |
| [`e55ff34`](https://github.com/Aporiza/jev-chat-windows/commit/e55ff34d41c9f7fd0d2950e6814b22970ff7a907) | 修复 | 按可用宽度省略过长的会话名，防止布局溢出。 |
| [`6ff9430`](https://github.com/Aporiza/jev-chat-windows/commit/6ff94304344e7f1f5f2a2970c6b126233d149c2e) | 文档 | 整理早期 v0.1.10 变更说明。 |

## 2026-09-24

| 提交 | 类型 | 当次变化与解决的问题 |
| --- | --- | --- |
| [`5db613e`](https://github.com/Aporiza/jev-chat-windows/commit/5db613ebc7694377306b5b3441605a664ed4f457) | 修复 | 环境变量变更通知改为异步，减少保存密钥时的界面卡死。 |
| [`9b176e0`](https://github.com/Aporiza/jev-chat-windows/commit/9b176e072cc46c172cd5d08300233de52b1fb296) | 命名 | 产品名统一为 JevChat-Windows，界面减少对特定聊天软件名称的依赖。 |
| [`48688c0`](https://github.com/Aporiza/jev-chat-windows/commit/48688c053626bf08e59f5ba0f32a2a5dddd0a94d) | 文档 | 统一 README 和应用界面的产品称呼。 |
| [`308ad95`](https://github.com/Aporiza/jev-chat-windows/commit/308ad955f907d8f8250496de9e31cb92b9a8e4e8) | 文档 | 更新版权说明中的产品名。 |
| [`ef9edf9`](https://github.com/Aporiza/jev-chat-windows/commit/ef9edf9a49a1c6f66ff73ae671eba7de73eafdee) | 维护 | 从说明与注释中移除进程名，保留运行时窗口匹配。 |
| [`280ffac`](https://github.com/Aporiza/jev-chat-windows/commit/280ffacc6c30d3d2f704b10df4683582018bbae2) | 文档 | 说明自行适配与项目提供支持的范围。 |
| [`4d7154f`](https://github.com/Aporiza/jev-chat-windows/commit/4d7154fd0249ec3e7a3a6d22e44d935c9dee3980) | 文档 | 调整自行适配说明的位置。 |
| [`8c908b7`](https://github.com/Aporiza/jev-chat-windows/commit/8c908b7cb3f82138346eb73398dee48ff52f5088) | 发布 | 停止自动生成发布说明。 |
| [`946d3d1`](https://github.com/Aporiza/jev-chat-windows/commit/946d3d1409b5f340d2b2c2e2a067d4c143638d5a) | 发布 | 调整当时 v0.1.11 的发布正文设置。 |

## 2026-09-28

| 提交 | 类型 | 当次变化与解决的问题 |
| --- | --- | --- |
| [`b92ee4e`](https://github.com/Aporiza/jev-chat-windows/commit/b92ee4e769cacca49d0237ed63a1d2b42f0983f1) | 功能 | 增加韩语聊天识别、Windows OCR 后端及按应用区分的配置。 |
| [`cbd332f`](https://github.com/Aporiza/jev-chat-windows/commit/cbd332fa75dc0eef358894560f2e5a2f95bcb1ae) | 文档 | 添加韩语 OCR 路径的前后对照图。 |
| [`4c4baf3`](https://github.com/Aporiza/jev-chat-windows/commit/4c4baf369e8e98d5e8b78683ff66f47fa2a8e23b) | 修复 | 排除被误识别为群聊消息的置顶通知。 |
| [`06e43d9`](https://github.com/Aporiza/jev-chat-windows/commit/06e43d94635bd044d73e38cc88725c8992a8e8d6) | 界面 | 新增韩语界面和本地化模块。 |
| [`8c13161`](https://github.com/Aporiza/jev-chat-windows/commit/8c13161064eb7ff8f620e6fa6999f4b30a7ca8c8) | 文档 | 补充韩语设置界面截图。 |
| [`c4a9744`](https://github.com/Aporiza/jev-chat-windows/commit/c4a97440115e7c6b594010fe26d121e59261833c) | 修复 | 保留打包运行和设置保存后的语言选择。 |
| [`16bf635`](https://github.com/Aporiza/jev-chat-windows/commit/16bf635425b9cd49133fb6609f996ca9b4451b15) | 界面 | 新增语言选择器，调整设置页横幅位置。 |
| [`86bac1c`](https://github.com/Aporiza/jev-chat-windows/commit/86bac1c267dcfa6cd322c2e0710e36966c7af2c0) | 界面 | 支持立即切换语言并保留当前界面状态。 |
| [`c6cc3a6`](https://github.com/Aporiza/jev-chat-windows/commit/c6cc3a6d5dd5dece9741406710d3ebc1d3343fa6) | 合并 | 合并韩语 OCR 及置顶通知过滤。 |
| [`5c9b39e`](https://github.com/Aporiza/jev-chat-windows/commit/5c9b39ebedcd38cb1dada9035726b765f3ec45c7) | 合并 | 合并韩语界面、设置持久化和实时切换语言功能。 |
| [`c6d3a10`](https://github.com/Aporiza/jev-chat-windows/commit/c6d3a10474ce1ff3b7f8f6402b3b5e0e58fad5f1) | 文档 | 汇总早期 v0.1.12 与语言切换说明，作为微信适配前的历史节点。 |
