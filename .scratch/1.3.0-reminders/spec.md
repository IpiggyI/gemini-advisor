# 规格：1.3.0 去除硬拦截、改用一次性提醒并与 fable-advisor 7.4.0 对齐

Status: ready-for-human

日期：2026-12-22。作者：主会话。关联盲双轨回执：`Codex: ce370b89a2ea`（`gpt-6.3-astra[medium]`，`error_class: complete`）。参照相邻仓库 `fable-advisor` 7.4.0（`ADR 0050`，提交 `3bd992b`）。

## 1. 背景与已拍板决策

### 1.1 问题背景

椰椰在实际使用 `gemini-advisor 1.2.1` 修改脚本的会话中遇到两类硬拦截摩擦：

1. 用户事先已明确说明无需交叉审查，但在回复批准计划表后，主代理仍被钩子强制要求派发 Codex 交叉审查。
2. 批准口令解析过严，多敲一个逗号或未放在句首均触发拦截。

椰椰倾向采用「软、中、硬」三档中的**中档**策略：不合规时提醒一次，绝不硬拦，让真实问题与边界在后续使用数据中暴露，再决定是否收紧。本版本据此与 `fable-advisor 7.4.0`（ADR 0050）对齐，收缩功能面并将拦截门全面降级为一次性提醒。

### 1.2 已拍板决策

1. **删除 `check` 场景**：仅保留 `plan`、`work`、`review` 三个场景；同一问题两次失败后的诊断复核改为在 `plan` 场景或独立只读子代理中使用只读契约。
2. **清理门禁遗留与严格校验字段**：从 MCP、CLI、规格和回执中移除以下 7 个字段以及失去判断依据的派生字段 `escalated`：
   - `plan_id`
   - `unit_names`
   - `review_sha256`
   - `review_files`
   - `review_frozen_at`
   - `allow_stale_reuse_reason`
   - `escalate_reason`
   同时，当 `review` 省略 `files` 时回退采集整个工作树的 Git 差异（非 Git 工作树下给出补充 `files` 的提示并照常只读执行）。
3. **版本号定为 `1.3.0`**（与 `fable-advisor 7.4.0` 同口径：收缩功能面、不引入新架构）。
4. **先盲双轨再开工**：先执行只读 Codex `scene=plan`（回执 `ce370b89a2ea`）核对边缘风险并四栏合并，落盘本规格与 8 张工单，经椰椰批准后再实施代码改动。

## 2. Antigravity 1.6.1 实机钩子探针结论

2026-12-22 在隔离临时工作区中以 `agy 1.6.1`、`gemini-4-hydrogen-low` 完成实机探针，核实以下协议约束：

- `PreToolUse` 返回 `{"decision": "allow", "reason": "..."}` 时，`reason` 会被宿主丢弃，模型无法看见。
- `PostToolUse` 仅支持 `overwriteResult`（整段替换工具输出），不支持 `additionalContext` 或 `injectSteps`。
- `PostInvocation` 在 `write_file` 或 `edit_file` 执行完成后立即触发，输入包含 `conversationId`、`rootConversationId`、`invocationNum`、`initialNumSteps` 与 `transcriptPath`（此时轨迹已落盘 `PLANNER_RESPONSE` 与对应 `GENERIC` 结果）；返回 `{"injectSteps": [{"systemMessage": {"systemMessage": "..."}}], "terminationBehavior": ""}` 时，系统消息会送达下一次模型调用，不阻塞也不终止工具执行。
- `Stop` 支持 `{"decision": "continue", "reason": "..."}` 或 `{"decision": "allow"}`，输入包含 `continuationActive` 与 `terminationReason`；配合独占提醒标记与 `continuationActive` 保护，单次返回 `continue` 可让模型多跑一轮阅读提醒，随后以 `allow` 正常结束。
- `agy plugin validate --strict --json` 已验证接受仅含 `SessionStart`、`PostInvocation`、`Stop` 的插件 `hooks.json`。

