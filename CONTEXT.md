# gemini-advisor

本仓库的公共词汇表：钉死核心术语，供编排、门禁与版本说明统一取词。只定义「是什么」，历史演变留在 ADR 0004。

## Language

### 护栏与门禁

**session start（`hooks/session-start.py`）**:
Antigravity 插件级 `SessionStart` 钩子，fail open。通过 stdin `conversationId != rootConversationId` 豁免 `invoke_subagent` 子代理，支持 `GEMINI_ADVISOR_SKIP_CARD=1` 跳过；在父会话注入展开 `{plugin_root}` 的判断卡 `delegation-card.md`，并用 `lstat` 与重解析点检测安全清理 `<cwd>/.gemini-advisor/{running,receipts}/` 中超过 7 天的过期文件（保留近期回执与活跃 pending 契约关联文件，不建基线或会话状态文件）。
_Avoid_: 用环境变量 `ANTIGRAVITY_CONVERSATION_ID` 判断子代理；创建全盘 Git 基线或 `state/sessions/*.json`；随手跟踪或删除符号链接 / Windows junction。

**plan gate（`hooks/plan-gate.py`）**:
Antigravity 插件级 `PreToolUse(exit_plan_mode)` 钩子，fail open；豁免子代理。校验代码块外的标准三/四列 Markdown 分工表（或旧单行 `Unit:` 兼容声明）；若方案声明 `Plan: complex`（或复杂方案标记），同时校验四栏合并标题（「一致结论」「采纳增量」「代码核验排除项」「待拍板分歧」）以及已完成的 `scene=plan` `Codex: <12-64位hex>` 唯一前缀回执。核心返回 `no_approved_plan` 且宿主层确认轨迹可读、本回合无未批 `Plan-ID:` 表、无 `撤销` 口令且无活动 `work` 锁冲突时，放行单行无表 `who=self` 小改交接；已闭环表放行仅含只读或提交交接意图的方案，同一批准周期任一载体累计 2 次非 `ACCEPT` 裁决时硬拒。
_Avoid_: 将普通单一文件改动强行升级为 `Plan: complex`；在规划态提前触发 `scene=work`；把声明包裹在代码块围栏内。

**edit gate（`hooks/edit-gate.py`）**:
Antigravity 插件级 `PreToolUse(write_file|edit_file)` 钩子，fail open。自动豁免子代理、工作区外路径、裸系统临时目录（不豁免临时盘符下的仓库子目录）、协调件目录以及通用外部运行标记正则 `^\.[a-z0-9-]+-advisor/running/[0-9a-f]{64}\.json$`。交付物编辑须存在已获 `批准 P<n>`（支持小写 `p` 及整条消息纯 `批准` / `豁免，批准`）且含 `self` 编程单元的当前表；核心返回 `no_approved_plan` 时，若宿主层确认轨迹可读、本回合无未批 `Plan-ID:` 表、无 `撤销` 口令、不撞任何有效活动 `work` 锁且存在合格单行无表 `who=self` 小改声明（或已返回成功结果的 `exit_plan_mode` 交接），允许放行。在途 `work` 契约的 `spec_files` 与未完成委派路径受锁定，完工后释放进入 R3 修补。未获批、无 `self` 单元或累计 2 次非 `ACCEPT` 裁决时持续拒绝。
_Avoid_: 恢复每条消息只拒一次的首拒锁；扫描 `PLANNER_RESPONSE.thinking` 放行写入；在随包代码中写入外部插件目录字面量；将 `exit_plan_mode` 入参灌入核心 `timeline`。

**command gate（`hooks/command-gate.py`）**:
Antigravity 插件级 `PreToolUse(run_command|call_mcp_tool)` 钩子，异常时放行。`run-hook.sh` 与 `run-hook.cmd`（Win32 `findstr /i` 临时文件快筛）先过滤，再拦下 `sleep`/`while`/`until`/`pgrep` 轮询包装、未闭环或达审查上限时的 `git commit`/`push`，以及任一载体累计 2 次非 `ACCEPT` 裁决后的后续 `advisor_review` MCP 调用。
_Avoid_: 阻断常规 `swarm`/`post_message` 调用；拦下不含运行器脚本或提交动作的普通命令；在 Windows `run-hook.cmd` 启动 `node.exe` 或展开不可信 JSON 为批处理变量。

