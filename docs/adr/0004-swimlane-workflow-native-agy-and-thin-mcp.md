# 0004 — 1.0.0 四阶段泳道协同、原生 `agy` 调度与 Codex 四场景双模薄 MCP 改造

- **Status**: accepted（2026-12-12 椰椰审定本文与 [总规格书](../../.scratch/swimlane-1-0/spec.md)，并拍板确认全四场景统一使用 `gpt-6.3-astra`（默认 `medium`、升级 `high*, xhigh`，任何情况不用 `low` 档，静态强度校验保持 `low | medium | high | xhigh | max` 五档、暂不纳入 `ultra` 与 `persistent`）；已于 2026-12-12 随 1.0.0 发布；已向 [ADR 0001](0001-agy-swarm-and-codex-dual-lane-fork.md)、[ADR 0002](0002-gpt-6.2-model-generation-update.md) 与 [ADR 0003](0003-gemini-4-neon-and-orchestrator-neon.md) 追加回指；2026-12-22 追记：其中 `check` 场景、`routing-profile.mjs` 运行时核对、`escalate_reason` 硬拦、硬超时续用拒执行与 `PreToolUse` 硬关口已由 [ADR 0009](0009-reminders-not-refusals-and-surface-alignment.md) 撤回或修订）
- **Date**: 2026-12-12
- **影响范围**:
  - 运行器、薄 MCP 与等待器：`plugins/gemini-advisor/scripts/` 下新增 `runner-common.mjs`、`telemetry.mjs`、`dispatch.mjs`、`wait-receipt.mjs`、`mcp-server.mjs`、`flag.py`；升级 `routing-profile.mjs`、`run-codex.mjs`；插件根目录新增 `mcp_config.json`。
  - 生命周期钩子：`plugins/gemini-advisor/hooks/` 下新增 `telemetry.py`、`session-start.py`、`plan-gate.py`、`edit-gate.py`、`command-gate.py`；升级 `receipt-gate.py`、`run-hook.sh`、`run-hook.cmd`、`plugins/gemini-advisor/hooks.json`；**移除** `plugins/gemini-advisor/hooks/route-gate.py`。
  - 随包文档、规则与清单：新增 `plugins/gemini-advisor/rules/AGENTS.md`、`skills/orchestration/delegation-card.md`、`skills/orchestration/plan-gate.md`、`skills/orchestration/lanes-swarm.md` 及场景模板 `skills/orchestration/scenes/{plan,check,work,review}.md`；改写 `skills/orchestration/{SKILL.md,routing-profile.md,runners.md,lane-preamble.md,lane-preamble-report.md}`；**移除** `skills/orchestration/lanes-agy.md`；同步更新 `docs/zh/**` 中文孪生、`README.md`、`plugins/gemini-advisor/plugin.json`（版本 `1.0.0`）与 `docs/manuals/1.0.0.html`。
  - 复盘与测试：新增 `scripts/audit-telemetry.py`、`tests/test_dispatch.py`、`tests/test_mcp_server.py`、`tests/test_session_start.py`、`tests/test_plan_gate.py`、`tests/test_edit_gate.py`、`tests/test_command_gate.py`、`tests/test_telemetry.py`、`tests/test_flag.py`、`tests/test_audit_telemetry.py`、`tests/test_context_budget.py`、`tests/test_gate_list_parity.py` 及 `tests/fixtures/telemetry/`；更新 `tests/test_runner_contract.py`、`tests/test_runner_lifecycle.py`、`tests/test_runner_lifecycle_windows.cjs`、`tests/test_receipt_gate.py`、`tests/test_hooks_windows.cjs`、`tests/test_shipped_wording.py`、`tests/test_zh_mirror.py`；**移除** `tests/test_route_gate.py`、`tests/test_routing_profile_parity.py`。
  - 协调件与仓外指引：`CONTEXT.md`、`AGENTS.md`、`.scratch/swimlane-1-0/*`；仓外 `~/.gemini/AGENTS.md` 可选一行更新指引（由椰椰确认后手动同步）。
- **关联**: 全面演进并局部取代 [ADR 0001](0001-agy-swarm-and-codex-dual-lane-fork.md)（退役 `agy` `swarm` 三角色三档角色池与 `route-gate.py`，保留以原生机制优先的原则并在实测 `swarm` 零触发后正式收口）、[ADR 0002](0002-gpt-6.2-model-generation-update.md) 与 [ADR 0003](0003-gemini-4-neon-and-orchestrator-neon.md)（保留旧代白名单兼容与 Gemini 4 编码，GPT 主力迁至本机目录新增的 `gpt-6.3-astra`，将路由档案从 3×3 角色池重构为 Codex 四场景两级表）。同步借鉴同级仓 `fable-advisor` ADR 0038–0045 的四阶段泳道、首次写入关口、场景模板、共用内核与家目录台账体系。任务件：[`.scratch/swimlane-1-0/spec.md`](../../.scratch/swimlane-1-0/spec.md)。

## 背景

### 1. 本机调用现状统计（WSL 实测，2026-11-16 至 2026-12-12）

扫描本机 `~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript.jsonl` 自插件安装以来的记录，排除修改 `gemini-advisor` 仓库自身的开发会话与本次元分析会话后，有效交互会话共 `96` 个（其中 `58` 个发生 `edit_file` 或 `write_file` 写入；注：Windows 侧本次未扫描）：