## 3. 盲双轨四栏合并记录（`Codex: ce370b89a2ea`）

### 一致结论

1. 删除全部 `PreToolUse` 钩子（`plan-gate.py`、`edit-gate.py`、`command-gate.py`）、`receipt-gate.py`、`gate_core.py` 及 `tests/replay/`（46 条回放用例）；`hooks.json` 仅保留 `SessionStart`（`session-start.py`）、`PostInvocation`（`judgment-reminder.py`）、`Stop`（`receipt-reminder.py`）。
2. 提醒去重采用用户主目录 `~/.gemini-advisor/reminded/` 下的独占标记文件；工作区 `receipts/`、`running/` 与用户主目录 `reminded/` 保留期统一为 30 天。
3. 删除 `check` 场景及 7 个旧字段加 `escalated`；新入口收到旧字段时按未知输入拒绝并附迁移说明，历史回执保持只读兼容。
4. 派发入口与运行器仅保留三类拒绝：
   - 嵌套车道递归调用（环境变量 `GEMINI_ADVISOR_LANE_ACTIVE=1`，`force` 不可越过）。
   - 300 秒失败冷却期（CLI `--force`、MCP 或规格 `force: true` 可覆盖）。
   - 读不懂或无事可做的输入（未知键或参数、重复或冲突参数、无效场景或模式、空目标、缺失或无效工作目录、不可读输入、`files` 越界、待验收文件冲突）。
5. 其余输入按意图宽松执行并输出诊断：`files`/`verification` 单字符串转为单元素数组，`interfaces`/`constraints` 字符串数组按行拼接，允许 `work` 不带 `verification`，标题规范化（合并换行、超 80 码点截断加 `…`、空白回退派生标题或 slug），清单外 `model`/`effort`/`service_tier` 原样透传（未知型号省略强度时不传 `-c model_reasoning_effort`），取消超窗续用拒绝与硬轮次上限（保留 `=== Round <n> ===` 前缀）。
6. 删除 `scripts/routing-profile.mjs` 运行时核对；场景模板 frontmatter 声明 `default_dial: gpt-6.3-astra[medium]` 与 `escalation_dial: gpt-6.3-astra[high]`，新增 `tests/test_routing_defaults.py` 校验与 `routing-profile.md` 及 `run-codex.mjs` 已知型号列表一致。
7. 报告类场景（`plan`、`review`）绝不执行 `verification` 命令，收到时照常派发并在标准错误、摘要与异步返回中说明未执行及如何提供已有结果。
8. 结束摘要与主代理交回将**运行状态**、**验证结果**、**评审判词**三项分开表达。
9. 规则与复盘对齐：方案拍板改用 `ask_question`（用户打字由主代理按语义理解）；评审按风险或用户点名触发（跨厂商仅用户点名时必须）；盲双轨改为可选；用户分工声明压过默认规则；判断行面向用户且非前提；复盘按两侧更新后 14 天观察窗口记录关键指标。

### 采纳增量

以下 6 项增量来自 `Codex: ce370b89a2ea`，已对照当前源码核实后采纳：

