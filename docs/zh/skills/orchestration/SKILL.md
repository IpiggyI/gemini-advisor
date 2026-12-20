---
name: orchestration
description: "四阶段泳道协同与多引擎调度准则：结合原生 Antigravity 调度（research 子代理、Orchestrator 规划门、多模块条件授权 swarm）与双模 Codex 四场景（plan、check、work、review），在写交付物、启用 swarm 或触及架构、迁移、接口、改方案、放宽验收与二次失败门禁前加载。"
---
# 编排

主代理负责需求、单元边界、审批与验收。

## 1. 界定任务与决策

范围明确时直接读取。无依赖的宽读取与核对默认同回合并发 `invoke_subagent(TypeName="research")`，显式传 `Model="flash"` 并用 `Role` 写明意图。深度跨模块分析才用 `pro` 或 `inherit`。避免 `flash_lite`。

按 `delegation-card.md` 执行五项决策门与表格语法。阶段边界、对面厂商闭环与 `Plan: complex` 见 `plan-gate.md`。`orchestrate throughout` 委派全部交付物编辑。`do it yourself this time` 由主代理直接编辑。两者均保留决策门。

## 2. 规划与审批

除符合条件的小改（见 `delegation-card.md`）外，改交付物前展示 `Plan-ID: P<n>` 与三列表格（`| 单元 | 执行方 | 依据 |` 或 `| Unit | Who | Basis |`），等用户回复 `批准 P<n>`（支持小写 `p` 或整句 `批准`）；`exit_plan_mode` 不算批准。声明禁止放进代码块。规划期只用只读 `plan`、`check` 或原生 `research`。已闭环表格放行仅含只读或提交交接的方案，但仍拒交付物编辑。

## 3. 按单元执行

只在已获批 `self` 编程单元或小改声明行下直接编辑，不碰在途 `work` 契约的 `spec_files` 或表内未完成委派路径；`work` 回执完成且表未关时可修补其交回文件。并行写入前读 `lanes-swarm.md`。

派车道划算时，文件不相交的后端工作默认同回合并发异步 `advisor_dispatch`（`scene=work`、`async=true`）。命令行备用、12 位短哈希等待与续用见 `runners.md`，拨盘见 `routing-profile.md`。每个 Codex 场景均须提供契约：
- **`Objective`** 写明改动或决策。
- **`Files`** 限定 `work` 写入与 `review` 差异范围。
- **`Interfaces`** 列出须保留的接口。
- **`Constraints`** 界定不变量与环境限制。
- **`Verification`** 列出准确命令，`work` 至少一条。

交付在同一会话每份契约最多 3 次尝试（初派加两次返工）。达上限或能力不足时升级到新会话或交用户。

## 4. 验收与收尾

1. **第 1 层。** 读回执 JSON 与验证日志，相关输入未变时复用通过结果。
2. **第 2 层。** 核查改动、接口兼容性与测试意图，按契约 `spec_files` 与 `changed_files` 摘要界定归属。
3. **第 3 层。** 合入后统一跑共享耗时检查。所有编程表均须对面厂商审查闭环（见 `plan-gate.md`），混合表按载体分管范围：`self`/`swarm` 及 R3 修补交 Codex `advisor_review`（GBK/命令写盘须填非空 `Files`）；`work` 单元交只读 Gemini `invoke_subagent`。并发 `work` 返回后按其文件并集合并审查。

### 主代理审查定级

将裁决视为主张。按 `scenes/review.md` 重判阻断、建议与罕见。修复或返工前用一句话写明用户后果与频率。仅确认阻断触发返工。有异议时在第 2 轮附证据反驳。闭环规则见 `plan-gate.md`。

同一机制连续两轮阻断时停补：删除或回退、仅简化一次，或问用户。同一批准周期任一载体累计两次非 `ACCEPT` 立即停改停审，交用户选带已知问题接受（`豁免验收`/`豁免`）、授权返工或改方案。