- **`codex` 车道调用极低：** 触发 `run-codex.mjs --spec` 仅 `5 / 96` 会话（`5.2%`，累计 `33` 次），仅占发生写入会话的 `8.6%`，且集中在少数被用户明确要求派发的会话。
- **`agy` 车道角色池完全零触发：** 经 `swarm` 派发 `explorer-*`/`worker-*`/`advisor-*` 为 **`0 / 96` 会话（`0%`）**。[ADR 0001](0001-agy-swarm-and-codex-dual-lane-fork.md) 预设「在 1–2 个真实任务中实测 `swarm` 角色池实用性」的复盘前提已被零使用事实证伪。
- **技能高空载与高漏载并存：** `82 / 96`（`85.4%`）会话从未加载过 `orchestration` 技能；加载过的 `14` 次中有 **`9` 次（`64.3%`）全程零派发**。
- **原生模式高频活跃：** 同期原生 `exit_plan_mode` 出现 `51` 次（`10` 个会话），`invoke_subagent` 出现 `8` 次（`2` 个会话）；全局 `~/.gemini/AGENTS.md`（最后修改于 `2026-11-15`）对本插件 `0` 提及。

### 2. 六项结构性根因

1. **缺少开场注入与常驻微规则：** `hooks.json` 没有 `SessionStart` 注入也没有 `rules/AGENTS.md`，技能依赖渐进式披露且描述沿用 `fable-advisor 6.6.0` 的「存在上游任务件才编排」，无任务件日常开发不会唤醒插件。
2. **宿主 `swarm` 禁令与 `route-gate.py` 互相冲突：** Antigravity 内置 `swarm` 工具说明禁止模型未经授权自行启动 `swarm`，而 `route-gate.py` 又拦截一切 `swarm` / `post_message` 调用并强制 `explorer-`/`worker-`/`advisor-` 前缀和首行 `Route:`，既压制模型调 `swarm`，又会误拦用户输入原生 `/swarm` 斜杠指令。
3. **`codex` 派发仪式阻力过高：** 每次派发需先读 `SKILL.md`、`routing-profile.md`、`runners.md` 共约 `50 KB` 文档，再手写 ~10 键 JSON 与命令行，远高于原地调 `edit_file`。
4. **未吸收 `fable-advisor 7.0.0–7.1.0` 的三轮机制演进：** 停留在 `6.6.0` 基线，缺乏逐单元判断卡、严重度二分与两轮封顶、代码替代散文、首次写入关口 `edit-gate.py`、`exit_plan_mode` 格式关口、四阶段泳道与单命令 `dispatch.mjs`。
5. **对新版可配置 `Orchestrator` 识别失效且未利用其断点：** `agy 1.5.14+` 允许在 `Orchestrator` 中自由配置规划模型与执行模型。第 0 阶段探针 3a 实测证实，`Orchestrator (Neon)` 在钩子 `modelName` 中传入的是当前阶段具体模型（规划期 `gemini-4-neon-xhigh`、执行期 `gemini-4-hydrogen-xhigh`），而非旧标识 `gemini-pro-orchestrator*`，原有 `ORCHESTRATOR_SLUGS` 已失效；同时插件未利用 `exit_plan_mode` 作为分工拍板断点。
6. **缺乏可观测台账：** 无家目录 `telemetry.jsonl` 与复盘脚本，无法量化评估改进成效。

### 3. 外部参考仓取舍与第 0 阶段实机探针基线

结合 7 个社区 AGY 多 harness 参考仓评估与工单 01 实测结果（WSL 与 Windows 两侧均验证 `agy 1.5.30`、`node v24.19.0`、`codex-cli 0.177.3`）：

- **吸收：** 借鉴 `multi-zhangyang/commandcodex` 的 `PreToolUse` `overwrite` 自动注入会话 ID、思维链黑盒隔离、`--image` 传图与防截断分页读取，以及 `MaxInGaussian/all-in-1-swarm` 的「主控走 MCP 或 CLI、子 `swarm` worker 走本地 CLI」双模架构和 `plan.json` Swarm Overview 协作，同时吸收 `fable-advisor 7.1.0` 的共用内核、`scenes/*.md` 模板、二轮防发散条款与双关口体系。
- **第 0 阶段实机探针定论（[工单 01](../../.scratch/swimlane-1-0/issues/01-agy-hooks-and-mcp-probes.md)）：**
  1. `SessionStart` `injectSteps`（`systemMessage`）有效但也在 `invoke_subagent` 子代理内触发；stdin JSON 均带 `conversationId` 与 `rootConversationId`（主会话相等、子代理不等），而洁净环境下进程环境变量仅含 `ANTIGRAVITY_CONVERSATION_ID` 与 `PLUGIN_ROOT`（不含 `ANTIGRAVITY_ROOT_CONVERSATION_ID`）且会继承外层壳变量，因此子代理判定必须读 stdin 的 `conversationId != rootConversationId`。
  2. `swarm` 子 worker 确实无法调用任何 MCP 工具且不触发工作区插件钩子，但在 `run_command` 内存在 `ANTIGRAVITY_CONVERSATION_ID !== ANTIGRAVITY_ROOT_CONVERSATION_ID`，证实必须保留 CLI `dispatch.mjs` 供子 worker 调用。
  3. `PreToolUse(write_file|edit_file)` 触发当下，同消息中的 `PLANNER_RESPONSE.content`（含 `Unit:` 行）**已先落盘**到 `transcript_full.jsonl`，实现零同消息误拒；`USER_INPUT.step_index` 在同回合重试期间保持稳定。
  4. `PreToolUse(exit_plan_mode)` 拦截并要求补 `Unit:` 行可行；放行后产生 `GENERIC(status="DONE", "Plan mode is off.")` 与 `SYSTEM_MESSAGE`，随后切换执行模型。Plan 模式对 `readOnlyHint: false` 的 MCP 工具不做宿主阻断。
  5. AGY 调用 MCP 工具时 `toolCall.name == "call_mcp_tool"`、`args` 为 `{"ServerName": "<plugin>_<server>", "ToolName": "...", "Arguments": {...}}`，`PreToolUse` 必须通过 `overwrite: {"Arguments": {...}}` 浅合并替换整个 `Arguments` 字典才能将 `_injected_conv_id` 传入 MCP 服务端。
  6. WSL 与 Windows 两侧 `codex-cli 0.177.3` 均原生支持 `codex exec` / `resume` 的 `-i, --image <FILE>...` 与 `--output-schema <FILE>`；`agy.exe plugin validate --strict --json` 在 Windows 端通过且支持 `${PLUGIN_ROOT}` 展开。