**receipt gate（`hooks/receipt-gate.py`）**:
Antigravity 插件级 `Stop` 钩子，fail open。存在活跃审查子代理或新鲜（`< 180s`）运行中异步任务且无失联待办时返回 `allow` 允许挂起等待；否则在存在失联待办、不可读审查证据、未闭环批准周期或任一载体累计 2 次非 `ACCEPT` 裁决时返回 `continue`（保留 `continuationActive` 与非 `NO_TOOL_CALL` 一次续跑保护）。
_Avoid_: 在 `USER_CANCELED` 或 `ERROR` 终止态拦截；沿用不存在的 `claude-plugin` 或 `.fable-advisor/` 路径；在等待审查子代理回报时死循环阻断。

**`read-gate.py`（已下线）**:
1.2.0 已移除 `PreToolUse(read_file|view_file)` 钩子与 `.gemini-advisor/state/read-budget/` 记录，不再拦截或统计读取。

**决策类型门**:
五项决策以 `delegation-card.md` 为准。`plan-gate.md` 按规划与执行阶段分流。第 5 项只管实现或检查失败，审查同处连续两轮阻断按主技能停补。
_Avoid_: 与机械脚本门禁混淆；写成按文件行数或步数触发。

### 调度原语与机制

**标准三列 Markdown 分工表（与 `Unit:` 兼容回退）**:
工作单元责任与依据声明采用 `Plan-ID: P<n>` 配合标准三列 Markdown 表格（`| 单元 | 执行方 | 依据 |` 或 `| Unit | Who | Basis |`，可选第 4 列 `范围`/`Files`），`执行方` 支持自然写法（`主会话`/`self`、`Codex 执行`/`work`、`蜂群`/`swarm`、`调研`/`research`、`交叉审查`/`review`、`Codex 规划`/`plan`、`Codex 核查`/`check`），`Codex:` 默认展示 12 位短哈希（校验 12–64 位唯一前缀）。旧单行 `Unit: <name> who=<...> [scene=<...>] [files=<...>] basis=<...>` 仅作解析回退。
_Avoid_: 重新启用 0.3.0 的三角色 × 三档 `Route: role=... tier=... dial=...` 语法（已退役：`route gate`、`explorer`/`worker`/`advisor` 角色池、档位 `mainstay`/`crux`/`rescue`、`姿态`/`posture`、`架构师`/`architect`、`填充表`、`定位/segment`、`lanes-agy.md`）。

**判断卡（`delegation-card.md`）**:
`SessionStart` 在父会话注入反形式主义两问（值得一次车道级派发吗、不经跨厂商评审是否可能出问题；拿不准则亮表）、单行小改声明示例、表格规范、五项决策门、对面厂商审查入口和用户覆写原话（`orchestrate throughout` / `do it yourself this time`）。无依赖调研默认同回合并发 `research`（显式 `Model="flash"`、`Role` 写明任务意图），派车道划算时文件不相交的后端工作默认并发异步 `scene=work`。常驻规则见 `rules/AGENTS.md`。
_Avoid_: 在判断卡重复运行器手册或突破 `tests/test_context_budget.py` 的单文件与总预算。

**Codex 四场景（`plan`、`check`、`work`、`review`）与 Gemini 评审拨盘**:
四场景两级拨盘结构（`## Codex scenes`）与表外独立 Gemini 评审拨盘 `gemini-4-hydrogen[high*, xhigh]`（常规 `Model="flash"`，深度 `Model="pro"`）定义在 [`plugins/gemini-advisor/skills/orchestration/routing-profile.md`](plugins/gemini-advisor/skills/orchestration/routing-profile.md)。`plan`（`report`）、`check`（`report`）、`work`（`implement`）、`review`（`report`）默认 `gpt-6.3-astra[medium]`，推荐升级档 `gpt-6.3-astra[high*, xhigh]`。任何非默认组合均须使用安全标识符并提供非空 `escalate_reason`。
_Avoid_: 将推荐档当作白名单，或在执行失败时静默回退；将 Gemini 评审拨盘混入 `## Codex scenes` 表格。

**薄 MCP 服务（`codex`）与双模 CLI**:
本地零依赖 stdio JSON-RPC 2.0 服务 `scripts/mcp-server.mjs`（服务键 `codex`，AGY `ServerName` 为 `gemini-advisor_codex`），暴露 `advisor_dispatch`、`advisor_review`、`advisor_status`（必填 `cwd`）、`advisor_doctor`，并在派发前按 `inputSchema.properties` 校验参数并拒绝未知键。底层与 CLI `scripts/dispatch.mjs` / `scripts/wait-receipt.mjs`（输出并支持 12 位短哈希前缀）共用 `runner-common.mjs` 与 `run-codex.mjs`。`scene=work` 按 `spec.files` 运行前后 SHA-256 摘要判 `changed_files`；`advisor_review` 按单文件向上找最近 `.git` 收集差异，非 UTF-8 文件输出编码诊断并冻结原始字节 `review_sha256`。
_Avoid_: 保留已剔除的 `grok`/`cursor`/`claude-plugin`/`handoff-lane` 分支；在 `advisor_doctor` 运行 `codex exec` 探测登录态或输出环境变量值；在 `run_command` 外包轮询死循环；恢复整树 `collectChangedFiles()`/`work_snapshot`/`coverage_snapshot`。