1. **异步警告送达**：`dispatch.mjs` 异步启动 `run-codex.mjs` 时使用 `stdio: "ignore"`，子进程 stderr 无法送达派发者。因此输入转换与报告类 `verification` 忽略提示在 `prepareDispatch` 中完成收集，随异步 JSON 的 `warnings: [...]` 直接返回（同步 CLI 同时写入 stderr），并将忽略的验证命令计数持久化进回执供摘要展示。
2. **MCP 联合类型校验与 `advisor_review` 对齐**：同步升级 `mcp-server.mjs` 的 `validateToolArguments` 以支持字符串或数组联合类型（`files`、`verification`、`interfaces`、`constraints`），移除 `service_tier` 固定枚举，允许 `advisor_review` 接收 `verification`（走报告类未执行提示而非清空或拒绝），并将 `advisor_status` 的 `recent_receipts` 对齐为三项摘要字段。
3. **`judgment-reminder.py` 结果关联与位置维度去重**：按 `initialNumSteps` 扫描本次新增的 `write_file`/`edit_file`，关联紧随其后的 `GENERIC` 结果并跳过失败写入；判断行去重摘要包含声明所在步骤位置，防止两个文本相同的独立工作单元共用标记；单次调用中的多次写入合并为一条提醒。
4. **`session-start.py` 独立清理主目录提醒标记**：清理 `~/.gemini-advisor/reminded/` 不得放在 `<cwd>/.gemini-advisor` 不存在时的提前返回之后。
5. **`scenes/plan.md` 兼容诊断契约**：补充一句说明，使诊断或事实核查任务可直接按 `file:line` 证据回答所问问题，不必强套设计单元四节模板。
6. **原生 Git 整树差异、独占创建与参数安全**：省略 `files` 时走原生 Git 命令（而非 `expandScopedFiles(["."])`）且限定在 `cwd`；待验收文件使用 `flag: "wx"` 独占创建；CLI 增加 `--help`、标量与布尔参数防重复、`--no-diff` 与 `--diff` 互斥校验；Windows 上自由传入 `model`/`effort`/`service_tier` 时确保 shell 控制字符安全。

### 代码核验排除项

1. **保留文件名 `plan-gate.md`（不改名为 `planning.md`）**：与 `fable-advisor 7.4.0` 保持一致，避免无谓重命名与引用断链。
2. **保留 `receipt_version: 1`（不升至 `2`）**：与 `fable-advisor 7.4.0` 及 ADR 0007 惯例一致；读取端宽容处理缺省与历史可选字段。
3. **随包钩子提醒文案使用简明英文与固定前缀**：固定前缀为 `gemini-advisor judgment reminder:` 与 `gemini-advisor receipt reminder:`，对齐 `fable-advisor 7.4.0`、本仓随包文案规范及 `periodic-review.md` 原始轨迹检索口径。
4. **整树评审差异包含未跟踪的非忽略文件，非 Git 目录优雅降级**：省略 `files` 且在 Git 工作树内时，参照 `fable-advisor 7.4.0` `runner-common.mjs:705-712` 通过 `git ls-files --others --exclude-standard -z -- .` 纳入未跟踪文件；在 Git 工作树外时附上建议传入 `files` 的说明并照常只读执行，不拒绝。
5. **不因 `review` 报告首行缺少裁决词而判定 `empty_report`**：对齐 `fable-advisor 7.4.0`，仅真正空白的报告才记为 `empty_report`；非空报告照常 `complete`，`verdict` 字段返回解析出的裁决词或首行供主代理判定。

### 待拍板分歧

无阻塞性分歧。Codex 在报告第 3 节列出的 7 项细节权衡均已按上述合并决议收敛，随本规格与工单清单一并呈请椰椰批准。

## 4. 详细技术设计

### 4.1 钩子与启动器

涉及文件：`plugins/gemini-advisor/hooks.json`、`hooks/run-hook.sh`、`hooks/run-hook.cmd`、`hooks/unit_rules.py`、`hooks/session-start.py`、`hooks/judgment-reminder.py`、`hooks/receipt-reminder.py`。

删除文件：`hooks/plan-gate.py`、`hooks/edit-gate.py`、`hooks/command-gate.py`、`hooks/receipt-gate.py`、`hooks/gate_core.py`、`hooks/gemini_adapter.py`。

