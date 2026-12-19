# Gemini Advisor 路由档案

本用户路由档案于 2026-12-19 声明，锚定 `gpt-6.3-astra` 与 `gemini-4-hydrogen`。

## Codex scenes

省略的 `model` 和 `effort` 各自取场景 `Default` 对应值。`Escalation` 给出推荐档。任何非默认组合，包括 `low`、表外模型或表外强度，都须使用安全标识符并提供非空 `escalate_reason`。Codex CLI 判定可用性，运行器不回退。

| Scene | Mode | Default | Escalation |
|---|---|---|---|
| plan | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| check | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| work | implement | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| review | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |

- **强度记法。** `model[a*, b]` 中多档用 `*` 标默认，单档省略 `*`。

## Gemini review

- **Gemini 评审拨盘。** `gemini-4-hydrogen[high*, xhigh]`（常规 `Model="flash"`，深度 `Model="pro"`）。
- **蜂群命令行拨盘。** 调用 `scripts/dispatch.mjs` 的轻量 `/swarm` 工作者优先用 `gemini-4-hydrogen[high]`。

## Session reuse windows

- codex lane: 1 hour（从前次回执的 `lane_finished_at` 起算）。
