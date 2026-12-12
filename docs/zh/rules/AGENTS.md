# Gemini Advisor 编排兜底规则

1. 直接修改交付物前，须先输出编程阶段 `Unit: <slug> who=self basis=<reason>` 行，或先完成已批准的 `exit_plan_mode` 规划。
2. 独立后端实现、宽范围探索阅读及正确性关键审查，优先使用原生 `research`（`invoke_subagent`）、`codex` MCP 工具（`advisor_dispatch`、`advisor_review`）或 `scripts/dispatch.mjs`，不要默认全量自写。
3. 仅当存在两个及以上互不重叠的可写独立模块时，才自主启用原生 `swarm`（`workspace: "share"`）并行落地；轻量级壳桥接 worker 优先使用 `gemini-4-hydrogen[high]`。
