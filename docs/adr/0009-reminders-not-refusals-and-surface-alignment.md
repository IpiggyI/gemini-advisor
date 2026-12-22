# 0009 — 1.3.0 去除硬拦截、改用一次性提醒并与 `fable-advisor` 7.4.0 对齐

- **Status**: accepted（2026-12-22 椰椰批准 `.scratch/1.3.0-reminders/spec.md` 与 `Plan-ID: P1`，关联盲双轨回执 `Codex: ce370b89a2ea`；随 1.3.0 发布）
- **Date**: 2026-12-22
- **影响范围**:
  - 钩子与启动器：`plugins/gemini-advisor/hooks.json`、`hooks/run-hook.sh`、`hooks/run-hook.cmd`、`hooks/unit_rules.py`、`hooks/session-start.py`；新增 `hooks/judgment-reminder.py`、`hooks/receipt-reminder.py`；删除 `hooks/plan-gate.py`、`hooks/edit-gate.py`、`hooks/command-gate.py`、`hooks/receipt-gate.py`、`hooks/gate_core.py`、`hooks/gemini_adapter.py`。
  - 派发、运行器与 MCP：`plugins/gemini-advisor/scripts/{dispatch,run-codex,runner-common,mcp-server,wait-receipt}.mjs`；删除 `scripts/routing-profile.mjs`。
  - 场景、随包文档与中文孪生：`plugins/gemini-advisor/rules/AGENTS.md`、`skills/orchestration/{delegation-card,SKILL,plan-gate,runners,lanes-swarm,routing-profile,lane-preamble,lane-preamble-report}.md`、`skills/orchestration/scenes/{plan,work,review}.md` 及对应 `docs/zh/**`；删除 `skills/orchestration/scenes/check.md` 与 `docs/zh/skills/orchestration/scenes/check.md`。
  - 协调件与发布物：`CONTEXT.md`、`AGENTS.md`、`README.md`、`docs/agents/periodic-review.md`、`docs/agents/plugin-release.md`、`docs/manuals/1.3.0.html`、`plugins/gemini-advisor/plugin.json`（版本 `1.3.0`）。
  - 测试：删除 `tests/replay/` 及 6 个旧钩子/适配器测试；新增 `tests/test_hook_launcher.py`、`tests/test_judgment_reminder.py`、`tests/test_receipt_reminder.py`、`tests/test_routing_defaults.py`；更新其余全部 Python 与 Windows Node 测试。
- **关联**: 参照同级仓 `fable-advisor` 7.4.0（`ADR 0050`，提交 `3bd992b`）；任务件见 [`.scratch/1.3.0-reminders/spec.md`](../../.scratch/1.3.0-reminders/spec.md) 与工单 01–08。对历史决策记录的取代与修订如下表：

| 决策记录 | 受影响的部分 | 处理 | 本 ADR |
|---|---|---|---|
| [ADR 0004](0004-swimlane-workflow-native-agy-and-thin-mcp.md) | 决策 3 中的 `check` 场景与强制口令拍板、决策 4 的 `check` 场景表行与 `escalate_reason` 硬拦、决策 5 的 `routing-profile.mjs` 运行时核对与硬超时续用拒执行、决策 7 的 `PreToolUse` 硬关口 | 撤回硬拦、`check` 与 `routing-profile.mjs`；保留四阶段、原生 `research`/条件 `swarm` 与薄 MCP 架构 | 决策 1–6 |
| [ADR 0005](0005-simplify-routing-review-triage-and-drop-telemetry.md) | 决策 1 的「偏离默认须带 `escalate_reason`」与决策 2 的 `command-gate.py` 防轮询拦截 | 撤回；保留无台账定期复盘与三级审查定级纪律 | 决策 4、5、8 |
| [ADR 0006](0006-gate-core-numbered-approval-and-session-coverage.md) | 决策 2 的编号分工表与口令解析、决策 3–4 的持续拒绝、决策 9 的共用核心 `gate_core.py` 与 `tests/replay/`、决策 10 的旧降级口径 | 全部撤回 | 决策 1、2、7 |
| [ADR 0007](0007-approved-plan-gate-and-cross-vendor-review.md) | 决策 1–6 的无状态批准周期、强制对面厂商闭环、六项审查约束、两轮上限硬停与 `review_sha256` 冻结字段 | 撤回强制闭环、硬停与冻结字段；保留按派发目录收齐回执的思路与逐文件差异能力 | 决策 1–6 |
| [ADR 0008](0008-review-triage-anti-formalism-and-host-small-edit.md) | 决策 3 的方式 B 宿主层无表小改通道与决策 4 的撤销口令解析定论 | 撤回（所有交付物写入已不再设前置硬拦）；保留反形式主义判断尺子与定级收敛 | 决策 1、7、8 |

