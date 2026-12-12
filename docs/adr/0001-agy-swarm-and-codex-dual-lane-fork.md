# 0001 — 基于 fable-advisor fork 改造为 Antigravity 专用双车道插件 gemini-advisor

- **Status**: accepted（2026-11-16 椰椰确认仓库定位、双车道范围、首选机制与初版路由档案；GPT 型号部分由 [ADR 0002](0002-gpt-6.2-model-generation-update.md) 修订，Gemini 型号与内置编排清单由 [ADR 0003](0003-gemini-4-neon-and-orchestrator-neon.md) 修订；角色池、`agy` `swarm` 车道与 `route-gate.py` 由 [ADR 0004](0004-swimlane-workflow-native-agy-and-thin-mcp.md) 取代）
- **Date**: 2026-11-16
- **影响范围**:
  - 独立仓库 `gemini-advisor`，原生 Antigravity 插件位于 `plugins/gemini-advisor/`，版本 `0.1.0`。
  - `.agents/plugins.json`、`CONTEXT.md`、`AGENTS.md`、`README.md`、`docs/agents/*`、`docs/manuals/0.1.0.html`。
  - `plugins/gemini-advisor/` 下的 `plugin.json`、`hooks.json`、`assets/logo.svg`、`hooks/receipt-gate.py`、`hooks/route-gate.py`、`scripts/routing-profile.mjs`、`scripts/run-codex.mjs`、`skills/orchestration/*.md` 及 `docs/zh/` 对应孪生。
  - `tests/` 下全部 8 套自动化测试。
- **关联**:
  - Fork 自 `DannyMac180/fable-advisor` / `IpiggyI/fable-advisor`（基线 `6.6.0`），并参考 `IpiggyI/agy-hud` 的原生 Antigravity 插件封装规范。

## 背景

`fable-advisor` 原本面向 Claude Code 与 Cursor 双宿主设计，提供 `grok`、`codex`、`claude` 与 `handoff` 四条车道（Cursor 另有 `cursor` 车道），打包采用 `.claude-plugin/` 与 `plugin/hooks/hooks.json` 的 Claude Code 目录结构，并附带 `cursor-hooks/` 用户级安装器。

在 Google Antigravity（`agy`）上直接套用 `fable-advisor` 存在四个核心不匹配：
1. **多余车道噪音**：Antigravity 使用中不需要 `grok`、`cursor`、`claude` 子代理以及 `handoff` 车道，它们既污染技能正文，也让双 parser 与测试承担无关分支。
2. **原生打包契约差异**：Antigravity 原生插件要求插件根目录直接放置 `plugin.json` 与 `hooks.json`（不运行扩展 staging），且仅识别白名单内的顶层 manifest 字段；生命周期钩子的 `PreToolUse` 与 `Stop` 均以退出码 `0` 加 stdout JSON（`decision: allow|deny|continue`）与宿主通信，输入使用 camelCase 字段（`toolCall`、`modelName`、`transcriptPath`、`continuationActive`、`terminationReason`）。
3. **`agy` 车道的入口能力差异**：实测本机 Antigravity 暴露三种进程内/CLI 派发入口：
   - `invoke_subagent`：`Model` 参数仅支持 `inherit | flash_lite | flash | pro`，无法精确指定模型与 reasoning effort。
   - 原生 `swarm` 工具组（`swarm`、`post_message`、`read_board`、`swarm_wait`）：支持在 `add` 中显式传具体 `<model>-<effort>`（如 `gemini-4-hydrogen-high`、`gemini-4-hydrogen-xhigh`、`gemini-4-carbon-medium`、`gemini-4-carbon-high`），通过 `swarm{action:"models"}` 查询实时模型与配额，并原生支持 `workspace: "inherit" | "share" | "branch"` 与 `fork`。
   - 命令行 `agy -p`：支持 `--model`、`--effort` 与 `--conversation` 会话续接，但需要额外进程管理、运行标记与管道排空壳。
4. **模型体系与宿主内置编排重叠**：Antigravity 本家采用 Gemini 4 家族（`gemini-4-hydrogen`、`gemini-4-carbon`），同时宿主内置 `Orchestrator (Carbon)`（`gemini-pro-orchestrator`）与 `Orchestrator (Argon)`（`gemini-pro-orchestrator-argon`）模式，会在单会话内自动配对重模型规划与 `gemini-4-hydrogen` 执行，需要明确角色池精简范围、双车道填充表与内置编排兼容边界。

