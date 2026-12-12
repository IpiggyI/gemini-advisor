# gemini-advisor

本仓库的公共词汇表：钉死核心术语，供编排、门禁与版本说明统一取词。只定义「是什么」，历史演变留在 ADR 0004。

## Language

### 护栏与门禁

**session start（`hooks/session-start.py`）**:
Antigravity 插件级 `SessionStart` 钩子，fail open。通过 stdin `conversationId != rootConversationId` 豁免 `invoke_subagent` 子代理，支持 `GEMINI_ADVISOR_SKIP_CARD=1` 跳过；在父会话注入展开 `{plugin_root}` 的判断卡 `delegation-card.md`，并用 `lstat` 与重解析点检测安全清理 `<cwd>/.gemini-advisor/{receipts,running,state}/` 中超过 7 天的过期文件（保护活跃 pending 契约对应的回执与验证日志）。
_Avoid_: 用环境变量 `ANTIGRAVITY_CONVERSATION_ID` 判断子代理；随手跟踪或删除符号链接 / Windows junction。

**plan gate（`hooks/plan-gate.py`）**:
Antigravity 插件级 `PreToolUse(exit_plan_mode)` 钩子，fail open；豁免子代理。校验方案文本含至少一行合规 `Unit:` 行（`who=codex` 时必须带 `scene=`）；若方案声明 `Plan: complex`，同时校验四栏合并标题（「一致结论」「采纳增量」「代码核验排除项」「待拍板分歧」）以及已完成的 `scene=plan` `Codex: <64位hex>` 回执。
_Avoid_: 将普通单一文件改动强行升级为 `Plan: complex`；在规划态提前触发 `scene=work`。

**edit gate（`hooks/edit-gate.py`）**:
Antigravity 插件级 `PreToolUse(write_file|edit_file)` 钩子，fail open。自动豁免子代理、工作区外路径、裸系统临时目录（不豁免临时盘符下的仓库子目录）以及仓库协调件与状态目录（`.scratch/**`、`.memory/**`、`.gemini-advisor/**`、`.trellis/**`、`docs/adr/**`、`docs/agents/**`、`CONTEXT.md`、`AGENTS.md`、`GEMINI.md`）。检查最近一次 `USER_INPUT`（`USER_EXPLICIT`）之后是否存在已批准的 `exit_plan_mode`（`Plan mode is off`）或可见 `PLANNER_RESPONSE.content` 里的编程阶段 `Unit:` 行（`who=self` 且 `basis` 非只读意图词）；均不满足时按 `(conversationId, last_user_step_idx)` 原子排他创建锁文件，每条用户消息硬拒绝一次，同消息二次重试放行防死循环。
_Avoid_: 扫描 `PLANNER_RESPONSE.thinking` 放行写入；在同消息已有合规 `Unit:` 行时仍误拒一次；误判项目内名为 `temp/` 的源码目录为系统临时目录。

**command gate（`hooks/command-gate.py`）**:
Antigravity 插件级 `PreToolUse(call_mcp_tool|run_command)` 钩子，fail open，经 `run-hook.sh` 壳内建读入快速短路。对 `ServerName == "gemini-advisor_codex"` 的 4 个工具调用浅合并返回 `overwrite.Arguments._injected_conv_id`；对 `run_command` 用 `shlex` 拆段，阻断同句以 `node` 调运行器/派发器与 `sleep`/`while`/`until`/`pgrep` 轮询组合（不误拦 `grep ... | while` 或参数引号内字面量）。
_Avoid_: 阻断常规 `swarm`/`post_message` 调用；拦下不含运行器脚本的普通 shell 命令。

**receipt gate（`hooks/receipt-gate.py`）**:
Antigravity 插件级 `Stop` 钩子，fail open。在 `.gemini-advisor/pending/*.json` 存在未完成或非 `complete` 回执且无新鲜（`< 180s`）running 标记时，返回 `{"decision": "continue", "reason": "..."}` 阻止主会话宣称完工，并展开 `{plugin_root}` 给出 `run-codex.mjs` 与 `wait-receipt.mjs` 恢复命令。
_Avoid_: 在 `USER_CANCELED` 或 `ERROR` 终止态拦截；沿用不存在的 `claude-plugin` 或 `.fable-advisor/` 路径。

**决策类型门**:
针对工作决策节点的通用清单（planning 阶段 3 项走 `codex` `scene=plan` + 用户拍板：确定架构/数据迁移/API 形态或重构策略、推翻既定方案、修改公共接口或跨模块依赖；execution 阶段 2 项：放宽验收标准交用户、同一问题两次失败派 `codex` `scene=check`）。琐碎常量微调、文案润色或单行配置修改豁免该门禁。
_Avoid_: 与机械脚本门禁混淆；写成按文件行数或步数触发。

### 调度原语与机制

**`Unit:` 行**:
工作单元责任与依据声明，格式：`Unit: <name> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] basis=<reason>`。`who=codex` 必带合法 `scene=`；非 `codex` 不带 `scene=`；`basis` 含只读词（`只读`/`排查`/`诊断`/`readonly`/`investigate`/`diagnose`）时不可授权写码。
_Avoid_: 重新启用 0.3.0 的三角色 × 三档 `Route: role=... tier=... dial=...` 语法（已退役：`route gate`、`explorer`/`worker`/`advisor` 角色池、档位 `mainstay`/`crux`/`rescue`、`姿态`/`posture`、`架构师`/`architect`、`填充表`、`定位/segment`、`lanes-agy.md`）。