**拨盘（dial）**:
具体模型与推理强度写法 `model[a*, b]`：方括号内列出格内允许强度，多档用 `*` 标明默认，单档不带 `*`。
_Avoid_: 直接对比不同家族的强度名；把静态白名单兼容列表混同于路由档案当前生效格。

**续用窗口、按载体审查上限与返工上限**:
自前次回执 `lane_finished_at` 起 `1 hour` 内可传 `resume_session_id` 续用同一 Codex 会话；超时须新开会话或提供非空 `allow_stale_reuse_reason`。每张契约同一会话最多 3 次尝试（初派 + 2 次返工）。同一批准周期内任一审查载体（Codex `advisor_review` 或原生只读 Gemini 子代理）累计 2 次非 `ACCEPT` 裁决即硬停，交用户裁定。
_Avoid_: 用包含验证耗时的 `finished_at` 计算续用窗口；把两轮审查上限仅绑定在 `resume_session_id` 上。

### 交付契约、产物与观测

**交付契约（spec）**:
五部任务书（`Objective` / `Files` / `Interfaces` / `Constraints` / `Verification`），配合对应 `scenes/<scene>.md` 模板注入提示词；契约未写死的边界内细节归执行单元自主决定。
_Avoid_: 把实现教程写进契约；把 `Files` 视作不得精简阅读的穷尽清单。

**批次验收**:
全量套件、打包、构建或跨契约共享环境的宽检查集中在相关单元全部合入后统一执行一次；单卡 `Verification` 在 `run-codex.mjs` 内逐票自跑并记录于回执，已通过项不重复自跑。
_Avoid_: 每改动一步就重跑全局耗时验收，或把「归批次」误读为免验。

**交付物**:
随插件发布、进双语孪生（`docs/zh/`）、受测试或版本说明约束的仓库产物：`plugins/gemini-advisor/**`（含 `rules/`、`hooks/`、`scripts/`、`skills/`、`mcp_config.json`、`hooks.json`）、`tests/**`、`README.md`、`docs/zh/**`、`docs/manuals/**`。

**协调件**:
主代理组织规划、记录架构裁定与管理发布的文档与状态：`CONTEXT.md`、`AGENTS.md`、`docs/adr/**`、`docs/agents/**`、`.scratch/**`、`.agent-discuss/**`、`.gemini-advisor/**`，以及 `plugins/gemini-advisor/plugin.json` 的 `"version"` 字段。

**版本说明书**:
每个发布版本对应一份独立自包含中文 HTML（`docs/manuals/<version>.html`），第一部分详述当前版本行为，第二部分逐条对照上一版本改动与迁移事项。

**三级审查**：
主代理按 [`scenes/review.md`](plugins/gemini-advisor/skills/orchestration/scenes/review.md) 结合后果与频率重判。阻断项触发返工，建议可选修，罕见项只记录。同处连续两轮阻断时停补，达到轮次上限后将剩余阻断交用户裁定。

**隔离槽位**：
在 Git 仓库并行写入互不重叠的模块时复用 `wt-1`、`wt-2`；非 Git 目录无共享锁的不相交写作者允许使用 `swarm` `workspace: "inherit"`，其路径并入最终审查范围。`@verifier` 仅作蜂群内部质量检查，不作门禁闭环信号。单一写入、事后只读审查、批次宽检查、串行收尾或几分钟的小修均不建工作树或新开蜂群共享工作者。
_Avoid_: 凭整目录 `changed_files` 或 `no_diff` 判断交付归属；把单 `work` 单元免审直闭环。

**定期复盘**：
每一至两周按[定期复盘指南](docs/agents/periodic-review.md)执行只读复盘。
_Avoid_: 恢复旧台账与会话注入链中的 `telemetry.py`、`telemetry.mjs`、`telemetry.jsonl`、`flags.jsonl`、`flag.py`、`audit-telemetry.py`、`_injected_conv_id`、`main_session_id` 或 `--main-session-id`。
