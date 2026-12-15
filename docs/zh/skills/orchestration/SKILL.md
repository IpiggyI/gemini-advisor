---
name: orchestration
description: "四阶段泳道协同与多引擎调度准则：结合原生 Antigravity 调度（research 子代理、Orchestrator 规划门、多模块条件授权 swarm）与双模 Codex 四场景（plan、check、work、review），在写交付物、启用 swarm 或触及架构、迁移、接口、改方案、放宽验收与二次失败门禁前加载。"
---
# 编排

主代理负责需求、单元边界、审批与验收。

## 1. 界定任务与决策

范围明确时直接读取。常规宽读取与核对调用 `invoke_subagent(TypeName="research")`，显式传 `Model="flash"`，用 `Role` 写明具体任务意图。仅深度跨模块分析用 `pro` 或 `inherit`。避免 `flash_lite`。

按 `delegation-card.md` 执行五项决策门并声明 `Unit:`。阶段边界和 `Plan: complex` 见 `plan-gate.md`。`orchestrate throughout` 委派全部交付物编辑。`do it yourself this time` 由主代理直接编辑。两者均保留决策门。

## 2. 规划与审批

改交付物前展示编号分工表，等用户回复 `批准 P<n>`；`exit_plan_mode` 不算批准。`Orchestrator` 规划期只用只读 `plan`、`check` 或原生 `research`。

## 3. 按单元执行

只在已获批的 `who=self` 编程单元下直接编辑，不碰派出单元的 `files=`。分工表未关闭时，车道交回的文件可以直接修补。并行写入隔离前查阅 `lanes-swarm.md`。

独立后端或契约已定的多文件工作交 `advisor_dispatch`（`scene=work`）。命令行备用入口、等待与续用见 `runners.md`，拨盘见 `routing-profile.md`。每个 Codex 场景均提供契约。
- **`Objective`** 写明改动或决策。
- **`Files`** 限定实现的写入范围，指明报告的核查范围。
- **`Interfaces`** 列出须保留的接口契约。
- **`Constraints`** 界定不变量与环境限制。
- **`Verification`** 列出准确命令，实现场景至少一条。

交付在同一会话每份契约最多尝试 3 次，含初派和两次返工。达到上限或能力不足时升级到新会话或交用户。审查同一会话最多 2 轮。

## 4. 验收与收尾

1. **第 1 层。** 读取运行器回执与日志核对契约验证。相关输入不变时复用通过结果。
2. **第 2 层。** 核查改动、接口兼容性和测试意图。在脏工作区按契约路径将 `git diff HEAD -- <Files>` 和 `git status --porcelain -- <Files>` 与开工状态对照，直接查看新文件。整目录 `changed_files` 和 `no_diff` 不能证明归属。
3. **第 3 层。** 合入后统一跑一次共享耗时检查。提交或结束回合前，用 `advisor_review` 覆盖会话改动（见 `plan-gate.md`）。报告证据与缺口。

### 主代理审查定级

将裁决和标签视为主张。按 `scenes/review.md` 逐条重判为阻断、建议或罕见。修复或写返工票前先用一句话说明真实用户后果与频率。建议自行决定修复或解释。罕见项不修。只有确认的阻断项才触发返工和复审。对阻断项有异议时，把证据写进第 2 轮的任务目标。无剩余阻断即通过并结束。

同一处代码或机制连续两轮阻断时停止打补丁。选择删除或回退、仅在降低复杂度时一次性简化，或问用户。改变已批准行为前必须问用户。第 2 轮结束后停下，将剩余阻断项交用户选择带已知问题接受（`豁免验收`）、授权继续返工或改方案。