**判断卡（`delegation-card.md`）**:
`SessionStart` 在父会话注入的高密度提示卡，包含三条委派默认（定死后端 → `codex` `work`、宽读取 → `invoke_subagent(research)`、`2+` 不重叠可写模块 → 条件授权原生 `swarm`）、五项决策类型门、`advisor_review` 触发句与两条用户覆写原话（`orchestrate throughout` / `do it yourself this time`）。配合常驻兜底规则 `rules/AGENTS.md`（≤ 800 字符）应对长对话 `/compact` 滑出。
_Avoid_: 在开场卡片塞入长篇 CLI 手册或超出 3,000 字符上限。

**Codex 四场景（`plan`、`check`、`work`、`review`）**:
取代角色池填充表的四场景两级拨盘结构（`## Codex scenes`），定义在 [`plugins/gemini-advisor/skills/orchestration/routing-profile.md`](plugins/gemini-advisor/skills/orchestration/routing-profile.md)：`plan`（只读独立出案，`report`）、`check`（只读事实核查与根因定位，`report`）、`work`（独立隔离实现，`implement`）、`review`（第 3 层跨厂商审查，`report`）。全场景默认 `gpt-6.3-astra[medium]`，仅在附带非空 `escalate_reason` 时升至 `gpt-6.3-astra[high]` 或 `gpt-6.3-astra[xhigh]`，全场景禁用 `low`。
_Avoid_: 使用 `gpt-6.3-astra[low]`、`ultra`、`persistent` 或跨场景省略 `escalate_reason` 升级；将已剔除的 `gemini-3.8-flash`、`gemini-4-argon`、`gpt-6-luna` 或裸型号简称（`astra`、`sol`、`hydrogen`、`neon`、`carbon`）写进随包产物。

**薄 MCP 服务（`codex`）与双模 CLI**:
本地零依赖 stdio JSON-RPC 2.0 服务 `scripts/mcp-server.mjs`（服务键 `codex`，AGY `ServerName` 为 `gemini-advisor_codex`），暴露 `advisor_dispatch`、`advisor_review`、`advisor_status`、`advisor_doctor`（默认 `async: true`，`async: false` 超 50s 降级返回 `running_in_background` 而不杀后台进程），底层与 CLI `scripts/dispatch.mjs` / `scripts/wait-receipt.mjs` 共用 `runner-common.mjs`、`telemetry.mjs` 与 `run-codex.mjs`。由于原生 `/swarm` 子 worker 屏蔽 MCP，子 worker 通过 `run_command` 直接调用 CLI `dispatch.mjs`（壳桥接 worker 优先使用 `gemini-4-hydrogen[high]`）。
_Avoid_: 保留已剔除的 `grok`/`cursor`/`claude-plugin`/`handoff-lane` 分支；在 `advisor_doctor` 运行 `codex exec` 探测登录态或输出环境变量值；在 `run_command` 外包轮询死循环。

**拨盘（dial）**:
具体模型与推理强度写法 `model[a*, b]`：方括号内列出格内允许强度，多档用 `*` 标明默认，单档不带 `*`。
_Avoid_: 直接对比不同家族的强度名；把静态白名单兼容列表混同于路由档案当前生效格。

**续用窗口与返工上限**:
自前次回执 `lane_finished_at` 起 `1 hour` 内可传 `resume_session_id` 续用同一 Codex 会话；超时须新开会话或提供非空 `allow_stale_reuse_reason`。每张契约同一会话最多 3 次尝试（初派 + 2 次返工）。
_Avoid_: 用包含验证耗时的 `finished_at` 计算续用窗口。

### 交付契约、产物与观测

**交付契约（spec）**:
五部任务书（`Objective` / `Files` / `Interfaces` / `Constraints` / `Verification`），配合对应 `scenes/<scene>.md` 模板注入提示词；契约未写死的边界内细节归执行单元自主决定。
_Avoid_: 把实现教程写进契约；把 `Files` 视作不得精简阅读的穷尽清单。

**批次验收**:
全量套件、打包、构建或跨契约共享环境的宽检查集中在相关单元全部合入后统一执行一次；单卡 `Verification` 在 `run-codex.mjs` 内逐票自跑并记录于回执，已通过项不重复自跑。
_Avoid_: 每改动一步就重跑全局耗时验收，或把「归批次」误读为免验。

**交付物**:
随插件发布、进双语孪生（`docs/zh/`）、受测试或版本说明约束的仓库产物：`plugins/gemini-advisor/**`（含 `rules/`、`hooks/`、`scripts/`、`skills/`、`mcp_config.json`、`hooks.json`）、`tests/**`、`scripts/audit-telemetry.py`、`README.md`、`docs/zh/**`、`docs/manuals/**`。

**协调件**:
主代理组织规划、记录架构裁定与管理发布的文档与状态：`CONTEXT.md`、`AGENTS.md`、`docs/adr/**`、`docs/agents/**`、`.scratch/**`、`.agent-discuss/**`、`.gemini-advisor/**`，以及 `plugins/gemini-advisor/plugin.json` 的 `"version"` 字段。

**版本说明书**:
每个发布版本对应一份独立自包含中文 HTML（`docs/manuals/<version>.html`），第一部分详述当前版本行为，第二部分逐条对照上一版本改动与迁移事项。

**台账与现场审计（`telemetry.jsonl` / `flag.py` / `audit-telemetry.py`）**:
`hooks/telemetry.py` 与 `scripts/telemetry.mjs` 共同向 `~/.gemini-advisor/telemetry.jsonl` 追加单行 ≤ 4096 字节的 `v: 1` 事件；`scripts/flag.py` 写入 `~/.gemini-advisor/flags.jsonl` 关联最近 `spec_hash`；`scripts/audit-telemetry.py` 支持多 `--home` 合并、`--since` `mtime` 预过滤与 `--redact` 仓库别名脱敏。
_Avoid_: 在台账、钩子日志或审计输出中写入环境变量值、敏感凭据或未脱敏客户仓库路径。