## 决策

1. **独立仓库与干净版本号。**
   - 在同级目录新建独立仓库 `gemini-advisor`，原生插件置于 `plugins/gemini-advisor/`，通过根目录 `.agents/plugins.json` 暴露；版本号从 `0.1.0` 起步，保持原 `fable-advisor` 工作区完全不动。
2. **严格双车道与模型池精简。**
   - 仅保留 `agy` 车道（Gemini 家族：`gemini-4-hydrogen` 固定 `[high, xhigh]`，`gemini-4-carbon` 固定 `[medium, high]`）与 `codex` 车道（GPT 家族：`gpt-6.1-sol`、`gpt-6-astra`）。
   - `explorer` 仅走 `agy` 车道（Gemini 家族）；`scripts/run-codex.mjs` 的 `implement` 模式服务 `worker`，`report` 模式仅服务 `advisor`。
   - 彻底移除 `grok` 车道（`run-grok.mjs` 及 Grok 文档/测试）、`cursor` 车道与用户级安装器（`cursor-hooks/`、`scripts/install-user-level.py`、`lanes-cursor.md`）、`claude` 车道（`agents/*.md`、`.claude-plugin/`、`lanes-claude-code.md`）、`handoff` 车道（`handoff-lane.md`）与 `lanes-other-hosts.md`。
   - 运行时状态目录统一迁至 `.gemini-advisor/{pending,running,receipts}/`。
3. **`agy` 车道在 `0.1.0` 优先采用原生 `swarm` 工具，保留 `run-agy.mjs` 作为可替换备选方案。**
   - 椰椰确定先行验证 `swarm` 方案的实用性：非同模派发必须在 `swarm{action:"add"}` 显式钉死 `<model>-<effort>`；`explorer` 与 `advisor` 强制 `workspace: "inherit"`；`advisor` 禁用 `fork`；并发 `worker` 强制 `workspace: "share"` 或 `"branch"`，且在 `kill` 前必须先合并提交；禁止对角色池成员就地调用 `swarm{action:"model"}`。
   - 若后续真实项目试用证实 `swarm` 消息板流转过重、交互效率低于预期，则再将 `agy` 车道切换为与 `run-codex.mjs` 同构的 `scripts/run-agy.mjs`（封装 `agy -p --output-format stream-json --model ... --effort ... --conversation ...`）。本版本不预先写入死代码。
4. **Antigravity 原生钩子、门禁与内置 `Orchestrator` 模式兼容。**
   - `plugins/gemini-advisor/hooks.json` 置于插件根目录。
   - `hooks/receipt-gate.py`（`Stop`）：检查 `continuationActive` 与 `terminationReason`，仅在 `.gemini-advisor/pending/*.json` 存在未完成回执且无新鲜 `.gemini-advisor/running/<sha256>.json` 时输出 `{"decision":"continue","reason":"..."}`。
   - `hooks/route-gate.py`（`PreToolUse`，正则匹配 `^(?:.*_)?(?:swarm|post_message)$`）：校验角色池成员命名（`explorer-*`、`worker-*`、`advisor-*`）、只读隔离与 `advisor` 禁 `fork`、首行 `Route:` 声明、`model` 归一化与 `routing-profile.md`（`## Antigravity candidates`）格内匹配、`same-model` 会话型号一致，以及单成员 `post_message` 的拨盘与历史 `add` 记录一致。
   - **内置 `Orchestrator (Carbon)` / `Orchestrator (Argon)` 兼容**：当主会话运行在这两种内置模式且用户未显式指定编排姿态时，Gemini 单流规划与实现交由宿主内置调度在主会话内直接完成（保持实现姿态），插件仅外派只读 `explorer`、带 `workspace: "share"` 或 `"branch"` 隔离的多写入者并发 `worker`、`crux`/`rescue` 档位的 `agy` `advisor` 以及跨厂 `codex` 车道；`route-gate.py` 禁止将两种 `Orchestrator` 作为三档角色池成员模型以防双层编排嵌套，并在主会话处于 `Orchestrator` 模式时拦截未设置 `share`/`branch` 的 `agy` 车道 `worker` `add` 与单成员 `post_message`。
   - `scripts/routing-profile.mjs` 与 `hooks/route-gate.py` 共享唯一表头 `## Antigravity candidates`，解析出 `{antigravity: {role: {tier: [dials]}}}`，由 `tests/test_routing_profile_parity.py` 保证双解析器一致。