## 决策

1. **退役三角色 × 三档角色池、`Route:` 路由行、「姿态/架构师」与 `route-gate.py`。**
   - 彻底移除 `explorer` / `worker` / `advisor` 三角色与 `mainstay` / `crux` / `rescue` 三档填充表，删除 `plugins/gemini-advisor/hooks/route-gate.py`、`plugins/gemini-advisor/skills/orchestration/lanes-agy.md`（及中文孪生）、`tests/test_route_gate.py` 与 `tests/test_routing_profile_parity.py`。
   - 「姿态」「编排姿态」「实现姿态」「架构师」在运行时文档与词表中退役；日常采用逐单元判断，仅保留两条显式声明原话（`orchestrate throughout` 与 `do it yourself this time`）及其来源规则（当前会话用户、派发契约、仓库指令文件；工作流技能与任务件不声明）。

2. **AGY 原生执行面各归其位，全面适配单模型、`Orchestrator` 与 `/swarm` 三种入口。**
   - **单次宽读取与批量调研：** 回归原生 `invoke_subagent(TypeName="research")`（或结构化多目标扇出使用 `run_workflow`），零技能加载与零 `swarm` 仪式。
   - **单模型与 `Orchestrator` 模式：** 两者在同一套四阶段泳道与双关口下运转。`Orchestrator` 模式下，规划模型在规划回合通过 `plan-gate.py` 校验分工表后经 `exit_plan_mode` 交接给执行模型，执行模型自做前端/页面耦合/小改单元并调 `advisor_dispatch`（`scene="work"`）外派独立后端，完工后走 `advisor_review` 第 3 层验收；单模型直接对话在有明确方案时可走 `/plan`，直接编辑时由 `edit-gate.py` 守住首写判断行或拍板关口。
   - **原生 `/swarm` 与有条件自主调用：** 解除对原生 `/swarm` 的一切路由拦截；在 `delegation-card.md` 与 `SKILL.md` 中写入显式条件授权——**仅当任务拆出 2 个及以上文件不重叠、可并行写入的独立模块时，主代理可自主调用 `swarm`（各自设置 `workspace: "share"` 或 `"branch"`，轻量通信或外部 CLI 壳 worker 优先选用 `gemini-4-hydrogen-high` 以节省配额）**；简单探查与单流修改禁用 `swarm`。新增按需文档 `lanes-swarm.md`，规范 `plan.json` 驱动 Swarm Overview、隔离工作区先合并提交后 `kill`、子 worker 通过 CLI 调用 `dispatch.mjs` 驱动 `codex` `work` 切片，以及合入后 `@coordinator` 调用 `advisor_review` 完成跨厂商终审。

3. **四阶段泳道协同、决策类型门二分与 `Unit:` 分工行。**
   - **阶段 1 — 理解、查码与澄清：** 读关键代码并用 `ask_question` 澄清歧义，宽读取派原生 `research`，不改交付物。
   - **阶段 2 — 分级规划与两档拍板：**
     - **小改（免拍板快车道）：** 单一模块几十行内、结果唯一无歧义且不命中决策类型门的小修，输出 `Unit:` 行后直接执行（`Orchestrator` 下随小改方案直接调用 `exit_plan_mode`）。
     - **普通方案（须拍板）：** 新功能、横跨两个以上模块或含需派 `codex` `work` 的独立后端单元，必须输出带 `Unit:` 分工表的方案交椰椰拍板后再执行。在 `Orchestrator` 会话中，规划模型先向用户输出方案文本并结束回合等待确认，获得批准后再调用 `exit_plan_mode` 转入执行。
     - **复杂方案（盲双轨 + 拍板）：** 命中决策类型门规划阶段三项（架构/迁移/API/重构策略、推翻既定方案、改公共接口或跨模块依赖）或用户点名时，先调 `codex` `plan` 场景（仅传用户需求、硬性约束与代码范围，严禁传入主控草稿或倾向），主控同步独立起草方案并对照代码核验分四栏合并（一致结论 / 采纳增量 / 代码证伪排除项 / 待拍板分歧），连同 `Unit:` 分工表与 `Codex: <spec_hash>` 标记呈交椰椰拍板。
   - **阶段 3 — 按拍板分工执行：** 前端、页面耦合逻辑、局部小改、契约立源与无磁盘参照源的新准则散文由主控（或 `Orchestrator` 执行模型）完成；接口定死、与页面解耦的独立后端/算法/脚本/多文件重构派发 `codex` `work`。执行中途触发决策类型门其余两项的去向：放宽验收标准交椰椰定夺；同一问题两次失败派发 `codex` `check` 场景做干净上下文诊断。
   - **阶段 4 — 验收与收尾：** 主控核验回执、`changed_files` 与限定路径 `git diff`，**延续不重跑运行器已执行通过测试的原则**（仅抽检工作树）；凡正确性关键改动（含主控或执行模型自写改动、`/swarm` 合并成果）均走 `codex` `review` 场景完成第 3 层跨厂商验收（阻断/建议二分，同会话最多两轮封顶；两轮后仍有阻断交椰椰裁决）。
   - **统一 `Unit:` 行语法：**
     `Unit: <名称> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] basis=<依据>`
     其中 `who=codex` 时必须写明 `scene=`；命中委派默认（独立后端、宽读取、2+ 可并行独立模块）却由 `self` 承接时，`basis=` 必须写明原因；只有存在 `Unit:` 行且 `who=self`、`basis` 非只读意图（非「只读/不改动/排查/诊断/澄清/探查」）才放行主线程自写。

