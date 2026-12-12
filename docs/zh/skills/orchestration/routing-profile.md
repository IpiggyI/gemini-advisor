# Gemini Advisor 路由档案

本用户路由档案于 2026-12-12 声明，锚定 `gpt-6.3-astra` 与 `gemini-4-hydrogen`。相关模型换代时重估对应条目。`gemini-advisor:orchestration` 与 `codex` 车道工具直接读取本档案。运行中的会话在重启前继续沿用旧档案。

## Codex scenes

`codex` 车道的 GPT 模型通过 `scripts/run-codex.mjs`（或 `scripts/dispatch.mjs`、`codex` MCP 服务）调用。四个场景均默认使用 `Default` 拨盘（`gpt-6.3-astra[medium]`），无需额外说明。选用 `Escalation` 拨盘（`gpt-6.3-astra[high]` 或 `gpt-6.3-astra[xhigh]`）时，必须提供非空 `escalate_reason` 说明前次失败回执、高危改动范围或用户指示。所有场景在任何情况下均不使用 `low` 档。

| Scene | Mode | Default | Escalation |
|---|---|---|---|
| plan | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| check | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| work | implement | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
| review | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |

- **拨盘记法：** `model[a*, b]` 列出该格允许的推理强度；多档强度以 `*` 标明默认项，单档强度不带 `*`。
- **Swarm 壳 worker 拨盘：** 在原生 `/swarm` 中添加轻量级壳 worker 调用 `scripts/dispatch.mjs` 时，优先选用 `gemini-4-hydrogen[high]`（向 `swarm` 传入 `gemini-4-hydrogen-high`）。

## 已声明假设

- 仅在识别关键难点、高危代码评审或返工失败后，才将 `gpt-6.3-astra` 升至 `high` 或 `xhigh`。
- 相对 `medium`，`high` 与 `xhigh` 均带来清晰的能力跃升。

上述假设在下一次模型换代时重估。

## Session reuse windows

- codex lane（经 `scripts/run-codex.mjs` 传入 `resume_session_id`）：1 hour

续用窗口从前次回执的 `lane_finished_at` 起算。该窗口为用户声明的续用政策，而非实测缓存寿命。