## 背景

1. **真实使用摩擦**：在修改脚本的真实会话中，椰椰事前已明确说明无需交叉审查，但在回复批准后，主代理仍被钩子硬拦并被迫派发 Codex 交叉审查。同时，批准口令解析过严，多敲一个逗号或未放在句首均触发拦截。
2. **策略转向**：椰椰明确偏好「软、中、硬」三档中的**中档**策略——发现不合规时提醒一次，绝不硬拦，让真实问题与边界在后续使用数据中暴露，再决定是否收紧。本版本与 `fable-advisor 7.4.0`（ADR 0050）对齐，收缩功能面。
3. **Antigravity 1.6.1 实机钩子探针结论（2026-12-22）**：
   - `PreToolUse` 返回 `{"decision": "allow", "reason": "..."}` 时，`reason` 会被宿主丢弃，模型看不到。
   - `PostToolUse` 仅支持 `overwriteResult`（整段覆盖工具输出），不支持 `additionalContext` 或 `injectSteps`。
   - `PostInvocation` 在 `write_file`/`edit_file` 执行完毕后触发，轨迹已落盘 `PLANNER_RESPONSE` 与对应 `GENERIC` 结果；返回 `{"injectSteps": [{"systemMessage": {"systemMessage": "..."}}], "terminationBehavior": ""}` 可把提醒送达下一次模型调用，不阻塞也不终止执行。
   - `Stop` 支持 `{"decision": "continue", "reason": "..."}` 或 `{"decision": "allow"}`；配合独占标记与 `continuationActive` 保护，单次 `continue` 可让模型多跑一轮阅读提醒，随后以 `allow` 正常结束。
   - `agy plugin validate --strict --json` 已确认接受仅含 `SessionStart`、`PostInvocation`、`Stop` 的清单。

## 决策

1. **零工具拦截、零永久阻断，仅保留三个钩子**：
   - 删除全部 `PreToolUse` 钩子（`plan-gate.py`、`edit-gate.py`、`command-gate.py`）、`receipt-gate.py`、`gate_core.py`、`gemini_adapter.py` 与 `tests/replay/`。
   - `hooks.json` 仅注册 `SessionStart`（`session-start.py`）、`PostInvocation`（`judgment-reminder.py`）和 `Stop`（`receipt-reminder.py`）。所有钩子退出码恒为 `0`，异常与缺 Python 时 fail-open，绝不输出 `deny` 或 `permissionDecision`。
   - 启动器 `run-hook.sh` 与 `run-hook.cmd` 移除命令快筛、Windows 临时文件缓冲与 `GEMINI_ADVISOR_BUFFERED`。