4. **Codex 四场景 × 两级拨盘路由档案（`routing-profile.md` 及中文孪生，声明日期 `2026-12-12`）。**
   - 锚定模型：`gpt-6.3-astra`、`gemini-4-hydrogen`（后者仅服务 `lanes-swarm.md` 推荐的轻量 `swarm` 壳 worker 规范记法）。
   - `## Codex scenes` 表格取代原 3×3 填充表（2026-12-12 椰椰确认全四场景统一使用 `gpt-6.3-astra` 且任何情况不使用 `low` 档）：

     | Scene | Mode | Default | Escalation |
     |---|---|---|---|
     | plan | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
     | check | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
     | work | implement | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |
     | review | report | gpt-6.3-astra[medium] | gpt-6.3-astra[high*, xhigh] |

   - **升级护栏与静态强度边界：** 任一场景选用 `Escalation` 栏拨盘（或在 `work` 首次失败后升级）时，规格 JSON / 派发参数必须提供非空 `escalate_reason`（如前次失败回执哈希、高危模块依据或用户点名），否则 `run-codex.mjs` 与 `dispatch.mjs` 判 `spec_invalid` 并写出合法默认拨盘与改法。`VALID_EFFORTS` 维持 `low | medium | high | xhigh | max` 五档（暂不纳入 `gpt-6.3-astra` 的 `ultra` 与 `persistent`）；由于表格四场景均未列出 `low`，路由校验会机械拦截一切 `low` 强度派发。
   - **续用窗口：** `Session reuse windows` 设 `- codex lane: 1 hour`（从回执 `lane_finished_at` 起算）；超窗续用须在规格提供 `allow_stale_reuse_reason`；同一会话单契约最多首次派发加两次返工（3 次尝试）。
   - **`run-codex.mjs` 模型白名单：** 默认切换为 `gpt-6.3-astra`（`DEFAULT_EFFORTS` 默认 `medium`），静态白名单同时保留 `gpt-6.2-astra`、`gpt-6.2-sol`、`gpt-6-astra` 与 `gpt-6.1-sol` 兼容（旧代仅作静态白名单兼容，不在 `Codex scenes` 默认/升级表内，不匹配档案时仍拒为 `spec_invalid`）。`runner-common.mjs` 设计为车道无关，保留未来扩展其他 CLI 车道的接口。

