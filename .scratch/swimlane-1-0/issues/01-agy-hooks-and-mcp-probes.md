# 01 — Antigravity 1.5.30 钩子、`Orchestrator`、`swarm` 与薄 MCP 机制第 0 阶段实机探针

Status: resolved

依据：Phase 0 探针计划（为 `gemini-advisor 1.0.0` 起草 ADR 0004、设计规格与拆分工单消解平台运行时未知项）。

## 运行环境基线（2026-12-12 实测）

- **WSL（Linux）：** `agy` `1.5.30`，`node` `v24.19.0`，`python3` `3.12.3`，`codex` `codex-cli 0.177.3`
- **Windows（WSL 互操作实测）：** `agy.exe` `1.5.30`（`%LOCALAPPDATA%\agy\bin\agy.exe`），`node.exe` `v24.19.0`，`codex` `codex-cli 0.177.3`
- **临时探针插件隔离：** 于 `/tmp/ga-probe-phase0/ws/.agents/plugins/probe-hook/` 构建工作区原生插件（含 `plugin.json`、`mcp_config.json`、`mcp-probe.mjs`、`hooks.json`、`hook-logger.py`）。所有日志均脱敏，不记录任何环境变量值。
- **插件参数发现：** 尝试传入 `--settings '{"plugins":{"gemini-advisor":{"enabled":false}}}'` 时 `agy` 以退出码 `1` 报错 `Error: --settings: unknown setting "plugins"`（`plugins` 开关位于 `~/.gemini/config/config.json`，不属于 `antigravity-cli/settings.json`）。鉴于已安装的 `gemini-advisor 0.3.0` 仅注册 `Stop`（仅在存在 `.gemini-advisor/pending/*.json` 时拦截）与 `PreToolUse(swarm|post_message)`，Probe 1a/1b/2/3 不受干扰；Probe 1c（`swarm`）通过在 brief 首行写合规 `Route:` 行使 `0.3.0` 路由门放行，从而完整观测底层行为。

## 探针结果汇总

### 探针 0：临时插件校验与 `mcp_config.json` 路径展开
- **命令：** `agy plugin validate /tmp/ga-probe-phase0/ws/.agents/plugins/probe-hook --strict --json`
- **结果：** 退出码 `0`，识别 `components: {"agents": 0, "hooks": 1, "mcpServers": 1, "rules": 0, "sidecars": 0, "skills": 0}`，仅 1 条关于缺 `logo` 的 `note`。
- **`${PLUGIN_ROOT}` 实测：** `mcp_config.json` 中 `"args": ["${PLUGIN_ROOT}/mcp-probe.mjs"]` 在运行时正确展开并启动 `mcp-probe.mjs`（完成 `initialize`、`notifications/initialized`、`tools/list`）；钩子子进程环境中同样注入了 `PLUGIN_ROOT`。

### 探针 1：`SessionStart` 注入、`invoke_subagent`、`swarm` 子 worker 隔离与洁净环境
1. **1a — `SessionStart` 注入（`--model gemini-4-hydrogen-low`）：**
   - 退出码 `0`。输出 `injectSteps: [{"systemMessage": {"systemMessage": "PROBE_CARD_MARKER_9182: ..."}}]` 后，模型直接回复 `9182 PROBE_CARD_SEEN`。
   - `SessionStart` stdin 键（共 9 个）：`["artifactDirectoryPath", "conversationId", "cwd", "hookEventName", "lastUserInput", "modelName", "rootConversationId", "transcriptPath", "workspacePaths"]`。注意：负载**不含**入口类型字段（无 `entrypoint`）或 `permissionMode`。
2. **1b — `invoke_subagent(TypeName="research")` 子代理行为：**
   - 退出码 `0`。`SessionStart` 与 `PreInvocation` **均在子代理内触发**。
   - 识别字段：父会话 `conversationId` 与 `rootConversationId` 相等（`stdin_conv_eq_root: true`，均以 `289e8323` 开头）；子代理中 `conversationId`（`7ccb7ac1`）与 `rootConversationId`（`289e8323`）**不相等**（`stdin_conv_eq_root: false`）。