| 事件 | 钩子脚本 | 行为与输出 |
|---|---|---|
| `SessionStart` | `session-start.py` | 父会话注入判断卡；独立清理主目录 `~/.gemini-advisor/reminded/` 中超 30 天标记，以及工作区 `.gemini-advisor/{receipts,running}/` 中超 30 天文件（保护待验收规格对应回执与验证日志，保持 `lstat` 与重解析点防护）。 |
| `PostInvocation` | `judgment-reminder.py` | 豁免子代理与协调/临时/工作区外/通用外部运行标记正则 `^\.[a-z0-9-]+-advisor/running/[0-9a-f]{64}\.json$`。仅当本次调用（`step_index >= initialNumSteps`）存在成功完成的交付物 `write_file`/`edit_file`，且最近一条判断行（支持 `Unit:` 行与三/四列中英文分工表，忽略代码块围栏）为 `who=self`（或中文主会话）或本会话无判断行时，独占创建标记后通过 `injectSteps` 注入一次 `gemini-advisor judgment reminder:` 系统消息，`terminationBehavior` 置空。 |
| `Stop` | `receipt-reminder.py` | `continuationActive=true` 或非 `NO_TOOL_CALL` 终止态时直接返回 `allow`。扫描工作区与轨迹中派发目录的 `.gemini-advisor/pending/*.json`，对无 `complete` 回执且无新鲜（`< 180s`）运行标记的规格，按 `(conversationId, norm_dir, spec_hash, state)` 独占创建标记后合并返回一次 `continue`（原因以 `gemini-advisor receipt reminder:` 开头，含可直接运行的 `run-codex.mjs` 命令、冷却时 `--force` 提示、以及「非本会话排出的规格勿删勿重跑」说明）。 |

- 豁免目录清单：`.scratch/`、`.memory/`、`.gemini-advisor/`、`.trellis/`、`.agent-discuss/`、`docs/adr/`、`docs/agents/`，以及根文件 `CONTEXT.md`、`AGENTS.md`、`GEMINI.md`。
- 标记目录与格式：`~/.gemini-advisor/reminded/<session>-<kind>-<sha256>`，独占创建（`O_CREAT | O_EXCL` / `open(..., "x")`）；创建失败时写入 stderr 并放行。
- 异常与缺 Python 时全部 fail-open，退出码恒为 `0`，绝不输出 `deny`。
- `run-hook.sh` 与 `run-hook.cmd` 移除 `command-gate` 预筛选与 Windows 临时缓冲，仅保留三项钩子白名单、UTF-8 与缺 Python 回退。

### 4.2 派发入口、运行器与 MCP

涉及文件：`plugins/gemini-advisor/scripts/{dispatch,run-codex,runner-common,mcp-server,wait-receipt}.mjs`、`skills/orchestration/scenes/{plan,work,review}.md`。

删除文件：`scripts/routing-profile.mjs`、`skills/orchestration/scenes/check.md`、`docs/zh/skills/orchestration/scenes/check.md`。

- **场景 frontmatter 规范**：包含 `scene`、`mode`、`default_dial`、`escalation_dial`、`auto_diff`、`after`；三场景默认拨盘均为 `gpt-6.3-astra[medium]`，`escalation_dial` 为 `gpt-6.3-astra[high]`。`advisor_doctor` 改为直接校验 `routing-profile.md` 可读性与三份场景模板 frontmatter，不再依赖 `routing-profile.mjs`。
- **三类拒绝**：
  1. `GEMINI_ADVISOR_LANE_ACTIVE=1`：在 `dispatch.mjs`、`mcp-server.mjs` 与 `run-codex.mjs` 均拒绝（`force` 不可绕过），并注入到 spawned `codex` 子进程环境变量中。
  2. 300 秒冷却期：`--force` / `force: true` 可覆盖。
  3. 不可读或无事可做的输入：未知键/参数、重复标量或布尔参数、`--no-diff` 与 `--diff` 互斥、无效场景（报 `plan`、`work`、`review`）或模式、空目标、无效 `cwd`、不可读文件、`files` 越界、待验收文件冲突（`flag: "wx"`）。