5. **共用内核 `runner-common.mjs`、升级 `run-codex.mjs`、统一单命令 `dispatch.mjs`、零轮询等待器 `wait-receipt.mjs` 与 4 份场景模板。**
   - **`plugins/gemini-advisor/scripts/runner-common.mjs`：** 从 `run-codex.mjs` 抽离并强化通用基础能力：`validateTitle`（禁换行、数字、标点符号、超 12 中文字/6 英文词）、`killProcessTree`（POSIX SIGINT → 5s 宽限 → SIGKILL 进程组；Windows `taskkill` + 2s 清理边界）、60 秒心跳运行标记（`.gemini-advisor/running/<sha256>.json`，`MARKER_STALE_MS = 180_000`）、失败冷却 `~/.gemini-advisor/cooldown.json`（`COOLDOWN_MS = 300_000`，支持 `--force` 覆盖）、长提示词与 Windows `.cmd` 临时 UTF-8 文件防截断（Windows > 20,000 字节 / POSIX > 100,000 字节或含特殊字符写临时文件传短引导句并清理）、`latestLaneActivity` 续用窗口检索、审查自动收集 `git diff HEAD` 与新建未跟踪文件 diff（≤ 60 KB 内联，超出写临时 `.diff` 文件并在结束清理）、以及通过 `telemetry.mjs` 写入 `~/.gemini-advisor/telemetry.jsonl`。
   - **`plugins/gemini-advisor/scripts/run-codex.mjs`：** 升级为消费 `routing-profile.mjs` 的 `## Codex scenes` 解析结果；支持规格键 `scene`、`escalate_reason`、`allow_stale_reuse_reason`、`images`（透传 `-i <path>` 给 `codex exec` / `resume`；非存在路径判 `spec_invalid`）、`main_session_id`（缺省回退环境变量 `ANTIGRAVITY_CONVERSATION_ID`）；自动校验 1 小时续用窗口与 `escalate_reason`；回执新增确定性 `reason` 与 `next_action`（含子进程未退出告警与实测 `max_idle_ms`）；修复中文分组标题下 `blocking_count` / `suggestion_count` 漏计问题；stdout 摘要对过长 `report` 做 Markdown 安全截断（≤ 8,000 字符）并始终保留完整 `.gemini-advisor/receipts/<hash>.json` 路径；支持 `--force` 与 `--main-session-id` 参数。
   - **`plugins/gemini-advisor/scripts/dispatch.mjs`：** 单命令派发入口（`--scene <plan|check|work|review> --cwd <repo> --objective <text|--objective-file path> [--files ...] [--interfaces ...] [--constraints ...] [--verification ...] [--images ...] [--diff <base|HEAD>] [--resume <session_id>] [--model <id>] [--effort <effort>] [--escalate-reason <text>] [--allow-stale-reuse-reason <text>] [--title <text>] [--main-session-id <id>] [--async] [--force]`）。自动读取 `scenes/<scene>.md` 与 `routing-profile.md` 默认拨盘、校验路由、生成 `.gemini-advisor/pending/<slug>.json`；同步模式直接运行 `run-codex.mjs` 并尾行输出 `[Next] ...`；`--async` 模式将 `run-codex.mjs` 设为 `detached` 子进程后台启动（等待标记就位后即返回 JSON，含 `spec_hash`、`pending_path`、`running_marker` 与 `await_command: "node \"<plugin-root>/scripts/wait-receipt.mjs\" --spec-hash <hash> --cwd \"<repo>\""`）。
   - **`plugins/gemini-advisor/scripts/wait-receipt.mjs`：** 零轮询后台等待器（供 `dispatch.mjs --async` 与 MCP 异步工具配合 `run_command{WaitMsBeforeAsync: 500}` 使用）。轮询本地磁盘运行标记活性与回执文件（每 60 秒向 stderr 输出一行极简活性心跳），取得终态回执时向 stdout 输出精简 JSON（含截断后报告、`spec_hash`、`error_class`、`codex_session_id`、`changed_files`、`verification` 摘要与完整回执路径）并以 `0` 退出；参数/记录缺失以 `1` 退出；标记失活（超 `180s` 无刷新且无回执）以 `2` 退出。
   - **4 份场景模板（`plugins/gemini-advisor/skills/orchestration/scenes/{plan,check,work,review}.md` 及中文孪生）：**
     - `plan.md`（盲双轨方案，`report`）：强制区分「已查文件/符号」与「待核验推测」，单列「要拍板的」与「未查到的」。
     - `check.md`（事实核查与诊断，`report`）：逐条对照代码行号核验前提与两次失败根因，含 `=== Round 2 ===` 复核规范。
     - `work.md`（独立后端/多文件实现，`implement`）：保留交回前自跑最小验证与不修改无关文件纪律。
     - `review.md`（第 3 层跨厂商审查，`report`）：阻断（`blocking`）/建议（`suggestion`）两级二分、输出首行标明裁决（`ACCEPT` / `ACCEPT-WITH-REWORK` / `REJECT`）、带 `=== Round 2 ===` 防发散条款（已结案项不重提、不翻未报旧代码、不报低风险）。

6. **零依赖薄本地 stdio MCP 服务（`mcp_config.json` + `scripts/mcp-server.mjs`）与双模架构。**
   - `plugins/gemini-advisor/mcp_config.json` 注册服务名 `codex`（AGY 运行时 `ServerName` 为 `gemini-advisor_codex`），使用 `"command": "node"`, `"args": ["${PLUGIN_ROOT}/scripts/mcp-server.mjs"]`（已由工单 01 探针 0/3b 在 WSL 与 Windows 验证 `${PLUGIN_ROOT}` 展开与通信）。
   - 纯 Node.js 标准库实现（零 npm 依赖），暴露 4 个薄工具（全部 schema 接受可选隐藏参数 `_injected_conv_id` 供 `command-gate.py` 注入）：
     1. `advisor_dispatch`（`annotations: { readOnlyHint: false }`）：参数覆盖 `scene`（`plan|check|work`）、`cwd`、`objective`、`files`、`interfaces`、`constraints`、`verification`、`images`、`resume_session_id`、`model`、`effort`、`escalate_reason`、`allow_stale_reuse_reason`、`title`、`async`（默认 `true`）、`force`。`async: true` 时秒返 `spec_hash`、`pending_path` 与 `await_command`；`async: false` 时等待最多 `50s`（低于 MCP 60s 风险窗口），超时未完自动返回仍在后台运行的 `await_command` 而不杀进程。内部完全复用 `dispatch.mjs` 落盘同一套 `.gemini-advisor/{pending,running,receipts}/` 与 `~/.gemini-advisor/telemetry.jsonl`。
     2. `advisor_review`（`annotations: { readOnlyHint: true }`）：专服务 `review` 场景，支持 `cwd`、`objective`、`files`、`diff_base`（自动收集 diff）、`images`、`resume_session_id`、`model`、`effort`、`escalate_reason`、`async`（默认 `true`）、`force`。
     3. `advisor_status`（`annotations: { readOnlyHint: true }`）：非阻塞查询 `cwd` 下当前 `pending`、新鲜/过期 `running` 标记与近期 `receipts` 摘要（含 `spec_hash`、`error_class`、`codex_session_id`、`lane_finished_at`、`verdict`、`await_command`），若传 `spec_hash` 则返回该回执精简 JSON（含全文路径与截断报告）。
     4. `advisor_doctor`（`annotations: { readOnlyHint: true }`）：只读体检 `node`、`codex` 二进制与版本、`git`、Python 运行时、`~/.gemini-advisor/cooldown.json`、最近一次 `telemetry.jsonl` 写入权限及插件 `routing-profile.md` 解析状态；绝不运行 `codex exec` 探测登录态，绝不输出任何环境变量值。
   - **子 `swarm` worker 双模兜底：** 探针 1c 已实测子 `swarm` worker 屏蔽 MCP，因此在 `lanes-swarm.md` 明确子 worker 通过 `run_command` 直接调用 `node "<plugin-root>/scripts/dispatch.mjs" --scene work ...` 完成同类派发与落盘。

