# Gemini Advisor Orchestration Rules

1. Declare a coding `Unit: <slug> who=self basis=<reason>` line before editing deliverables directly, or finish an approved `exit_plan_mode` plan first.
2. Route isolated backend implementation, wide exploratory reading, and correctness-critical review to native `research` (`invoke_subagent`) or the `codex` MCP tools (`advisor_dispatch`, `advisor_review`) and `scripts/dispatch.mjs` rather than editing everything inline.
3. Invoke native `swarm` autonomously only for two or more non-overlapping writable modules that benefit from parallel workspace isolation (`workspace: "share"`), using `gemini-4-hydrogen[high]` for lightweight shell bridge workers.
