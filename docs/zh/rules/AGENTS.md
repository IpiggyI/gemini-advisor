# Gemini Advisor 编排规则

1. 除符合条件的小改外，改交付物前展示 `Plan-ID: P<n>` 与 `| 单元 | 执行方 | 依据 |` 三列表格（复杂方案引用 `Codex: <12-hex>`），结束回合，等用户回复 `批准 P<n>`（支持小写 `p` 或整句 `批准`）。编程表须经对面厂商审查闭环（见 `skills/orchestration/plan-gate.md`）。
2. 按 `skills/orchestration/delegation-card.md` 决策。无依赖调研与不相交异步 `scene=work` 默认并发；无 MCP 时用 `scripts/dispatch.mjs`。
3. 并行 `swarm` 写前查 `skills/orchestration/lanes-swarm.md`（Git 仓用 `share`；非 Git 且无共享锁的不相交写可用 `inherit`）。