3. **1c — `swarm` 子 worker 行为与 MCP 可见性（`--model gemini-4-hydrogen-high`）：**
   - 退出码 `0`。`worker-probe` 写入 `swarm_probe.txt`（内容 `ok`）并运行 `node -e` 后在看板回报：`@coordinator [done] (1) probe_readonly in tool list: no; (2) write_file created /tmp/ga-probe-phase0/ws/swarm_probe.txt with "ok"; (3) env check output: true true false`。
   - **关键发现：**
     - **子 `swarm` worker 确实被屏蔽 MCP**：工具列表中不存在 `probe_readonly`。
     - **子 `swarm` worker 不触发工作区插件钩子**：`hooks.jsonl` 中仅记录到协调者（`3b997601`）的 `SessionStart`、`PreToolUse_Swarm` 与 `PreInvocation`，未触发子 worker 的 `SessionStart` 或 `PreToolUse_WriteEdit`。
     - **子 `swarm` worker 壳环境隔离标示**：其 `run_command` 进程内 `ANTIGRAVITY_CONVERSATION_ID` 与 `ANTIGRAVITY_ROOT_CONVERSATION_ID` 均非空且互不相等（`false`）。
4. **1d — 洁净环境下钩子进程变量与嵌套继承陷阱（`env -u ANTIGRAVITY_*`）：**
   - 当外层已运行另一个 `agy` 会话时，子进程会继承外层壳的 `ANTIGRAVITY_*` 变量；经 `env -u` 清除继承变量后实测，`agy` 自身注入钩子子进程的 `ANTIGRAVITY_`/`PLUGIN_` 变量只有 `["ANTIGRAVITY_CONVERSATION_ID", "PLUGIN_ROOT"]`（不含 `ANTIGRAVITY_ROOT_CONVERSATION_ID`）。
   - **裁决：** 钩子判断「是否子代理」**必须**使用 stdin JSON 中的 `data.get("conversationId") != data.get("rootConversationId")`（两者均为非空字符串且不等时跳过），绝不能依赖进程环境变量 `ANTIGRAVITY_CONVERSATION_ID == ANTIGRAVITY_ROOT_CONVERSATION_ID`。而在 `run_command` 启动的 `dispatch.mjs` / `run-codex.mjs` 进程中，`ANTIGRAVITY_CONVERSATION_ID` 可靠存在并可用于自动回填 `main_session_id`（需确认是否透传给 `codex` 或仅供运行器读取写入台账）。

### 探针 2：`PreToolUse(write_file|edit_file)` 同消息 `Unit:` 落盘时机与首次拒绝放行
1. **2a — 同消息 `Unit:` 落盘时机（`--model gemini-4-hydrogen-high`）：**
   - 退出码 `0`。模型在首条回复中同时输出 `Unit: probe-edit who=self basis=local-test` 与 `write_file` 调用。
   - **实测结果：** 在第 1 次 `PreToolUse(write_file)`（`stepIdx: 2`）触发当下读取 `transcriptPath`（指向 `transcript_full.jsonl`）：
     - `last_3_types` 为 `["USER_INPUT", "PLANNER_RESPONSE"]`；
     - **`has_unit_probe_edit` 为 `true`**（`PLANNER_RESPONSE` 的 `content` 字段已先于 `PreToolUse` 刷盘）；
     - `USER_INPUT` 的 `step_index` 为 `0`（被拒绝并在同回合重试时仍保持 `0`）；
     - `toolCall.name` 为 `"write_file"`，`toolCall.args` 键为 `["Content", "Path"]`（带覆写时含 `"Overwrite"`）。
   - 第 1 次返回 `decision: "deny"` 后，模型依据 `reason` 重试 `write_file`（`stepIdx: 4`）成功，写入 `p2.txt`。
2. **2b — `edit_file` 匹配验证：**
   - 退出码 `0`。`PreToolUse` 精确命中 `toolCall.name == "edit_file"`，`toolCall.args` 键为 `["Path", "Replacement", "Target"]`。
3. **裁决：** Antigravity 相比 Claude Code 具有决定性优势——同消息中的 `Unit:` 行在 `PreToolUse` 触发时**已写入 `transcript_full.jsonl`**。因此 `edit-gate.py` 无须承受「同消息合法写入被误拒一次」的代价，可以直接从最新用户边界（`USER_INPUT` 或已完成的 `exit_plan_mode` 结果）之后扫描 `PLANNER_RESPONSE.content` 判定，无合法编程阶段 `Unit:` 行再执行每条用户消息硬拒一次（状态标记使用 `(conversationId, last_user_step_idx)` 排他创建）。