5. **核定路由档案与跨厂评审默认顺序。**
   - 定位（从低到高，移除 `starter` 列）：Gemini 为 `midrange` = `gemini-4-hydrogen`、`premium` = `—`、`flagship` = `gemini-4-carbon`；GPT 为 `midrange` = `—`、`premium` = `gpt-6.1-sol`、`flagship` = `gpt-6-astra`。
   - 领域擅长点与车道默认顺序：`explorer` 独占 `agy` 车道（`mainstay: gemini-4-hydrogen[high]`、`crux: gemini-4-hydrogen[xhigh]`、`rescue: gemini-4-carbon[medium*, high]`）；前端 `worker` 优先 `agy` 车道，后端与复杂任务优先 `codex` 车道；`advisor` 的 `mainstay` 仅放 GPT 候选（`gpt-6.1-sol[medium*, high] › gpt-6-astra[low*, medium]`），Gemini 仅在 `crux`（`gemini-4-carbon[medium]`）与 `rescue`（`gemini-4-carbon[high]`）参与评审。多车道格平手与替换时，`worker` 按 `agy` 车道 › `codex` 车道，`advisor` 按 `codex` 车道 › `agy` 车道；若同格无剩余可用候选则停下向用户报告不可用，不自动升档。

## 未采纳

- **首版即用 `invoke_subagent` 作为 `agy` 车道。** 其 `Model` 枚举只有四档抽象档位，无法表达 `gemini-4-hydrogen[high]` / `gemini-4-carbon[medium]` 这类精确拨盘。
- **首版同时实现 `swarm` 与 `run-agy.mjs` 双后端。** 同时维护两套进程/消息板机制会引入无实测依据的复杂度与冗余测试；等 `swarm` 实测后再决定是否切换。
- **保留 `gemini-3.x` 系列、`gemini-4-argon`、`gpt-6-luna` 及 `starter` 定位列。** 椰椰确认移除旧代 `gemini-3.x`；`gemini-4-argon` 当前定价与 `gemini-4-carbon` 相同且定位重叠故一并剔除；`explorer` 收敛为只用 Gemini 系模型后，原先仅服务 `explorer` 的 `gpt-6-luna`、`starter` 定位列以及 `run-codex.mjs` 的 `explorer` 入口同步裁掉。
- **在内置 `Orchestrator` 会话下继续强制单写入者 `agy` `swarm` `worker`。** 宿主内置 `Orchestrator` 已在单会话内动态切换重模型规划与 `gemini-4-hydrogen` 实现，再套一层单写入者 `swarm` `worker` 只会重复消耗规划回合与消息板开销。
- **把 `claude-opus-4-6-thinking` / `claude-sonnet-4-6` 纳入默认填充表。** 椰椰明确要求先仅纳入 Gemini 家族与 GPT 家族，保持模型范围聚焦。

## 已知能力上限

- `swarm` 依赖 Antigravity 内置 `swarm` 插件处于启用状态；若会话禁用 `swarm`，`explorer` 无跨车道候选会直接停下提示开启 `swarm`，多车道格则按改道规则落到同格 `codex` 候选。
- `advisor` 在 `mainstay` 仅含 `codex` 候选；若 `codex` 不可用且无用户声明升档，会停下向用户报告不可用而非静默升至 `crux`。
- `agy` 车道在工作树清理上没有 `run-codex.mjs` 的自动回执与退出后重跑壳，必须由 `worker` 自跑检查并由协调者手工合并 `share`/`branch` 分支后再 `kill`。
- `hooks/route-gate.py` 校验 `Route:` 格式、依据种类与拨盘合法性，仍不校验 `basis.ref` 内容的真伪；缺乏 Python 运行时时两个钩子均 fail-open 放行。
- 当前仅通过离线与契约测试验证，真实 `swarm` 并发回合与真实 `codex` CLI 联调尚待安装插件后在实机任务中验证。

## 复盘条件

- 在 1–2 个真实任务中实测 `swarm` 车道的回合等待成本、消息板往返噪声与分支合并体验；若实用性不理想，按决策 3 切换为 `scripts/run-agy.mjs`（`agy -p`）并发布 `0.2.0`。
- 若未来 `agy` 更新子代理工具使 `invoke_subagent` 支持精确模型与 effort 参数，重新评估进程内派发路线。
- 椰椰核定或调整初版 3×3 填充表任何格子时，同步更新 `routing-profile.md` 及其中文孪生和 `tests/test_routing_profile_parity.py`。