2. **一次性提醒与 30 天保留期**：
   - **判断行提醒（`judgment-reminder.py`）**：仅当本次调用（`step_index >= initialNumSteps`）存在关联 `GENERIC` 结果且未失败的交付物 `write_file`/`edit_file`，且最近有效判断行（兼容 `Unit:` 行与三/四列中英文分工表，忽略代码块与引用）为 `who=self`（或中文主会话）或尚无判断行时，以简明英文前缀 `gemini-advisor judgment reminder:` 注入一次系统消息；`who=self` 按 `(step_index, raw_line)` 去重，无判断行按会话 `"missing"` 去重，单次调用多写入合并为一条。
   - **收尾提醒（`receipt-reminder.py`）**：与审批、评审或 `REJECT` 无关；`continuationActive=true` 或非 `NO_TOOL_CALL` 终止态直接放行；扫描工作区与轨迹派发目录下 `.gemini-advisor/pending/*.json`，对无 `complete` 回执且无新鲜（`< 180s`）运行标记的规格，按 `(norm_root, spec_hash, state)` 独占去重后合并返回一次 `continue`（前缀 `gemini-advisor receipt reminder:`），给出可执行命令、冷却 `--force` 提示与「非本会话排出的规格勿删勿重跑」说明。
   - **独占标记与清理**：提醒标记保存在 `~/.gemini-advisor/reminded/<session>-<kind>-<sha256>`，独占创建（`O_CREAT | O_EXCL` / `open(..., "x")`）；`session-start.py` 将保留期从 7 天统一延长到 30 天，分别独立清理工作区 `.gemini-advisor/{receipts,running}/`（保护待验收规格对应回执与日志）与主目录 `~/.gemini-advisor/reminded/`（不受工作区目录缺失影响），保持 `lstat` 与 Windows 重解析点保护。
3. **三场景重构与默认拨盘承载**：
   - 删除 `check` 场景及中文孪生，仅留 `plan`、`work`、`review`；同一问题两次失败后的诊断复核改为使用 `plan` 场景只读契约或只读子代理，`scenes/plan.md` 补充诊断兼容说明。
   - 删除 `scripts/routing-profile.mjs` 运行时核对；三份场景模板顶部用 YAML frontmatter 声明 `scene`、`mode`、`default_dial: gpt-6.3-astra[medium]`、`escalation_dial: gpt-6.3-astra[high]`、`auto_diff`、`after`；新增 `tests/test_routing_defaults.py` 校验场景默认值与 `routing-profile.md` 表格及 `run-codex.mjs` 已知型号列表一致。
4. **移除 7 个遗留字段与 `escalated`**：
   - 从 MCP、CLI、规格与回执中删除 `plan_id`、`unit_names`、`review_sha256`、`review_files`、`review_frozen_at`、`allow_stale_reuse_reason`、`escalate_reason` 及派生字段 `escalated`；新入口收到旧字段按未知输入报错并给迁移提示；历史回执保持只读兼容，`receipt_version` 维持 `1`。
5. **运行器与派发入口仅留三类拒绝，其余宽松执行**：
   - 仅保留三类拒绝：① 嵌套车道递归（`GEMINI_ADVISOR_LANE_ACTIVE=1`，`force` 不可绕过，注入 spawned `codex` 子进程环境）；② 300 秒失败冷却（`--force` / `force: true` 覆盖）；③ 不可读或无事可做输入（未知键/参数、重复标量/布尔参数、`--no-diff` 与 `--diff` 互斥、无效场景/模式、空目标、无效 `cwd`、不可读文件、`files` 越界、待验收文件冲突且用 `flag: "wx"` 独占创建）。
   - 其余情况按意图执行并给出诊断：单字符串 `files`/`verification` 转单元素数组，字符串数组 `interfaces`/`constraints` 按行拼接，允许 `work` 无 `verification`，标题规范化（合并换行、超 80 码点截断加 `…`、空白回退派生/slug），清单外 `model`/`effort`/`service_tier` 校验无控制字符后原样透传（未知型号省 `effort` 时不传 `-c model_reasoning_effort`），取消超窗续用拒绝与硬轮次上限（保留 `=== Round <n> ===` 前缀）。异步警告由 `prepareDispatch` 收集并随异步 JSON 的 `warnings` 数组返回（同步模式同时写 stderr）。