- **宽松规范化与警告传播**：单字符串 `files`/`verification` 转数组，数组 `interfaces`/`constraints` 按行拼接，标题规范化，`work` 允许空 `verification`，清单外 `model`/`effort`/`service_tier` 原样透传（未知 `model` 省略 `effort` 时不传 `-c model_reasoning_effort`，Windows 端安全转义控制字符），不拒超窗续用与第三轮评审（保留 `=== Round <n> ===` 前缀）。转换与忽略警告通过 CLI stderr 及异步 JSON `warnings` 数组返回。
- **报告类只读与整树差异**：`plan` 与 `review` 绝不将 `verification` 写入待执行提示词，也绝不调用 `runVerification`；`review` 显式传 `files` 时沿用逐文件差异，省略 `files` 时走限定于 `cwd` 的原生 Git 整树差异（含未跟踪非忽略文件与无初始提交 `HEAD`），非 Git 工作树附提示照常只读执行。
- **三项独立结果**：同步 CLI、`wait-receipt.mjs`、MCP 派发/审查与 `advisor_status`（含 `recent_receipts`）统一输出分离的运行状态（`error_class` / `run_status`）、验证结果（`verification_summary` 含明确 `status`：`passed`、`failed`、`none_unverified`、`not_run_report`、`not_run_aborted` 及人类可读说明）与评审判词（`verdict`）。仅真正空白报告记为 `empty_report`。
- **回执字段**：保持 `receipt_version: 1`，移除 `plan_id`、`unit_names`、`review_sha256`、`review_files`、`review_frozen_at`、`allow_stale_reuse_reason`、`escalate_reason`、`escalated`；可新增可选 `ignored_verification_count` 支撑三项摘要。

### 4.3 规则、文档、双语孪生与协调件

- 随包文档与 `docs/zh/**` 一一同步：`rules/AGENTS.md`、`delegation-card.md`、`SKILL.md`、`plan-gate.md`、`runners.md`、`lanes-swarm.md`、`routing-profile.md`、`lane-preamble.md`、`lane-preamble-report.md`、`scenes/{plan,work,review}.md`（删除 `check.md` 双语两份）。
- 协调件与发布件：`docs/adr/0009-reminders-not-refusals-and-surface-alignment.md`（并向 ADR 0004–0008 追加状态/回指）、`CONTEXT.md`、`AGENTS.md`、`README.md`、`docs/agents/periodic-review.md`（增加 1.3.0 上线后 14 天观察指标与两类提醒统计口径）、`docs/agents/plugin-release.md`、`docs/manuals/1.3.0.html`、`plugins/gemini-advisor/plugin.json`（版本 `1.3.0` 与新描述）。

### 4.4 测试策略

- 删除旧硬门禁测试：`tests/replay/`、`tests/test_gate_core_replay.py`、`tests/test_plan_gate.py`、`tests/test_edit_gate.py`、`tests/test_command_gate.py`、`tests/test_receipt_gate.py`、`tests/test_gemini_adapter.py`。
- 新增测试：`tests/test_judgment_reminder.py`、`tests/test_receipt_reminder.py`、`tests/test_hook_launcher.py`、`tests/test_routing_defaults.py`。
- 更新测试：`tests/test_session_start.py`、`tests/test_dispatch.py`、`tests/test_runner_contract.py`、`tests/test_runner_lifecycle.py`、`tests/test_mcp_server.py`、`tests/test_context_budget.py`、`tests/test_gate_list_parity.py`、`tests/test_shipped_wording.py`、`tests/test_zh_mirror.py`、`tests/test_hooks_windows.cjs`、`tests/test_runner_lifecycle_windows.cjs`。

### 4.5 工单依赖关系

- 工单 01 先行（ADR 0009 冻结公开契约）。
- 钩子线（02 → 03、04）与运行器/MCP 线（05 → 06）文件互不相交，可并行执行。
- 文档与镜像线（07）在 02、05、06 完成后执行。
- 清理、双层说明书与批次验收（08）在 03、04、06、07 完成后执行。

## 5. 不在范围内

- 引入 Claude Code 特有的 `<role>-<tier>` 代理文件体系（`gemini-advisor` 无该组件）。
- 新增自动台账、打点或遥测文件（延续无台账复盘原则）。
- 为收尾提醒增加基于会话记录的规格归属推断。
- 改动现有冷却记录格式（仅保留 300 秒冷却与 `--force` 覆盖）。
- 未获椰椰当次授权前执行 Git 提交、推送、打标签或本机插件重装。