7. **五个精简生命周期钩子（`hooks.json` + `run-hook.sh` / `run-hook.cmd`）。**
   - **`hooks/session-start.py`（`SessionStart`）：**
     - 豁免子代理与显式跳过：当 stdin `conversationId` 与 `rootConversationId` 均为非空字符串且不相等时（探针 1b/1d，跳过 `invoke_subagent`），或环境变量 `GEMINI_ADVISOR_SKIP_CARD=1` 时，写 `session_start` 台账（`card: "skipped"`）并输出 `{}`；
     - 注入 `delegation-card.md`（展开 `{plugin_root}` 为绝对路径），返回 `{"injectSteps": [{"systemMessage": {"systemMessage": ...}}]}`；
     - 清理 `cwd/.gemini-advisor/` 下超过 7 天的过期 `receipts/` 与 `running/` 文件（保护仍存在于 `pending/` 对应的回执与验证日志，使用 `lstat` 不穿透符号链接/Windows junction）；
     - 追加 `session_start` 台账；异常 fail-open。
   - **`hooks/plan-gate.py`（`PreToolUse`，matcher `exit_plan_mode`）：**
     - 豁免子代理（`conversationId != rootConversationId`）；
     - 校验 `toolCall.args.plan` 至少含一行合法 `Unit:` 行（符合决策 3 语法，且 `who=codex` 必带合法 `scene=`）；
     - 若 `plan` 含 `Plan: complex` 标记，还须包含四栏合并结构标题与 `Codex: <spec_hash>`（且该哈希在 `<cwd>/.gemini-advisor/receipts/<hash>.json` 对应 `scene == "plan"`、`error_class == "complete"` 回执）；
     - 校验不通过返回 `{"decision": "deny", "reason": "gemini-advisor plan gate: ..."}` 并给出具体改法；写 `plan_gate` 台账；异常 fail-open。
   - **`hooks/edit-gate.py`（`PreToolUse`，matcher `write_file|edit_file`）：**
     - 豁免清单：子代理（`conversationId != rootConversationId`）；工作区外路径；系统临时目录（`/tmp/*`、`*/Temp/*`、`/var/tmp/*`）；仓库协调件与插件状态目录（`.scratch/**`、`.memory/**`、`.gemini-advisor/**`、`.trellis/**`、`docs/adr/**`、`docs/agents/**`、以及根目录 `CONTEXT.md`、`AGENTS.md`、`GEMINI.md`）。（待工单 03 实现时确认 Windows 路径大小写与斜杠归一化。）
     - 放行判定（结合探针 2a、3a 实测零误拒基线）：从 `transcriptPath`（按需要解析同目录 `transcript_full.jsonl`）逆向找到最新一条 `USER_INPUT`（`source == "USER_EXPLICIT"`），以其 `step_index` 为边界；若该边界之后存在：
       1. 已放行完成的 `exit_plan_mode`（`PLANNER_RESPONSE.tool_calls` 含 `exit_plan_mode` 且对应 `GENERIC` 记录 `status == "DONE"`、含 `"Plan mode is off."`，或对应后随 `SYSTEM_MESSAGE` 含 `"Plan mode is off"`，且其所在计划文本含合法 `Unit:` 行），或
       2. 任意一条 `PLANNER_RESPONSE.content` 中含合法编程阶段 `Unit:` 行（`who=self` 且 `basis=` 不属只读意图词：「只读 / 不改动 / 排查 / 诊断 / 澄清 / 探查 / readonly / read-only / investigate / diagnose」），
       则静默返回 `{"decision": "allow"}`。
     - 否则，以 `<cwd>/.gemini-advisor/state/deny-<sha256(conversationId + ':' + last_user_step_idx)>.lock`（若全局会话无合法工作区则退回临时安全状态目录）执行原子排他创建（`O_CREAT | O_EXCL`）：创建成功则返回 `{"decision": "deny", "reason": "gemini-advisor edit gate: ..."}`（区分 `missing_unit`、`readonly_unit`、`unrejudged_after_gate`，给出小改先写 `Unit:` 行、大改先发分工表方案拍板的具体改法）；锁文件已存在则允许同一条用户消息的后续写入通过并记台账 `allow_after_deny`，防止死循环。写 `edit_gate` 台账；读取或解析异常严格 fail-open。
   - **`hooks/command-gate.py`（`PreToolUse`，双条目：matcher `call_mcp_tool` 与 matcher `run_command`，均先在 `run-hook.sh`/`run-hook.cmd` 快速路由且仅在命中关键字时启动 Python）：**
     - 对 `call_mcp_tool`：仅当 `toolCall.args.ServerName == "gemini-advisor_codex"` 且 `ToolName` 属本插件 4 个工具时，浅合并返回 `{"decision": "allow", "overwrite": {"Arguments": {**existing_args, "_injected_conv_id": conversationId}}}`（若 `existing_args` 含合法 JSON dict）；否则静默放行。
     - 对 `run_command`：仅当 `CommandLine` 含 `run-codex.mjs`、`dispatch.mjs` 或 `wait-receipt.mjs` 时由 Python `shlex` 分词检查命令词（排除引号字符串、纯检索管道如 `grep ... | while`），若同句同时以 `node` 调用上述脚本且存在 `sleep`/`while`/`until`/`pgrep` 命令词，返回 `{"decision": "deny", "reason": ...}` 提示改用 `--async` + `wait-receipt.mjs`（`WaitMsBeforeAsync: 500`）后台唤醒写法，写 `command_gate` 台账。
   - **`hooks/receipt-gate.py`（`Stop`）：** 维持原有 pending/running/receipt 检查逻辑，将提示中的 `<plugin-root>` 展开为运行器绝对路径命令（并同步指引 `wait-receipt.mjs`），在存在 pending 契约时写入 `receipt_gate` 台账；异常 fail-open。
   - 全部 5 个 Python 钩子与 `run-hook.sh` / `run-hook.cmd` 统一保证单次校验轻量快速（正常命中 < 100 ms，缺 Python 时 fail-open 写一行 stderr）。

