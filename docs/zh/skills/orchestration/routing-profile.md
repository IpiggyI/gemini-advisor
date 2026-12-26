# Gemini Advisor 路由档案

本用户路由档案于 2026-12-26 声明，锚定 `gpt-6.3-astra`、`gemini-4-hydrogen` 与 `gemini-helium`。

## Codex scenes

未指定时取场景默认。对于未知型号，省略强度时由 Codex CLI 自行选择。升级档属可选项。Codex CLI 判定可用性。

| Scene | Mode | Default | Escalation |
|---|---|---|---|
| plan | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| work | implement | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| review | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |

- **强度记法。** `model[a*, b]` 中多档用 `*` 标默认，单档省略 `*`。

## Gemini review

- **Gemini 评审拨盘。** `gemini-4-hydrogen[high]`（常规 `Model="flash"`）；`gemini-helium[xhigh]`（深度 `Model="pro"`）。
- **蜂群命令行拨盘。** 调用 `scripts/dispatch.mjs` 的轻量 `/swarm` 工作者优先用 `gemini-4-hydrogen[high]`。

## Session reuse windows

- 主代理按前次回执的 `lane_finished_at` 维护 1 小时 Codex 会话续用窗口。
