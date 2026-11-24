# agy 车道——通过 Antigravity swarm 调度 Gemini

首次使用 `agy` 车道派发 `swarm` 前先读本指南。`agy` 车道通过 Antigravity 原生 `swarm` 工具组（`swarm`、`post_message`、`read_board`、`swarm_wait`）在进程内调度 Gemini 家族，并覆盖通用 `swarm` 技能的「默认继承自身模型」约定：在本车道中，每次 `swarm` 派发都按 [routing-profile.md](routing-profile.md) 钉死具体 `<model>-<effort>` 拨盘（`tier=same-model` 例外，跟随会话模型）。

当当前会话无法调用 `swarm` 工具时（例如内置 `swarm` 插件被禁用），按 [SKILL.md](SKILL.md) 「改道」规则视作 `agy` 车道不可用：同格存在 `codex` 候选时改道并披露；不存在时（例如全部 `explorer` 格）停止并请用户开启 `swarm`。

## 1. Swarm 生命周期与常规管理

- **先命名 swarm。** 在添加角色池成员前，先用 `swarm{action:"title", title:"<简短任务目标>"}` 命名。
- **保持团队精简。** 除非用户主动要求，或同时运行 4 个及以上并发 worker，否则不添加 `narrator` 与 `monitor`。添加 `narrator` 或 `monitor` 时不传 `model` 参数。
- **按角色与短名命名成员。** 角色池成员名必须使用小写连字符格式，并以 `explorer-`、`worker-` 或 `advisor-` 开头（如 `explorer-auth`、`worker-api`、`advisor-arch`，或裸名 `explorer`、`worker`、`advisor`）。路由门会拒绝上述前缀与管家角色之外的任何成员名。
- **消息板工具晚一轮出现。** `post_message`、`read_board` 与 `swarm_wait` 会在首次 `swarm{action:"add"}` 后的下一回合出现。创建 swarm 的同一回合里把初始成员全部添完即结束回合。切勿循环轮询 `read_board`；调用 `swarm_wait{since: <last_seq>}`（或直接结束回合等待用户）休眠，醒来后用 `read_board{since: <last_seq>}` 读取新帖。

## 2. 模型钉选与工作区规则

- **具体模型标识。** `mainstay`、`crux` 与 `rescue` 派发时，必须将 `swarm{action:"add"}` 的 `model` 设为 `routing-profile.md` 中对应的 `<model>-<effort>` 标识（例如 `gemini-4-hydrogen-high`、`gemini-4-neon-high`、`gemini-4-neon-xhigh`、`gemini-4-carbon-medium`、`gemini-4-carbon-high`），禁止在三档派发中传入 `gemini-pro-orchestrator`、`gemini-pro-orchestrator-argon` 或 `gemini-pro-orchestrator-neon`。需要查看剩余配额时调用 `swarm{action:"models"}`。
- **同模派发。** `tier=same-model`（只允许 `worker`、`basis=same-model`）派发时，在 `swarm{action:"add"}` 中省略 `model`，或显式传入当前会话模型。
- **内置 Orchestrator 会话。** 当主会话运行在 `Orchestrator (Carbon)`（`gemini-pro-orchestrator`）、`Orchestrator (Argon)`（`gemini-pro-orchestrator-argon`）或 `Orchestrator (Neon)`（`gemini-pro-orchestrator-neon`）时，Antigravity 在主会话内直接调度规划与 Gemini 单流实现：在 `agy` 车道上，只派发只读 `explorer`（`workspace: "inherit"`）、只读 `advisor`（`workspace: "inherit"`），以及开启 `workspace: "share"` 或 `"branch"` 隔离的并发 `worker`（含已隔离的 `tier=same-model`）。
- **工作区隔离。**
  - `explorer` 与 `advisor` 始终使用 `workspace: "inherit"`（默认）。
  - 单个独占写入的 `worker` 可使用 `workspace: "inherit"`。
  - 多个并发 `worker`（或双填充赛跑）必须为每个写入成员设置 `workspace: "share"` 或 `"branch"` 以隔离工作树。
  - 隔离工作区中的 `worker` 在发送 `[done]` 前须在其独立工作区提交改动。**调用 `swarm{action:"kill"}` 前必须先把 `share` 或 `branch` 工作区的提交合并（merge 或 cherry-pick）回主工作区**，因为 `kill` 会永久删除该工作区。
- **上下文干净度与 `fork`。** `advisor` 必须以干净上下文启动，严禁传 `fork`，以保证独立第二视角。`explorer` 与 `worker` 在需要沿用已有调查上下文时可传 `fork`（来自另一成员或 `"coordinator"`），但超过返工上限后重开会话禁止用 `fork`。
- **禁止就地切模型。** 当成员配额耗尽或需按 `R2` 升档时，不要对角色池成员调用 `swarm{action:"model"}`；先落地已有状态并退休旧成员，再通过 `swarm{action:"add"}` 添加携带新 `Route:` 行与接管契约的替代成员。

