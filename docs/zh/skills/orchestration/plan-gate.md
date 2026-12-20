# 规划与决策门

按 `delegation-card.md` 编号执行。琐碎常量调整、文案润色和单行配置改值免过决策门。

**规划阶段（第 1 至 3 项）**

用 `codex` `scene=plan` 盲双轨规划并请用户批准。规划期只用只读 `plan`、`check` 和原生 `research`。批准后再派 `scene=work`。

**执行阶段（第 4 至 5 项）**

4. 降低标准前直接请用户批准。
5. 仅实现或检查失败派 `codex` `scene=check`，第三次尝试前核实根因。审查同处两轮阻断按 `SKILL.md` 停补。

## 闭环

每张编程表均须非空范围的对面厂商 `ACCEPT`（`Blocking: 0`）或用户 `豁免验收`，状态由轨迹、回执和子代理日志无状态推导：
- `self`/`swarm`（含 GBK/命令写盘）：Codex `advisor_review` 冻结 `Files` 原始字节 SHA-256。
- `work`：只读 Gemini `invoke_subagent`，分三行写：
  1. `Review: P<n> unit=<u1[,u2]|all>`
  2. `Files: [...]`（独占一行纯 JSON 数组）
  3. 只读声明；回报前两行 `Verdict: ACCEPT|REJECT` 与 `Blocking: <n>`。

同一批准周期任一载体累计两次非 `ACCEPT` 即停手。已闭环表只放行提交交接方案。

## 通过 `exit_plan_mode` 提交

声明置于代码块外：

Plan-ID: P1
| 单元 | 执行方 | 依据 |
| --- | --- | --- |
| 解析器 | 主会话 | 局部修正 |

声明 `Plan: complex` 时引用已完成 `scene=plan` 回执的 `Codex: <12-hex>`，按四个标题合并：
- **一致结论**
- **采纳增量**
- **代码核验排除项**
- **待拍板分歧**
