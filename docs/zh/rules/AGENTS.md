# Gemini Advisor 编排规则

1. 改交付物前，先展示带 `Plan-ID: P<n>` 的 `Unit:` 分工表，结束回合，等用户回复 `批准 P<n>`。提交和结束回合前，会话改动须有审查覆盖（见 `plan-gate.md`）。
2. 按 `delegation-card.md` 决策。宽读取交原生 `research`，独立实现交 `advisor_dispatch`（`scene=work`），关键审查交 `advisor_review`。无 MCP 时用 `scripts/dispatch.mjs`。
3. 仅在并发写入互不重叠的模块时启用 `swarm`（`workspace: "share"`）。隔离前先查 `lanes-swarm.md`。