6. **修复两处传达与恢复整树评审差异**：
   - 报告类场景（`plan`、`review`）绝不把 `verification` 写入提示词，也绝不调用 `runVerification`；收到时记录 `ignored_verification_count` 并在 stderr、异步 `warnings`、回执与摘要中说明未执行及如何通过 `files`/`objective`/`constraints` 传已有结果。`advisor_review` 不再静默剥离 `verification`。
   - 结束摘要与 `advisor_status`（含 `recent_receipts`）复用 `formatReceiptSummary`，分离运行状态（`run_status` / `error_class`）、验证结果（`verification_summary` 含 `passed`/`failed`/`none_unverified`/`not_run_report`/`not_run_aborted` 与说明）及评审判词（`verdict`，仅 `review` 解析）；仅真正空白报告记为 `empty_report`。
   - `review` 显式传 `files` 时沿用逐文件差异；省略 `files` 且未设 `no_diff` 时，在 Git 工作树内按 `cwd` 执行原生整树差异（含未跟踪非忽略文件与无初始提交 `HEAD`），在 Git 外附提示并照常只读执行。
7. **拍板、评审与声明规则对齐**：
   - 方案拍板改用宿主 `ask_question` 选择题；用户直接打字时由主代理按语义判断（撤销先停受影响动作；否定、条件或不确定时先复述确认）。
   - 盲双轨改为可选，取消固定四栏标题与 `Codex: <12-hex>` 强检。
   - 日常改动由主代理读差异验收；仅用户要求或现有检查排不掉高代价错误（删错数据、动账号权限、计费错误、不可撤回外部写入）时另请独立读者；跨厂商仅用户点名时必须，对应车道不可用时停下告知。
   - 用户在本会话或仓库指令文件写明的分工声明（含免审要求）压过默认规则；判断行面向用户且非任何动作前提。
8. **版本号 `1.3.0` 与无台账 14 天复盘**：
   - 本次定位为对 1.x 的功能面收缩与体验修复，版本号定为 `1.3.0`。
   - 不新增任何自动台账或打点文件；复盘仍按 `docs/agents/periodic-review.md` 直接遍历原始会话日志与回执。

## 未采纳

- **将 `plan-gate.md` 改名为 `planning.md`**：与 `fable-advisor 7.4.0` 保持一致，避免无谓重命名与引用断链。
- **将 `receipt_version` 升至 `2`**：读取端宽容处理可选与遗留字段，保持 `1` 更平滑。
- **随包钩子提醒文案硬编码为中文**：保持简明英文固定前缀，与 `fable-advisor 7.4.0`、本仓随包文案规范及复盘检索口径一致。
- **引入 Claude Code 特有的 `<role>-<tier>` 代理文件体系**：`gemini-advisor` 无该组件。
- **为收尾提醒增加基于轨迹的规格归属推断**：仅在提醒中明确提示「非本会话排出的规格勿删勿重跑」，避免因轨迹格式变化误判。

## 已知缺口

- **依赖宿主送达 `PostInvocation` 的 `injectSteps` 与 `Stop` 的 `continue`**：WSL 侧已在 `agy 1.6.1` 探针验证；Windows CLI 与桌面端需在安装 1.3.0 后完成真实宿主冒烟。
- **Windows 上自由参数传递给 `codex` 子进程依赖 `shell: true`**：需在原生 Windows Node 环境中跑通 `test_runner_lifecycle_windows.cjs` 与 `test_hooks_windows.cjs`。
- **提醒标记目录不作统计来源**：`~/.gemini-advisor/reminded/` 仅用于防重复提醒，30 天自动清理；复盘仍以原始轨迹与回执为准。

## 复盘条件

两侧更新至 `1.3.0` 之日起 14 天后，按 `docs/agents/periodic-review.md` 只读复盘：

1. 用户明确要求与实际执行不符的次数与案例 → 定位传达断点并修复。
2. 该审未审并造成具体后果的案例 → 评估收紧风险触发评审条件。
3. 明显选错型号或强度的次数 → 评估是否补充选型提示。
4. 判断行提醒与收尾提醒各自的发出次数、随后改派或处理次数、照旧继续次数、无法判定次数，以及 `who=self` 判断行占比 → 由椰椰按数据决定两个提醒留不留。
