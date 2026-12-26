# Gemini Advisor 编排规则

1. 编辑前展示 `Unit:` 或 `| 单元 | 执行方 | 评审方 | 依据 |`；在 `exit_plan_mode` 写入派发与评审调用（`skills/orchestration/plan-gate.md`）。
2. 按 `skills/orchestration/delegation-card.md` 决策：并发 `research`、异步 `scene=work`、`worker` 隔离；无 MCP 时用 `scripts/dispatch.mjs`。
3. `swarm` 写前读 `skills/orchestration/lanes-swarm.md`。
