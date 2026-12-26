---
name: orchestration
description: "结合原生 Antigravity 调度与 Codex（plan、work、review）的泳道工作流，经 MCP 或 scripts/dispatch.mjs 驱动。在编辑交付物、swarm 写入或触及决策门前加载。"
---
# 编排

主代理负责需求、单元边界、审批与验收。

## 1. 界定任务与决策

范围明确时直接读；根因未明的排查按 `delegation-card.md` 与 `plan-gate.md` 交给 `research`（纯代码）或只读 `self` 子代理（查库、联网或临时脚本）。

## 2. 规划与审批

展示单元归属与评审方，按 `plan-gate.md` 取得批准。

## 3. 按单元执行

串行清晰的 `self` 单元（界面、小改与集成）直接改；不相交后端或契约固定工作经 `advisor_dispatch`（`scene=work`、`async=true`）派发；2 个及以上并行非 Codex 或高噪声试错工作隔离进可写 `worker`（`invoke_subagent(TypeName="self", Model="pro", Workspace="inherit")`），其摘要必须带齐最终汇报所需字段。见 `lanes-swarm.md`、`runners.md` 与 `routing-profile.md`。

契约五字段：
- **`Objective`**：改动或决策。
- **`Files`**：`work` 写入范围或可选 `review` 差异范围。
- **`Interfaces`**：须保留的接口。
- **`Constraints`**：不变量、限制与报告类已有检查结果。
- **`Verification`**：可选 `work` 命令；报告类场景跳过执行。

同会话每契约力争 3 次尝试（初派加 2 次返工）；超限或能力不足时新开会话或问用户。

## 4. 验收与收尾

1. **第 1 层。** 读回执与日志；输入未变时复用通过结果。
2. **第 2 层。** 按 `spec_files` 与 `changed_files` 核查差异、接口与测试意图。
3. **第 3 层。** 合入后跑一次耗时检查；自查或跨厂商审查按 `plan-gate.md` 执行。

**交回。** 分开报告运行状态、验证结果与判词。

### 主代理审查定级

将裁决视为主张，按 `scenes/review.md` 重判级别。返工前用一句话写明用户后果与频率。仅确认阻断触发返工；第 2 轮附证据反驳阻断。闭环规则见 `plan-gate.md`。

每轮审查周期最多允许 2 轮返工（初审加 2 次复审）；第 3 轮仍有阻断时请用户选择接受、返工或重设计。同一根因两次修补无效时提前停手：删除或回退、仅简化一次，或问用户。
