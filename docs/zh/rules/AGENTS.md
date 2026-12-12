# Gemini Advisor 编排规则

1. 直接改交付物前，公开声明编程单元 `Unit: <slug> who=self basis=<reason>` 或先通过 `exit_plan_mode` 审批。
2. 按 `delegation-card.md` 决策。宽读取交原生 `research`，独立实现交 `advisor_dispatch`（`scene=work`），关键审查交 `advisor_review`。无 MCP 时用 `scripts/dispatch.mjs`。
3. 仅在并发写入互不重叠的模块时启用 `swarm`（`workspace: "share"`）。隔离前先查 `lanes-swarm.md`。
