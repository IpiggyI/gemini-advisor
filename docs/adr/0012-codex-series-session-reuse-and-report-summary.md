# 0012 — 评审续用会话，GPT 按系列选最新型号，停用 Codex Advisor，执行报告进入摘要

- **Status**: accepted（2026-12-28 椰椰批准方案，并选定场景默认写系列名）
- **Date**: 2026-12-28
- **影响范围**:
  - 脚本：`run-codex.mjs`、`dispatch.mjs`、`mcp-server.mjs`、`wait-receipt.mjs`、`runner-common.mjs`，新增 `codex-models.mjs`（与 `fable-advisor` 仓库的同名文件逐字节相同）；钩子 `receipt-reminder.py`。
  - 随包文字：判断卡、路由档案、`lane-preamble.md`、三份场景及 `docs/zh/` 孪生；`README.md`。
  - 协调件与测试：`AGENTS.md`、`CONTEXT.md`、`tests/`。
- **关联**: 修订 [ADR 0011](0011-four-swimlane-isolation-default-review-and-rework-cap.md) 的字符上限。来源是 `codex-advisor` 仓库 `.scratch/explorer-to-worker/handoffs/gemini-advisor.md`；`fable-advisor` 的 ADR 0055 采用同一设计。

## 背景

1. 后续轮次的评审常常新开会话。`agile` 仓库 2026-12-17 连续 11 次评审、`cc-usage` 仓库 2026-12-26 连续 6 次评审都没有续用。续用规则只写在路由档案里，普通派发不读它；评审完成时 `next_action` 为空。轮次只在续用时计数，所以新会话也收不到后续轮次的限制。
2. 本插件把 Codex 当执行端时，`codex-advisor` 的技能和钩子也会加载，两套编排规则同时出现。
3. 场景与档案写死 `gpt-6.3-astra`，换代要发版；不在已知表里的完整型号会丢掉默认强度。
4. 摘要的 `report_excerpt` 只取只读报告。交接说明重放 2026-12-26 的 15 份执行回执，15 份原报告都有 `GAPS`，摘要全部为空。
5. 执行者遇到契约里的错误前提时，旧规则让它做完不受影响的部分，可能在错误方向上继续。

## 决策

1. **评审完成时给出续用编号。** `next_action` 写明用哪个会话继续下一轮；第 3 轮起改为停下，把未解决的问题和选项交给用户。MCP、同步派发和异步等待用同一摘要，所以三处都有。
2. **续用保留原选择。** 完整型号和强度取自该会话最近的回执；派发时写了 `effort` 或完整型号，就按新的写法；换到另一个系列必须写完整型号，或者新开会话。
3. **只停用 `codex-advisor`。** 新建和续用都传 `-c plugins.codex-advisor@codex-advisor.enabled=false`，保留原生子代理和其他插件。
4. **GPT 型号写系列名。** 运行器用 `codex debug models` 取系列中版本号最大的可见型号。读不到目录、系列没有候选、强度不受支持或同时使用配置档时，以 `model_unresolved` 停下并写明可用项，不换档。完整型号原样传递。
5. **待验证假设可以由执行者推翻，既定前提不可以。** 判断必须推翻既定前提时，执行者立即停止并报告。
6. **摘要带执行报告，缺口在前。** 报告不超过摘要上限（8,000 字符）时原样给出；过长时把 `GAPS` 移到最前并完整保留，只截断其余部分并标明；报告缺失或没有 `GAPS` 一节时明确说出。
7. **强度改用 `--effort`，时长改用单调时钟。** 与 `fable-advisor` 一致。
8. **字符上限。** 只有 `lane-preamble.md` 由 370 改为 600，用来容纳决策 5 的新规则；这是椰椰 2026-12-28 批准的例外。其余各文件与合计 7,500 不变。
9. **随包文字按读者检查。** 椰椰 2026-12-28：「要站在“读者”的视角来评估」。判断卡、技能、场景的 `after` 和 `next_action` 由主会话的 agent 读，前言与场景正文由执行端读。每句话都要让它的读者不查别处就知道该做什么，不使用只在另一方文字里定义的词。
10. **收尾提醒只对没有回执的规格给重跑命令。** 回执文件确认不存在（`no_receipt`）时提供重跑命令；回执不可读、JSON 损坏或缺少 `error_class` 时标为 `invalid_receipt` 并指向回执路径（不给重跑命令）；其余有回执失败指向 `next_action`。通用提示补充：确认本会话旧规格已被后续完成规格替代时也可删除旧待办规格。`fable-advisor` 的 ADR 0056 决策 4 相同。
11. **随包文字与回执摘要按读者对齐（2026-12-28）。** 场景 `after` 随回执落盘并经 `formatReceiptSummary` 作为独立可空字段透传（旧回执兼容，同步 CLI 仍维持单条 `[Next]`）；摘要同时透传 `lane_finished_at` 与仍存在的所属 `pending_path`；截断的 `review` 摘要在 `report_note` 提示读 `receipt_path` 获取完整报告（含 `Rare`）；`nextReviewRound` 改为「若修复需要复审再续用」条件句（保留 ADR 0012 决策 1）；`model_unresolved` 按 `profile`、`catalog_unreadable`、`no_series_match`、`unsupported_effort` 四因拆分提示；`unexpected_diff` 提示先核实作者并保护无关修改；补齐 MCP 参数说明、CLI `--help` 与插件相对路径，删除 `swarm shell` 与 `tier 3 review` 残留，全量维持既有字符上限不变。

各场景的默认强度仍为 `medium`，不与 `fable-advisor` 统一。

## 已知缺口

- `-c` 在 Codex CLI 0.180.0 已标为弃用；`codex debug models` 是调试命令，输出格式没有稳定性承诺。Codex 升级后要复测这两处。
- 续用提示只能提醒，主会话仍可能新开会话。

## 复盘条件

- 有了提示后，后续轮次仍新开会话，2 次：考虑由派发器按评审范围识别上一轮。
- 某次 GPT 换代后，默认型号明显不合适：派发时用 `model` 写完整型号，再决定是否调整场景的强度。
