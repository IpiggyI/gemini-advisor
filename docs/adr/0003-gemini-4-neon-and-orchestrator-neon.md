# 0003 — 纳入 gemini-4-neon 与内置 Orchestrator (Neon) 支持

- **Status**: accepted（2026-11-19 椰椰确认将 `gemini-4-neon` 纳入 Gemini `premium` 定位，开放 `medium`、`high`、`xhigh` 三档强度，按渐进梯队方案更新 3×3 填充表，同步识别内置 `Orchestrator (Neon)`，并按 `0.3.0` 发版重装本机 WSL 插件；角色池填充表与 `route-gate.py` 硬编码识别由 [ADR 0004](0004-swimlane-workflow-native-agy-and-thin-mcp.md) 取代）
- **Date**: 2026-11-19
- **影响范围**:
  - `plugins/gemini-advisor/plugin.json`（升版至 `0.3.0`）、`docs/manuals/0.3.0.html`、`README.md`。
  - `plugins/gemini-advisor/hooks/route-gate.py`。
  - `plugins/gemini-advisor/skills/orchestration/{routing-profile.md,SKILL.md,lanes-agy.md}` 及 `docs/zh/skills/orchestration/` 对应孪生。
  - `CONTEXT.md`、`AGENTS.md`、`docs/adr/0001-agy-swarm-and-codex-dual-lane-fork.md`。
  - `tests/{test_shipped_wording.py,test_routing_profile_parity.py,test_route_gate.py}`。
- **关联**:
  - 修订 [ADR 0001](0001-agy-swarm-and-codex-dual-lane-fork.md) 决策 2、决策 4 与决策 5 中的 Gemini 型号清单、内置 Orchestrator 识别列表及 3×3 填充表。

## 背景

2026-11-19 通过 `swarm{action:"models", all:true}` 查得 Antigravity 本机目录新增了 `gemini-4-neon`（暴露 `low`、`medium`、`high`、`xhigh` 四档强度）以及配套内置编排会话模型 `Orchestrator (Neon)`（`gemini-pro-orchestrator-neon`）。

原先 Gemini 家族在型号定位表中缺少 `premium`（高端）档位，仅有 `midrange`（`gemini-4-hydrogen`）与 `flagship`（`gemini-4-carbon`），`advisor` 的 `mainstay` 格也没有 Gemini 候选。纳入定位介于氢与碳之间的 `gemini-4-neon` 可补齐 Gemini 家族的中高端梯队，同时为 GPT 产出的代码改动提供 `mainstay` 跨厂评审与 `codex` 不可用时的同格回退。

## 决策

1. **型号定位与推理强度边界**：
   - 将 `gemini-4-neon` 放入 Gemini 家族的 `premium` 定位列，与 GPT 家族的 `gpt-6.2-sol` 同位，形成 `gemini-4-hydrogen`（`midrange`）< `gemini-4-neon`（`premium`）< `gemini-4-carbon`（`flagship`）的三档完整阶梯。
   - 路由档案为 `gemini-4-neon` 开放 `medium`、`high`、`xhigh` 三档推理强度（类比 `gpt-6.2-sol`：常规主力用 `medium`/`high`，攻坚用 `xhigh`），不纳入 `low`；在 `tests/test_shipped_wording.py` 的 `FIXED_EFFORT_BOUNDS` 与 `LOOSE_RES` 同步锁定该边界与规范记法。
2. **3×3 填充表渐进梯队排布（声明日期更新为 `2026-11-19`）**：
   - 锚定列表更新为 `gemini-4-hydrogen`、`gemini-4-neon`、`gemini-4-carbon`、`gpt-6.2-sol`、`gpt-6.2-astra`。
   - `explorer`：`mainstay` 保持 `gemini-4-hydrogen[high]`；`crux` 更新为 `gemini-4-hydrogen[xhigh] › gemini-4-neon[high]`；`rescue` 保持 `gemini-4-carbon[medium*, high]`。
   - `worker`：`mainstay` 更新为 `gemini-4-hydrogen[high*, xhigh] › gemini-4-neon[medium*, high] › gpt-6.2-sol[medium*, high]`；`crux` 更新为 `gemini-4-neon[xhigh] › gemini-4-carbon[medium] › gpt-6.2-astra[low*, medium] › gpt-6.2-sol[xhigh*, max]`；`rescue` 保持 `gemini-4-carbon[high] › gpt-6.2-astra[high*, xhigh]`。
   - `advisor`：`mainstay` 更新为 `gpt-6.2-sol[medium*, high] › gpt-6.2-astra[low*, medium] › gemini-4-neon[medium*, high]`，使 `mainstay` 评审具备针对 GPT diff 的跨厂候选与 `codex` 不可用时的同格回退；`crux` 与 `rescue` 保持不变。
   - 同步更新 `SKILL.md` 的「改道」示例（不再将 `advisor` `mainstay` 遇到 `codex` 不可用作为无剩余候选示例）及 `worker` 升级示例路径。
3. **同步识别内置 `Orchestrator (Neon)`**：
   - 在 `plugins/gemini-advisor/hooks/route-gate.py` 的 `ORCHESTRATOR_SLUGS` 与 `ORCH_DISPLAY_TO_SLUG` 加入 `gemini-pro-orchestrator-neon` 与 `Orchestrator (Neon)`，与 `Orchestrator (Carbon)` / `Orchestrator (Argon)` 适用完全相同的单流免套娃与 `worker` 工作区隔离规则，且三者在三档派发中均禁止作为 `swarm{action:"add"}` 的目标 `model` 传入。
   - 因 `advisor` 在 `mainstay` 已有 `agy` 车道候选，内置 Orchestrator 会话的说明同步放宽为允许任意档位的只读 `agy` `advisor`（`workspace: "inherit"`，禁 `fork`）。
4. **发布 `0.3.0` 并更新本机 WSL 插件**：
   - 按 `docs/agents/plugin-release.md` 编写 `docs/manuals/0.3.0.html`、将 `plugin.json` 升为 `0.3.0`、通过严格插件校验与全部测试，并执行 `agy plugin install` 更新本机 WSL 安装副本（按用户选择暂不自动 commit/push）。

## 未采纳

- **将 `gemini-4-neon` 设为 `worker` `mainstay` 默认首位**：日常低成本主力仍由 `gemini-4-hydrogen` 承担，需要更高能力时再选 `gemini-4-neon` 或直接进 `crux`。
- **保持 `advisor` `mainstay` 为纯 GPT 格**：补入 `gemini-4-neon[medium*, high]` 既不改变默认优先 `gpt-6.2-sol[medium*, high]` 的顺序，又补齐了 GPT 产出代码的 `mainstay` 跨厂评审与 `codex` 故障时的同格回退能力。
- **忽略 `Orchestrator (Neon)`**：Antigravity 已在 `swarm` 目录同时暴露 `gemini-pro-orchestrator-neon`，若不纳入识别，`route-gate.py` 会无法在 `Orchestrator (Neon)` 会话中识别其编排身份或拦截三档嵌套派发。

## 复盘条件

- 后续观察到 `gemini-4-neon` 与 `gemini-4-hydrogen` / `gemini-4-carbon` 的定价或能力边界变化，或需要调整 `worker` `mainstay` 默认首选时，重开路由档案与本 ADR 决策。