### 探针 3：`Orchestrator` 模式、`exit_plan_mode` 门禁与 MCP `overwrite`
1. **3a — `Orchestrator (Neon)` 规划 → `exit_plan_mode` → 执行模型切换（`--model gemini-pro-orchestrator-neon`）：**
   - 退出码 `0`，全链路一次走通。
   - **重要模型名发现：** `Orchestrator (Neon)` 会话在钩子 stdin `modelName` 中**并不传递 `gemini-pro-orchestrator-neon`**，而是直接传递当前阶段激活的具体模型标识：
     - 规划阶段（`SessionStart`、`PreInvocation` 0–3、`PreToolUse_MCP`、`PreToolUse_ExitPlan`、`PostToolUse_ExitPlan`）：`modelName: "gemini-4-neon-xhigh"`；
     - 执行阶段（`exit_plan_mode` 放行后的 `PreInvocation` 4–6、`PreToolUse_WriteEdit`）：`modelName: "gemini-4-hydrogen-xhigh"`。
   - **`exit_plan_mode` 门禁实测：**
     - 第 1 次调用 `exit_plan_mode`（`toolCall.args` 键 `["plan"]`，无 `Unit:` 行）被 `PreToolUse` 拒绝（`PROBE_PLAN_GATE_DENY`），记录为 `GENERIC` `status: "ERROR"`。
     - 规划模型依据拒绝理由在首行补上 `Unit: write-orch-txt` 后第 2 次调用 `exit_plan_mode` 放行；随后产生 `GENERIC`（`status: "DONE"`, `content` 末尾为 `"Plan mode is off."`）与 `SYSTEM_MESSAGE`（`source: "SYSTEM"`, `"Plan mode is off: this turn runs on the execution model..."`），紧接着执行模型切换为 `gemini-4-hydrogen-xhigh` 并调用 `write_file` 完成写入与读回校验。
   - **Plan 模式 MCP 访问实测：**
     - 3a 中带 `readOnlyHint: true` 的 `probe_readonly` 在 Plan 模式下成功执行。
     - 补充探针 1d（`task-164`）中带 `readOnlyHint: false` 的 `probe_write` 在 `Orchestrator (Neon)` Plan 模式下**同样成功执行**，未被宿主计划模式拦截。因此 `plan-gate.md` 与 `SKILL.md` 需在规则层面禁止规划阶段调用 `scene="work"`（或由运行器/文档约束），而 `scene="plan"` 与 `scene="check"` 可直接在 Plan 模式下调用。
2. **3b — `PreToolUse` 对 MCP 工具的 `overwrite` 嵌套参数机制：**
   - **关键发现（与初始假定不同）：** Antigravity 中模型通过内置 `call_mcp_tool` 调用 MCP 工具，因此 `PreToolUse` 收到的 `toolCall.name` 为 `"call_mcp_tool"`，`toolCall.args` 键为 `["Arguments", "ServerName", "ToolName"]`（其中 `ServerName` 为 `"<plugin>_<server>"`，如 `"probe-hook_probe-srv"`，`Arguments` 为 JSON 对象 `dict`）。
   - 3a 中直接在 `overwrite` 顶层返回 `{"_injected_conv_id": ...}` 时，仅修改了 `call_mcp_tool` 自身顶层参数，MCP 服务端实际收到 `has_injected_conv_id: false`。
   - 3b 将 `hook-logger.py` 改为浅合并修改顶层 `"Arguments"` 键（`{"decision": "allow", "overwrite": {"Arguments": {**raw_inner, "_injected_conv_id": cid}}}`）后，退出码 `0`，`mcp-probe.mjs` 实测收到 `has_injected_conv_id: true` 且 `injected_conv_id_prefix` 匹配会话 ID。
   - **matcher 修正结论：** `hooks.json` 中用于 MCP 参数注入的 `PreToolUse` `matcher` 必须匹配 `"call_mcp_tool"`（可保留 `.*<tool>.*` 兼容直露工具名），并在钩子脚本中根据 `ServerName` 与 `ToolName` 过滤目标工具、通过覆写 `Arguments` 完成会话 ID 注入。

