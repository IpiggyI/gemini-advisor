---
name: orchestration
description: "四阶段泳道协同与多引擎调度准则：结合原生 Antigravity 调度（research 子代理、Orchestrator 规划门、多模块条件授权 swarm）与双模 Codex 四场景（plan、check、work、review），在写交付物、启用 swarm 或触及架构、迁移、接口、改方案、放宽验收与二次失败门禁前加载。"
---

# 编排协同 — 四阶段泳道与多引擎调度

主会话负责需求收敛、任务拆解、交付契约、关键拍板与最终验收。阅读与独立后端实现尽量外放至专业执行单元，并根据 Antigravity 当前入口形态适配流程。

## 三种 Antigravity 入口适配

- **直接模型会话：** 在可见回复输出编程阶段 `Unit:` 行后即可直改受限交付物；宽范围检索交 `invoke_subagent(research)`；独立后端或重点检查交 `codex`。
- **`Orchestrator` 模式：** 规划阶段调用 `exit_plan_mode` 前由 `plan-gate.py` 校验 `Unit:` 分工表；规划态仅允许只读 `codex` 场景（`plan`、`check`），严禁提前派发 `scene=work`。规划获批后，`edit-gate.py` 自动放行执行阶段写入。
- **原生 `/swarm` 模式：** 存在两个及以上互不重叠的可写独立模块时自主启用。子 `swarm` worker 屏蔽 MCP，需通过 CLI `scripts/dispatch.mjs` 调用 Codex，详情见 `lanes-swarm.md`。

## `Unit:` 声明与用户声明覆写

每个交付单元或规划项均以如下格式声明责任：

`Unit: <name> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] basis=<reason>`

合法示例：
- `Unit: config-tweak who=self basis=single-file default value update`
- `Unit: codebase-survey who=research basis=parallel read across multiple modules`
- `Unit: parallel-subsystems who=swarm basis=two non-overlapping writable modules`
- `Unit: worker-backend who=codex scene=work basis=isolated backend module with fixed contract`

`basis` 含只读词（`只读`、`排查`、`诊断`、`readonly`、`investigate`）时仅允许读取；转入写码前须新输出编程阶段 `Unit:` 行。用户显式声明 `orchestrate throughout`（全程委托修改）与 `do it yourself this time`（本次内联自写且保留决策门）时按声明调整 `who`。

## 四阶段泳道流程

1. **阶段 1 — 定框与判断：** 已知精确小文件直接自读；宽范围检索交 `invoke_subagent(research)`；触及重大前提先过五项决策类型门。
2. **阶段 2 — 规划与拍板：** 新功能、跨两模块及以上或需派 `codex` `scene=work` 时先提交含 `Unit:` 分工表的方案待拍板；高风险规划按 `plan-gate.md` 启动 `Plan: complex` 盲双轨规划。
3. **阶段 3 — 按单元执行：** 局部修复直改；独立无重叠多模块走 `swarm`（`workspace: "share"`）；后端或多文件独立实现走 `codex` `scene=work`（默认 `gpt-6.3-astra[medium]`）。
4. **阶段 4 — 验收与收尾：** 执行三层核验，合入全部 `swarm` 分支后再 `kill` 成员，核对回执证据并显式报告剩余风险。

## 五项决策类型门

遇到以下五类抉择须先按对应路径处理再继续：
1. architecture, data migration, API shape, or refactor strategy（确定架构、数据迁移、API 形态或重构策略）→ 咨询 `codex`（`scene=plan`）并交用户拍板
2. overturning an established plan（推翻既定方案）→ 咨询 `codex`（`scene=plan`）并交用户拍板
3. changing a public interface or cross-module dependency（修改公共接口或跨模块依赖）→ 咨询 `codex`（`scene=plan`）并交用户拍板
4. relaxing acceptance criteria（放宽验收标准）→ 直接交用户拍板
5. the same problem failing twice（同一问题连续两次失败）→ 先派 `codex`（`scene=check`）核查根因再改

## Codex 契约、续用窗口与返工上限

通过 `codex` MCP 服务（`advisor_dispatch`、`advisor_review`、`advisor_status`、`advisor_doctor`）或 `scripts/dispatch.mjs` 派发 Codex，契约含五部分：`Objective`、`Files`、`Interfaces`、`Constraints`、`Verification`（`work` 场景至少一条非空命令）。拨盘以 `routing-profile.md` 为准（默认 `gpt-6.3-astra[medium]`；仅在传非空 `escalate_reason` 时升级至 `gpt-6.3-astra[high]` / `gpt-6.3-astra[xhigh]`）。

- **续用窗口：** 自前次回执 `lane_finished_at` 起 `1 hour`。窗口内可传 `resume_session_id` 续接；超时则重开新会话或补充 `allow_stale_reuse_reason`。
- **返工上限：** 同一会话最多初派 + 两次返工共 3 次尝试；仍未解决或遇能力瓶颈须换新会话升级拨盘或交用户处理。

## 三层验收体系

1. **第 1 层（运行器验证）：** `run-codex.mjs` 在子代理退出后重跑 `Verification` 并写回执，回执已显示 `exit_code=0` 的检查不重复自跑。
2. **第 2 层（主会话自查）：** 审阅实际 diff、接口一致性与测试意图。
3. **第 3 层（跨厂总审与批次验证）：** 关键自改、`swarm` 汇总 diff 与里程碑收口经 `advisor_review`（`scene=review`）关停全部 `blocking` 项（两轮封顶）；共用高成本批次检查集中跑一次。

## 按需查阅文件

- `plan-gate.md`：规划/执行决策二分、`Plan: complex` 盲双轨合流与 `exit_plan_mode` 校验规则。
- `lanes-swarm.md`：原生 `/swarm` 边界、`plan.json` 看板、`share` 工作区合并与 CLI 调 Codex 指引。
- `runners.md`：薄 MCP 与 CLI（`dispatch.mjs`、`wait-receipt.mjs`）、`--images`、冷却、`flag.py` 细节。
- `routing-profile.md`：Codex 四场景拨盘与续用窗口声明表。
- `scenes/{plan,check,work,review}.md`：各场景注入提示模板。