8. **兜底 `rules/AGENTS.md`、判断卡、按需拆分文档与预设字符硬上限。**
   - 新增极简 `plugins/gemini-advisor/rules/AGENTS.md`（≤ 800 字符）：仅写三句话，确保在 `/compact` 或钩子缺失降级时仍能触发：每单元先写 `Unit:` 行再动手改码；独立后端/跨厂验证优先调 `advisor_dispatch` / `advisor_review`（非默认全自写）；复杂多模块并行写入才按需启用原生 `swarm`。
   - 重写 `delegation-card.md`（≤ 3,000 字符）：逐单元判断 + 三条委派默认（独立后端 → `codex` `work`；宽读取 → 原生 `research`；2+ 可并行独立可写模块 → 条件授权原生 `swarm` 或多隔离工作树）+ 拍板触发句 + 决策类型门 5 项清单与琐碎改值排除 + 正确性关键自改走 `advisor_review` + 两条声明原话。
   - 精简重写 `SKILL.md`（≤ 10,000 字符）、`runners.md`（≤ 9,000 字符）、`routing-profile.md`（≤ 3,500 字符），新增按需文件 `plan-gate.md`（≤ 4,500 字符）与 `lanes-swarm.md`（≤ 4,000 字符）。遵循「意图能写成代码的不写散文」与散文验收豁免原则，所有上限预先写入 `tests/test_context_budget.py`；新增 `tests/test_gate_list_parity.py` 锁定 `delegation-card.md` 与 `SKILL.md` 决策类型门清单及 `Unit:` 规则一致。

9. **制度化家目录台账、现场打点与双侧审计脚本（`~/.gemini-advisor/telemetry.jsonl`）。**
   - `hooks/telemetry.py`、`scripts/telemetry.mjs` 统一向 `~/.gemini-advisor/telemetry.jsonl` 追加 `v: 1` JSONL 事件（单行 ≤ 4,096 字节，超限从列表末尾和长字符串截断；读取 `../plugin.json` `version`；任何异常绝不改变钩子或运行器返回值）。
   - 记录事件：`session_start`、`plan_gate`、`edit_gate`、`command_gate`、`receipt_gate`、`runner_receipt`（含 `main_session_id`、`scene`、`escalated`、`verdict`、`blocking_count`、`suggestion_count`、`error_class`、`verification_passed`）。台账不存原始提示词、`ref` 原文或未脱敏业务路径以外的正文报告。
   - 新增 `plugins/gemini-advisor/scripts/flag.py`（向 `~/.gemini-advisor/flags.jsonl` 记现场备注）与 `scripts/audit-telemetry.py`（仅用 Python 标准库，支持 `--home` 重复传 WSL + Windows 家目录、`--since` 按 `mtime` 与台账会话白名单预过滤防跨盘超时、`--redact` 脱敏），统计派发率、空载率、各门禁拦截率与 `run_command` 改码抽检。

10. **版本号 `1.0.0`（major）、文档/词表同步与仓外全局 `AGENTS.md` 更新指引。**
    - 本次彻底重构角色池、路由档案、钩子契约与工作流模式，属于破坏性大升级，经椰椰确认升版为 **`1.0.0`**。
    - 同步更新 `CONTEXT.md`、`AGENTS.md`、`README.md`、`plugins/gemini-advisor/plugin.json` 及全部 `docs/zh/**` 中文孪生；工单 06 编写双段自包含中文 HTML `docs/manuals/1.0.0.html`，并产出面向 WSL / Windows `~/.gemini/AGENTS.md` 的可选一行入口更新指引（不在未获授权前私自改写用户家目录文件，提交推送与双侧安装亦待椰椰当次授权）。

## 未采纳

- **保留 `explorer`/`worker`/`advisor` 3×3 填充表与 `route-gate.py`：** 在 Antigravity 内 `explorer` 与原 `Orchestrator` / `swarm` 规则正面冲突且实测 0% 使用，维护成本远大于收益。
- **接入 `codex app-server --stdio`（`JLA97/codex-bridge` 路线）：** 本机 `codex 0.177.3` 中 `app-server` 仍标为 `[experimental]`，有状态 JSON-RPC 桥的抗断联与跨重启鲁棒性不如 `codex exec --json` + 落盘契约回执体系。
- **采用 `Fanch-hui/agy-lab` 的非官方客户端/本地代理路由：** 存在版本紧耦合（滞后于 `agy 1.5.30`）与条款风控风险，坚持走官方插件接口与官方 `codex exec` 正门。
- **本轮同步引入外部 `claude` CLI 车道或重型多模型聚合（`all-in-1-swarm` / `vetoboard-mcp` 路线）：** 首轮先聚焦 Antigravity 原生与 Codex 双引擎协同，先跑通调用率与闭环，后续按 `runner-common.mjs` 扩展口按需评估。
- **本轮移植 `run-batch.mjs` 批次调度器：** 上游 7.0.0 实测调用 `0` 次，单回合多开异步 `advisor_dispatch` 或 `/swarm` 隔离切片已覆盖当前需求，待多票依赖并发达到 `≥ 3` 次再引入。
- **本轮开发 MCP Apps / Sidecar 图形面板：** 并非低频调用根因且 Sidecar 不覆盖 CLI，放到后续版本按需增补。

