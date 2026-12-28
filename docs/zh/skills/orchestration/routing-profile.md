# Gemini Advisor 路由档案

于 2026-12-28 声明，锚定 `astra`、`gemini-4-hydrogen`、`gemini-helium` 与 `gemini-4-neon`。

## Codex scenes

未指定时取场景默认；升级档属可选项。

| Scene | Mode | Default | Escalation |
|---|---|---|---|
| plan | report | astra[medium] | astra[high*, xhigh] |
| work | implement | astra[medium] | astra[high*, xhigh] |
| review | report | astra[medium] | astra[high*, xhigh] |

- `luna`、`sol` 与 `astra` 是 GPT 系列：派发时取 Codex 列出的最新型号。
- `model[a*, b]` 中多档用 `*` 标默认，单档省略 `*`。

## Gemini subagents

- **评审（Codex 改动）：** `gemini-4-neon[xhigh]`（`Model="Gemini Neon (XHigh)"`，回退 `Model="pro"`）。
- **调研与蜂群命令行：** `gemini-4-hydrogen[high]`（`Model="flash"`）。
- **可写 `worker`：** `gemini-helium[xhigh]`（`Model="pro"`）。

## Session reuse

- 自前次回执 `lane_finished_at` 起 1 小时内可续用 Codex 会话。