## 3. Brief、前言与 `Route:` 行

`agy` 车道没有外部 runner 替你拼接前言，因此每次 `swarm{action:"add"}` 的 `brief` 必须严格遵循以下结构：

1. **第一行——字面 `Route:` 行**（格式见 [SKILL.md](SKILL.md)「两阶段路由」）：
   ```text
   Route: role=worker tier=mainstay dial=gemini-4-hydrogen[high]
   ```
2. **第二行——显式读取前言指令**，按绝对路径指向 `<plugin-root>/skills/orchestration/` 下的对应契约：
   - `worker-*` 成员：`Before doing anything else, read <plugin-root>/skills/orchestration/lane-preamble.md and follow it.`
   - `explorer-*` 或 `advisor-*` 成员：`Before doing anything else, read <plugin-root>/skills/orchestration/lane-preamble-report.md and follow it.`
3. **五部交付契约**：`# Objective`、`# Files`、`# Interfaces`、`# Constraints`、`# Verification`（默认省略步骤，见 `SKILL.md`）。
4. **消息板回报说明**：告知成员其从零上下文启动、要求 `worker` 在最后一次编辑后自行执行 `# Verification` 所列检查，并在完成时于消息板发送 `@coordinator [done] ...`（遇到契约缺口则发 `@coordinator [gap] ...`），其中 `worker` 结论按 30 行以内 `WORKER REPORT` 收尾。

## 4. 后续发帖、会话续用与返工上限

- **带路由的 `post_message`。** 凡提及角色池成员（`@worker-api`、`@explorer-auth`、`@advisor-arch`）、`@all` 或频道（`@#area`）的 `post_message`，第一行必须是与目标一致的 `Route:` 行（含 `role`、`tier`、`dial`，以及高档位所需的 `basis` / `ref`）。只提 `@coordinator`、`@narrator`、`@monitor` 或不带 `@` 点名的状态贴不受此约束。
- **会话续用窗口（1 小时）。** 对在飞或休眠成员发返工票、修正契约或同区新票前，先查 `read_board{status: true}` 返回的 `last_post_time`。若时间不明或距今已超过 1 小时，或该契约在该成员会话中已达到两次返工上限（总计三次尝试），先落地成果并 `swarm{action:"kill"}` 旧成员，再以对应档位与拨盘 `swarm{action:"add"}` 新成员。
- **验证归属。** 与 `codex` runner 不同，`swarm` 没有退出后的自动重跑壳：`worker` 自己在最后一次编辑后运行 `# Verification` 全部命令，并在 `[done]` 帖中附带实际命令、退出码与输出尾部；主代理在 Tier 1 验收时对照工作树抽检。

## 5. 路由门（`hooks/route-gate.py`）

插件级 `PreToolUse` 钩子 `hooks/route-gate.py` 会校验每一次 `swarm` 与 `post_message` 调用，不合规则返回 `{"decision": "deny", "reason": "gemini-advisor route gate: ..."}`：

1. **成员命名与隔离。** `narrator` / `monitor`（及 `-N`）之外的 `add` 成员名必须以 `explorer`、`worker` 或 `advisor` 开头（小写连字符）；`explorer` 与 `advisor` 必须使用 `workspace: "inherit"`；`advisor` 必须省略 `fork`；在 `Orchestrator (Carbon)`、`Orchestrator (Argon)` 与 `Orchestrator (Neon)` 会话中，`worker` 的 `add` 与单成员 `post_message` 都必须具备 `workspace: "share"` 或 `"branch"`。
2. **路由行与拨盘。** `add` 的 `brief` 与需要路由的 `post_message` 第一行必须是合法 `Route:` 行，`role` 与成员前缀匹配，`dial` 与归一化后的 `model` 参数（或 `tier=same-model` 时的会话模型）一致，且位于 [routing-profile.md](routing-profile.md)（`Antigravity 候选`）对应格子内。
3. **依据与同模。** `crux` 与 `rescue` 必须带合法的 `basis` 与非空 `ref`；`tier=same-model` 只限 `worker`，在 `add` 与 `post_message` 上都要求会话模型可解析、`basis=same-model` 且拨盘匹配当前会话模型。
4. **`post_message` 与就地切模型检查。** 单一角色池成员的 `post_message` 所写拨盘必须与历史中该成员 `swarm` `add` 时的拨盘一致；对角色池成员调用 `swarm{action:"model"}` 会被拒绝，强制经带路由的新 `add` 替换。
5. **缺 Python 时 fail-open。** 若 `hooks.json` 未找到可用 Python 运行时，向 stderr 写一行提示并输出 `{"decision": "allow"}`。