## 已知缺口与实机探针结论

- **探针已消解（见[工单 01](../../.scratch/swimlane-1-0/issues/01-agy-hooks-and-mcp-probes.md)）：** `${PLUGIN_ROOT}` 展开、`SessionStart` 注入与 `conversationId != rootConversationId` 子代理隔离、`swarm` 子 worker 屏蔽 MCP 与钩子、`PLANNER_RESPONSE.content` 先于 `PreToolUse` 落盘实现 `edit-gate` 零误拒、`Orchestrator (Neon)` 钩子 `modelName` 透传具体阶段模型、`call_mcp_tool` 经浅合并 `overwrite.Arguments` 注入会话 ID、WSL/Windows 双侧 `codex --image` 与 `agy plugin validate --strict` 均已实测通过。
- **保留已知缺口：**
  1. `edit-gate.py` 拦截 `write_file` 与 `edit_file`，不覆盖经 `run_command` 内联脚本（如 Python/Node/sed）修改交付物的路径，由 `scripts/audit-telemetry.py` 事后抽检统计。
  2. Antigravity `SessionStart` stdin 与环境变量均不区分交互式 `agy` 与用户手动运行 `agy -p`；提供 `GEMINI_ADVISOR_SKIP_CARD=1` 供脚本化批处理显式跳过。
  3. Antigravity Plan 模式不会根据 `readOnlyHint: false` 自动阻断 MCP 工具（工单 01 补充探针已实测 `probe_write` 在 Plan 模式下可执行）；规划期禁止调用 `advisor_dispatch(scene="work")` 暂由文档规范约束（待复盘若出现违规再考虑在 `command-gate.py` 加轨迹状态启发式检查）。
  4. `codex` 子进程继承完整环境变量（Windows 侧 Codex 配置可能依赖 `env_key` 环境变量认证），不剥离环境键，但 `advisor_doctor` 与台账严禁打印或存储任何变量值。
  5. 宿主机缺失 Python 3 运行时时，5 个钩子全部 fail-open 放行并向 stderr 输出诊断一行；待运行器与后续会话恢复 Python 后正常恢复门禁与清理。

## 复盘条件

`1.0.0` 发布并完成双侧更新后两周或累计 `30` 个发生交付物编辑的交互会话（先到为准），运行 `scripts/audit-telemetry.py` 汇总 WSL 与 Windows 两侧数据：

1. 发生交付物编辑却仍未出现 `Unit:` 判断行或跳过 `edit-gate` 的会话 `≥ 3` 次（不含走 `exit_plan_mode` 放行者） → 复核 `edit-gate.py` 豁免与 `run_command` 改码比例。
2. 命中独立后端委派默认却在 `self` 写完且未写跳过原因（或整体 `codex` 派发率仍低于 `15%` 编辑会话） → 评估在 `edit-gate.py` / `rules/AGENTS.md` 强化触发或调整分工门限。
3. 技能加载空载率（加载 `SKILL.md` 但零 `codex` 派发）仍 `≥ 30%` → 复核技能描述与 `delegation-card.md` 边界。
4. 原生 `/swarm` 被插件钩子误拦截或因文档引导不当在单文件小改中误用 `swarm` `≥ 2` 次 → 调整 `lanes-swarm.md` 与判断卡授权条件。
5. `edit-gate.py` 单消息拒绝后模型仍未补 `Unit:` 行而直接第二次写入通过 `≥ 3` 次，或小改误拦被椰椰标记干扰 `≥ 3` 次 → 重议豁免清单或放行策略。
6. 规划模式下误调用 `advisor_dispatch(scene="work")` `≥ 1` 次 → 在 `command-gate.py` 增加基于 `transcriptPath` 规划态的机械阻断。
7. 复杂方案盲双轨单次耗时过长被打断 `≥ 2` 次，或四栏合并「采纳增量」连续 `5` 次为空 → 复议盲双轨触发条件与默认拨盘。
8. 主线程自改正确性关键代码却在会话结束时无 `advisor_review` 回执 `≥ 3` 个 → 评估在 `receipt-gate.py` 增设检查提示。

## 后续演进

- **1.1.0 简化与纠偏（见 [ADR 0005](0005-simplify-routing-review-triage-and-drop-telemetry.md)）：** `1.1.0` 周期保留本文四阶段泳道与原生机制优先架构，局部演进以下决定：取消运行器静态模型/强度白名单改由路由档案单一校验并原样透传安全标识符；彻底移除 `telemetry.jsonl` / `flag.py` / `audit-telemetry.py` 与 `_injected_conv_id` / `main_session_id` 会话归属注入链并将 `command-gate` 收窄为仅防轮询；解耦 `[车道]` 可读标题与待处理文件名并改由 `stdin` 直传提示词；将跨厂商审查细化为 `blocking` / `suggestion` / `rare` 三级与两轮封顶；补全工作树/蜂群反向边界、固定槽位、脏工作区按 `Files` 验收、`research` 默认 `Model="flash"`，并将 13 份随包文档压至 `≤ 17,000` 字符与用 `docs/agents/periodic-review.md` 取代自动台账复盘。
- **门禁核心层（见 [ADR 0006](0006-gate-core-numbered-approval-and-session-coverage.md)）：** 决策 3 的小改免拍板快车道与决策 7 的写入关口放行条件改为：所有交付物改动都要用户回复 `批准 <编号>` 批准编号分工表；可见 `Unit:` 行和 `exit_plan_mode` 都不再授权写入。