### 探针 4 & 5：Codex `--image` 与 Windows 互操作校验
1. **Codex `--image` 与 `--output-schema`（WSL + Windows）：**
   - WSL 与 Windows 两侧 `codex-cli 0.177.3` 均原生支持 `codex exec` 与 `codex exec resume` 的 `-i, --image <FILE>...` 以及 `--output-schema <FILE>`（注意：`--output-schema` 标注 `Not supported with review` 子命令，我们本就走 `codex exec` 报告模式，不受影响）。
2. **Windows 端 `agy.exe plugin validate`：**
   - 将 `probe-hook` 复制到 `%LOCALAPPDATA%\Temp\ga-probe-phase0\probe-hook` 后，运行 `agy.exe plugin validate ... --strict --json` 退出码 `0`，识别 `hooks: 1`、`mcpServers: 1`，仅 1 条缺 `logo` 的 `note`。
   - 探针互操作小坑记录：从 WSL 调 `cmd.exe` 或 `agy.exe` 时需显式重定向 `< /dev/null` 并避免 `cmd.exe` 在 UNC 路径下无超时阻塞（`powershell.exe -NoProfile` + `< /dev/null` 稳定快速返回）。

## 对 ADR 0004 设计的关键输入定论

1. **`SessionStart` 注入可行且不靠环境变量识别子代理：** 用 `data.get("conversationId") != data.get("rootConversationId")` 豁免 `invoke_subagent` 子代理；同时在 `plugins/gemini-advisor/rules/AGENTS.md` 保留几行极简兜底说明以应对 `/compact` 或跨宿主（无 `SessionStart` 注入异常场景）。
2. **`edit-gate.py` 零误拒可行：** 因 `PLANNER_RESPONSE.content` 在 `PreToolUse(write_file|edit_file)` 触发前已落盘，可直接检查最近用户边界（最新 `USER_INPUT` 或已完成 `exit_plan_mode` 之后）是否存在合法 `Unit:` 行，不再像 `fable-advisor` 那样需要为同消息误拒兜底。状态文件按 `(conversationId, last_user_step_idx)` 排他创建实现「每条用户消息仅硬拒一次」。
3. **`plan-gate.py`（`PreToolUse` `exit_plan_mode`）全链路可行，且可识别 `exit_plan_mode` 作为 `edit-gate.py` 放行凭据：** `exit_plan_mode` 被放行后会在 `transcript_full.jsonl` 产生 `GENERIC`（`status: "DONE"`, `"Plan mode is off."`），`edit-gate.py` 可直接以此后置放行规划已批准的执行阶段写入。
4. **`Orchestrator` 识别不能再硬编码 `gemini-pro-orchestrator*`：** 钩子收到的 `modelName` 是具体 `gemini-4-neon-xhigh` / `gemini-4-hydrogen-xhigh`，插件无需再维护复杂的 `ORCHESTRATOR_SLUGS` 绕行逻辑（新架构退役角色池后也不存在双层 `swarm` 套娃问题）。
5. **薄 MCP 注入契约定型：** 必须拦截 `call_mcp_tool`（按 `ServerName == "gemini-advisor_codex-advisor"` 与 `ToolName` 筛选），通过 `overwrite: {"Arguments": ...}` 注入会话 ID；且实测确认子 `swarm` worker 无法调用 MCP 工具，必须同时保留 `dispatch.mjs` CLI 通道供子 worker 调用。
6. **Plan 模式下 `readOnlyHint: false` 的 MCP 工具不会被宿主自动阻断：** 需在技能正文与（可选）门禁规则中明确规划阶段不得直接派发 `scene="work"`（或提示需在方案批准后执行）。

## 清理验证

- `/tmp/ga-probe-phase0` 已删除并确认 `No such file or directory`。
- Windows `%TEMP%\ga-probe-phase0` 已删除并确认 `No such file or directory`。
- `~/.gemini/antigravity-cli/mcp/probe-hook_probe-srv` 临时 MCP 缓存已清理。
- 进程检查 `pgrep -af 'mcp-probe|probe-hook|ga-probe-phase0'` 无残留探针进程。
- `git status -sb` 仅包含本探针报告文件。
