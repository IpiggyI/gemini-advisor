# Gemini Advisor 路由档案

本用户路由档案于 2026-11-19 声明。锚定 `gemini-4-hydrogen`、`gemini-4-neon`、`gemini-4-carbon`、`gpt-6.2-sol` 与 `gpt-6.2-astra`。任一相关模型换代时重估对应条目。`gemini-advisor:orchestration` 读取本档案并拥有编排行为，包括档位准入与升级梯。运行中的会话重启之前仍用旧档案。

## 档位与格内选择

- 三列：`mainstay`（主力）承担大多数日常工作，`crux`（攻坚）处理难点，`rescue`（后援）只在 `crux` 失败后或凭我的声明进入。一个档位是每个角色的一组拨盘；同一型号可以按不同强度落在不同档位。
- `›` 分隔候选。
- 候选顺序反映我的使用偏好，而非按能力或价格高低排序。不同模型家族各有擅长点，因此按需选择候选。
- 任务落在某个后面候选的擅长点上时选它。擅长点包括：前端工作优先选格内 `agy` 车道（Gemini）候选；后端与复杂工作优先选格内 `codex` 车道（GPT）候选；价格低本身就是擅长点；跨厂商评审优先选与作者不同厂牌的候选（Gemini 所写 diff 用 `codex` 车道，GPT 所写 diff 用 `agy` 车道）。
- `explorer` 仅使用 `agy` 车道（Gemini 候选）。多车道并存的格中，平手与替换时的车道默认顺序为：`worker` 按 `agy` 车道 › `codex` 车道，`advisor` 按 `codex` 车道 › `agy` 车道。默认顺序只在几个候选同样合适时，以及需要替换候选时起作用——整条车道不可用、单个候选不可用、codex runner 对某个型号启动失败，都按这个顺序换，不按书写顺序。
- 升档示例路径（worker）：前端或常规 `gemini-4-hydrogen[high]` → `gemini-4-neon[xhigh]` → `gemini-4-carbon[high]` → 我；后端 `gpt-6.2-sol[medium]` → `gpt-6.2-astra[low]` → `gpt-6.2-astra[high]` → 我。

## 型号排名

- 能力按定位排名，从低到高依次是 `midrange`（中端）、`premium`（高端）、`flagship`（旗舰）。每个家族只给自己的型号定位。一个型号的定位更低，才算低于另一个型号；同一定位里不同家族的型号不分高下，在它们之间换模型不算降级。破折号表示该家族在这个定位没有型号。

| 家族 | `midrange` | `premium` | `flagship` | 擅长 |
|---|---|---|---|---|
| Gemini | gemini-4-hydrogen | gemini-4-neon | gemini-4-carbon | 前端 |
| GPT | — | gpt-6.2-sol | gpt-6.2-astra | 后端、复杂任务 |

- 成本随定位升高而上升。`gemini-4-hydrogen` 推理强度固定在 `high` 与 `xhigh`；`gemini-4-neon` 推理强度固定在 `medium`、`high` 与 `xhigh`；`gemini-4-carbon` 推理强度固定在 `medium` 与 `high`。
- 各型号速度无明显差异。

## 已声明假设

- 换模型带来的提升大于提高强度。
- `xhigh` 有明显跃升。

两条都在下一次模型换代时失效；届时重估本表。

## advisor 映射

- 验收形状：`mainstay` 的默认，`gpt-6.2-sol[medium]`。
- 决策形状：`mainstay` 默认之后的那一档强度，`gpt-6.2-sol[high]`。
- verdict 自报低置信度：`crux`。
- `rescue`：只凭我的声明。

## 会话续用窗口

- agy 车道（向 `swarm` 成员发 `post_message`）：1 小时。
- codex 车道（通过 `run-codex.mjs` 传入 `resume_session_id`）：30 分钟。

每个窗口从该车道的上次活动起算。这些窗口是我的续用政策，而非实测的缓存寿命。

## Antigravity 候选

Gemini 候选通过 Antigravity 原生 `swarm` 工具以 `action: "add"` 到达，将 `model` 钉在 `<model>-<effort>`（例如 `gemini-4-hydrogen-high`）。GPT 候选（`worker` 与 `advisor`）通过 `scripts/run-codex.mjs` 到达，在 spec JSON 中写明 `model` 与 `effort`。

| 角色 | `mainstay` | `crux` | `rescue` |
|---|---|---|---|
| explorer | gemini-4-hydrogen[high] | gemini-4-hydrogen[xhigh] › gemini-4-neon[high] | gemini-4-carbon[medium*, high] |
| worker | gemini-4-hydrogen[high*, xhigh] › gemini-4-neon[medium*, high] › gpt-6.2-sol[medium*, high] | gemini-4-neon[xhigh] › gemini-4-carbon[medium] › gpt-6.2-astra[low*, medium] › gpt-6.2-sol[xhigh*, max] | gemini-4-carbon[high] › gpt-6.2-astra[high*, xhigh] |
| advisor | gpt-6.2-sol[medium*, high] › gpt-6.2-astra[low*, medium] › gemini-4-neon[medium*, high] | gpt-6.2-sol[xhigh] › gemini-4-carbon[medium] › gpt-6.2-astra[high] | gpt-6.2-astra[xhigh] › gemini-4-carbon[high] |
