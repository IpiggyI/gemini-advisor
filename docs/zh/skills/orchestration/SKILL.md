---
name: orchestration
description: "结合原生 Antigravity 调度与 Codex（plan、work、review）的泳道工作流，经 MCP 或 scripts/dispatch.mjs 驱动。在编辑交付物、swarm 写入或触及决策门前加载。"
---
# 编排

主代理负责需求、单元边界、审批与验收。

## 1. 界定任务与决策

范围明确时直接读；无依赖宽读取并发 `research`（`delegation-card.md`）。遵循其中决策门、声明与覆写，并结合 `plan-gate.md`。

## 2. 规划与审批

按 `plan-gate.md` 展示归属并取得批准。

## 3. 按单元执行

`self` 单元直接改；否则经 `advisor_dispatch`（`scene=work`、`async=true`）并发不相交后端或契约固定工作。见 `lanes-swarm.md`、`runners.md` 与 `routing-profile.md`。

契约五字段：
- **`Objective`**：改动或决策。
- **`Files`**：`work` 写入范围或可选 `review` 差异范围。
- **`Interfaces`**：须保留的接口。
- **`Constraints`**：不变量、限制与报告类已有检查结果。
- **`Verification`**：可选 `work` 命令；报告类场景跳过执行。

同会话每契约力争 3 次尝试（初派加两次返工）；达上限或能力不足时新开会话或问用户。

## 4. 验收与收尾

1. **第 1 层。** 读回执 JSON 与日志；输入未变时复用通过结果。
2. **第 2 层。** 按 `spec_files` 与 `changed_files` 摘要核查差异、接口与测试意图。
3. **第 3 层。** 合入后跑一次耗时检查。日常自读差异；干净读者与跨厂商触发条件见 `plan-gate.md`。

**交回。** 分开报告运行状态、验证结果与判词。

### 主代理审查定级

将裁决视为主张。按 `scenes/review.md` 重判级别。返工前用一句话写明用户后果与频率。仅确认阻断触发返工。第 2 轮附证据反驳阻断。闭环规则见 `plan-gate.md`。

同一机制两次阻断时停补：删除或回退、仅简化一次，或问用户。两轮后仍有阻断时请用户选择接受、返工或重设计。
