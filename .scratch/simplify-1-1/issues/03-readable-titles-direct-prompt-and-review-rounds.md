# 03：可读车道标题、提示词直传、`review` 两轮封顶与裁决词解析

Status: resolved

**前置阻塞：** 工单 02（彻底移除自动台账与会话归属注入链）

**依据：** [总规格书](../spec.md)（实施决策 3、4）、[ADR 0005](../../../docs/adr/0005-simplify-routing-review-triage-and-drop-telemetry.md)（决策 3、4）

**建设内容：** 彻底改善 Codex 车道会话可读性、提示词传递链路与审查两轮收敛机制。将待处理文件名与 `[车道]` 会话标题解耦，放宽显式标题校验并在省略时从任务目标首行自动提取可读中英文短语；删除未使用的提示词长度判定死函数和临时提示词文件读写往返，直接通过内存标准输入传参，并修正无效规格回执误报默认配置的问题；在派发层基于既有已完成回执实现 `review` 续审两轮封顶与第二轮标记注入，同时放宽审查首行裁决词解析并确保 `Rare` 章节不污染发现计数。

## 验收标准

- [x] 显式 `title` 校验仅要求非空单行（禁止换行与 Unicode 行/段分隔符）、最多 `80` 个 Unicode 码点，允许数字、标点、符号、中文与英文；MCP 工具的 `title` 描述明确说明其用于会话列表可读显示。
- [x] 省略 `title` 时自动从任务目标提取首行可读短语（识别场景包装中的独立 `## Task Objective` 节，剥离行首 Markdown 标题与列表前缀、保留中英文、按码点截断至最多 `40` 码点含省略号）；无论经由派发器还是直接调用运行器，`[车道]` 首行均不再出现带时间戳或随机十六进制的文件名，而待处理文件名仍保持 ASCII 安全与防冲突。
- [x] 未使用的提示词长度判定死函数与临时提示词文件写盘读回删除往返已移除，提示词直接经标准输入发送给 Codex；大于阈值的大差异临时文件清理机制保持正常。
- [x] 运行器初始状态将 `mode`、`model`、`modelRequested`、`modelUsed`、`effort` 置为 `null`，并在规格校验前记录原始 `scene` 与 `mode` 字符串，使报告模式规格在 `spec_invalid` 时不再误报为实现模式或默认模型。
- [x] 针对 `scene === "review"` 且传入 `resume_session_id` 的派发，在收集差异与删除旧回执之前扫描既有回执目录，仅统计已完成（`error_class === "complete"`）且同会话的 `review` 回执：已有 `1` 轮时自动在目标前注入独立的 `=== Round 2 ===` 行；已有 `2` 轮时直接拒绝派发并提示交用户裁决，不生成待处理文件且不删旧回执；失败或 `spec_invalid` 回执不消耗轮数；不引入独立轮次状态文件或文件锁。
- [x] 审查裁决解析读取第一条非空行，接受裸词或完整配对加粗（`**ACCEPT**`、`**ACCEPT-WITH-REWORK**`、`**REJECT**`），拒绝不配对星号与夹带多余文本的行；遇到 `Rare` 或 `罕见` 章节标题时重置计数分类且不新增 `rare_count`。
- [x] 跨入口进程边界测试（CLI、MCP、运行器）与 Windows 原生生命周期测试全量通过。

## Comments

- **2026-12-12**：通过 Codex `scene=work`（回执 `36212bebd395b56485486871595c1be38b94c4abf48dab9d41f61bb604818bef`，会话 `01a26bd7-d923-7991-a935-00a92fb36c8b`）完成并核验：
  - `runner-common.mjs` 放宽 `validateTitle`（非空单行、80 码点）、新增 `deriveTitle`（跳过场景头与 `=== Round 2 ===`、剥离 Markdown 前缀、40 码点截断）、删除 `shouldUsePromptFile`，并更新 `parseReviewFindings`（首个非空行裸词或配对加粗裁决、识别 `Rare`/`罕见` 重置计数且不新增 `rare_count`）。
  - `run-codex.mjs` 初始状态五字段置 `null` 并在 `normalizeSpec` 前记录原始 `scene`/`mode`；移除 `writePromptFile`/`removePromptFile` 改由内存 `Buffer` 直传 `stdin`（保留大差异临时文件清理）。
  - `dispatch.mjs` 先从用户目标计算 `effectiveTitle` 解耦于 ASCII 文件名，并在 `collectReviewDiff`/删旧回执/写待处理文件前统计同会话已完成 `review` 回执实现 1 轮注 `=== Round 2 ===`、2 轮拒单；`mcp-server.mjs` 为 `title` 补充会话列表说明。
  - 已验证：四份脚本 `node --check` 退出码 `0`；`test_runner_contract.py`（28/28）、`test_runner_lifecycle.py`（含 `case_direct_prompt` 不可写 `TMPDIR` 大 UTF-8 直传，退出码 `0`）、`test_dispatch.py`（6/6）、`test_mcp_server.py`（3/3）全过。
- **2026-12-12（Windows 原生实测补录）**：通过 `node.exe` 在真实 Windows 运行时执行 `test_runner_lifecycle_windows.cjs` 3/3 通过（inherited 2447ms / timeout 1023ms / hang 2666ms，退出码 `0`）。