## Batch checks

以下批次检查已在合入与 ADR 0010 深度精简后完成（2026-12-22，WSL 环境）：

1. **插件严格校验**（覆盖工单 02–08，执行方：主会话，时机：合入后）：`agy plugin validate plugins/gemini-advisor --strict --json` — `passed`（`hooks: 3`、`mcpServers: 1`、`rules: 1`、`skills: 1`、`findings: []`）
2. **全量 Python 测试套件（14 项）**（覆盖工单 02–08 与 ADR 0010，执行方：主会话，时机：合入后）：`test_zh_mirror.py`（12/12）、`test_shipped_wording.py`（42/42）、`test_context_budget.py`（12 份随包文档 `11,369/12,000`，`README.md` `8,762/9,000`，较 1.2.1 基线 `15,933` 缩减 28.6%）、`test_gate_list_parity.py`（EN/ZH 五项决策门、三场景分离、全仓覆写原话唯一归属全部通过）、`test_routing_defaults.py`（通过）、`test_doc_hygiene.py`（8/8）、`test_hook_launcher.py`（3/3）、`test_session_start.py`（3/3）、`test_judgment_reminder.py`（8/8）、`test_receipt_reminder.py`（6/6）、`test_dispatch.py`（8/8）、`test_runner_contract.py`（27/27）、`test_mcp_server.py`（3/3）及 `test_runner_lifecycle.py`（`runner-common.mjs` 三处时长截止改为 `performance.now()` 后通过）。第 2 轮 Codex 续审（`003cfab2305e`）3 条新增阻断已按椰椰决定修复并直验收口，不再派第 3 轮审查。 — `passed`
3. **原生 Windows Node 进程测试**（覆盖工单 02–06、08，执行方：椰椰原生 Windows 终端，时机：合入后）：`node tests/test_hooks_windows.cjs`（PASS 1–6 全过：`session-start` 注入与 30 天清理、`PostInvocation` 一次性提醒、`Stop` 一次性 `continue` 后 `allow`、无工作区目录独立清理 `reminded/`、缺 Python fail-open、无残留 `NUL` 或遥测文件）与 `node tests/test_runner_lifecycle_windows.cjs`（4 项全过：`recursive guard refused`、`inherited 2215ms`、`timeout 814ms`、`hang 2461ms`） — `passed`
4. **版本说明书结构与双主题渲染验收**（覆盖工单 08 与 ADR 0010 可见表格基线，执行方：主会话，时机：递增版本号前）：`docs/manuals/1.3.0.html` 通过 Python `html.parser` 检查（15 个唯一 `id`、8 个章节与侧栏锚点一一对应、零 `<select>`、每节至多 1 个 `<details>`、零 `:line` 锚点、零外链资源、零相对文件 `href`、零 `fable-advisor` 引用），并于仓外临时目录经 `127.0.0.1` HTTP 与 `playwright-cli` 在 `1440×900` 实测浅深双主题及更新后的深色预算条（0 控制台报错、0 警告、0 水平溢出、模拟器与主题切换正常，全部截图目检通过；临时目录已清理） — `passed`
5. **WSL 与 Windows 真实宿主冒烟**（覆盖全版本，执行方：主会话与椰椰，时机：安装 1.3.0 后）：`GEMINI_ADVISOR_LANE_ACTIVE=1` 嵌套拒绝已于 WSL 实测通过（`--force` 不可绕过，退出码 `1`）；隔离 `/tmp` 的 `agy -p` 实时冒烟因本机全局已装 1.2.1 前置门禁拦截 `write_file`，完整端到端宿主冒烟待椰椰授权安装 1.3.0 后在 WSL 与 Windows 补测 — `pending`（待安装后执行）

## Comments

- 2026-12-22：完成盲双轨 `Codex: ce370b89a2ea` 四栏合并并创建本规格与工单 01–08，等待椰椰审阅并批准开工。
