# 1.0.0 四阶段泳道协同、原生 `agy` 调度与 Codex 四场景双模薄 MCP 改造

Status: resolved

依据：[ADR 0004](../../docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md)（`Status: accepted`，2026-12-12 椰椰审定）。第 0 阶段实机探针记录：[工单 01](issues/01-agy-hooks-and-mcp-probes.md)（`Status: resolved`）。

## 目标

- **消除低频调用与空载：** 退役原三角色（`explorer`/`worker`/`advisor`）× 三档（`mainstay`/`crux`/`rescue`）角色池、`Route:` 路由行、「姿态/架构师」术语与 `route-gate.py`；新增开场判断卡注入（`SessionStart`）与兜底 `rules/AGENTS.md`，将日常委派摩擦降至接近零。
- **全面适配三种 Antigravity 入口：**
  1. **直接用模型：** 宽读取走原生 `invoke_subagent(research)`；局部小改由 `edit-gate.py`（利用探针实测零误拒时机）校验 `Unit:` 行后直走；独立后端或关键验收调薄 MCP 或 `dispatch.mjs`。
  2. **`Orchestrator` 模式：** 以 `plan-gate.py` 赋能 `exit_plan_mode`，普通/复杂方案先由规划模型呈交 `Unit:` 分工表待拍板后再放行转入执行模型；`edit-gate.py` 自动识别已完成的 `exit_plan_mode` 放行执行阶段写入。
  3. **`/swarm` 模式：** 解除原路由门对原生 `/swarm` 的误拦；在判断卡与 `SKILL.md` 中对「2 个及以上文件不重叠、可并行写入独立模块」给出条件显式自主调 `swarm` 授权（推荐轻量通信与外部 CLI 壳 worker 用 `gemini-4-hydrogen-high`）；新增 `lanes-swarm.md` 规范 `plan.json` Overview、工作区合并与子 worker 经 CLI 调 `dispatch.mjs`（绕过子 `swarm` worker 禁 MCP 限制），并在汇总后由 `@coordinator` 调 `advisor_review` 做跨厂总审。
- **Codex 四场景两级拨盘与双模工具链：** 路由档案重构为 `## Codex scenes`（`plan`、`check`、`work`、`review` 各自 Default / Escalation 拨盘，升级须带 `escalate_reason`）；抽取车道无关内核 `runner-common.mjs`，升级 `run-codex.mjs`（`scene`、`-i` 传图、1h 续用检查、`reason`/`next_action`、中文分组计数修复、回执摘要安全截断），新增 `dispatch.mjs`、`wait-receipt.mjs`（零轮询后台等待）与零依赖薄 MCP 服务 `mcp-server.mjs`（配合 `command-gate.py` 经浅合并 `overwrite.Arguments` 自动注入 `conversationId`）。
- **双侧台账与 1.0.0 发布准备：** 落地 `~/.gemini-advisor/telemetry.jsonl`、现场打点 `flag.py` 与双侧审计脚本 `scripts/audit-telemetry.py`，预设 7 份文档字符硬上限并同步全部 `docs/zh/**` 孪生、词表、`README.md` 与 `docs/manuals/1.0.0.html`。

## 证据（WSL 基线，2026-11-16 至 2026-12-12）

| 指标 | 基线（WSL 96 有效会话） | 1.0.0 目标 | 来源 |
|---|---|---|---|
| `codex` 车道调用率 | `5 / 96`（`5.2%`，占写文件会话 `8.6%`） | 独立后端与正确性关键验收稳定走 `codex` | 本机 `transcript.jsonl` 统计 |
| `agy` `swarm` 角色池使用 | `0 / 96`（`0%`） | 退役角色池与 `route-gate.py`，归还原生 `/swarm` | 本机 `transcript.jsonl` 统计 |
| 技能空载与漏载 | `82/96` 未加载；加载 `14` 次中 `9` 次（`64.3%`）零派发 | `SessionStart` 判断卡 + `rules/AGENTS.md` + 薄 MCP | 本机 `transcript.jsonl` 统计 |
| 全局入口规则 | `~/.gemini/AGENTS.md` `0` 提及 | 提供可选一行更新指引交椰椰双侧同步 | `~/.gemini/AGENTS.md` |
| 主路径静态文档体量 | `SKILL` + `routing-profile` + `runners` ≈ `50 KB` | 主路径精简并由 `test_context_budget.py` 锁硬上限 | 仓库现状统计 |

## 计划

**实施工作规则。** 实施阶段按仓库 `AGENTS.md` 产物类别边界推进（协调件可由主代理直接编写；代码、测试、`routing-profile.md` 及孪生经 `worker` 完成，或按 `AGENTS.md` 实施姿态要求保持每项重要代码/散文改动经 `codex` `review` 独立第 3 层跨厂验收，两轮封顶）。注意 `plugins/gemini-advisor/plugin.json` 的 `version` 字段 bump 到 `1.0.0`、推送 `origin main` 与双侧 `agy plugin install` 均在工单 06 获椰椰当次明确授权后执行。

| 工单 | 内容 | 依赖 | 状态 |
|---|---|---|---|
| [01](issues/01-agy-hooks-and-mcp-probes.md) | 第 0 阶段实机探针（`SessionStart`、子代理与 `swarm` 隔离、`edit-gate` 时机、`Orchestrator` `exit_plan_mode`、MCP `overwrite.Arguments`、Windows 校验） | 无 | `resolved` |
| [02](issues/02-runner-common-codex-dispatch-and-mcp.md) | `runner-common.mjs`、`telemetry.mjs`、`routing-profile.mjs`（Codex 四场景）、`run-codex.mjs`、`dispatch.mjs`、`wait-receipt.mjs`、`mcp-server.mjs`、`mcp_config.json`、`routing-profile.md` 及其孪生与单元测试 | 01 | `resolved` |
| [03](issues/03-hooks-session-edit-plan-command-receipt.md) | 5 个钩子（`session-start.py`、`plan-gate.py`、`edit-gate.py`、`command-gate.py`、`receipt-gate.py`）、`telemetry.py`、`hooks.json`、跨平台包装脚本、删除 `route-gate.py` 与旧路由测试、新增全套钩子与 Windows 测试 | 01、02（场景与 `routing-profile` 接口） | `resolved` |
| [04](issues/04-telemetry-flag-and-audit-script.md) | `flag.py`、双侧审计脚本 `scripts/audit-telemetry.py`（`--since` 预过滤 + WSL/Windows 聚合 + `--redact`）及回归测试 | 02、03（台账事件格式定型） | `resolved` |
| [05](issues/05-skills-scenes-rules-zh-mirror-and-budget.md) | `rules/AGENTS.md`、`delegation-card.md`、`SKILL.md`、`runners.md`、`plan-gate.md`、`lanes-swarm.md`、4 份 `scenes/*.md`、`lane-preamble*.md`、删 `lanes-agy.md`、`plugin.json` 描述、`docs/zh/**` 孪生、`README.md`、`CONTEXT.md`、`AGENTS.md`、`test_context_budget.py`、`test_gate_list_parity.py`、`test_shipped_wording.py`、`test_zh_mirror.py` | 02、03 | `resolved` |
| [06](issues/06-manual-release-and-verification.md) | `docs/manuals/1.0.0.html`、`plugin.json` 升版 `1.0.0`、仓外 `~/.gemini/AGENTS.md` 可选更新指引、全量批次验收、授权后提交推送与 WSL/Windows 双端更新并跑通实机冒烟 | 02–05 全部完成验收 | `resolved` |

**分工表（`Unit:` 行）：**

- `Unit: 01 实机探针 who=self basis=第 0 阶段本机实测，结果决定 02–03 接口`（已完成）
- `Unit: 02 内核运行器与薄MCP who=codex scene=work basis=独立后端模块，接口已在 ADR 0004 定型`（`routing-profile.md` 同步改写后过 `codex` `review`）
- `Unit: 03 生命周期五钩子 who=codex scene=work basis=独立 Python 钩子与单元测试，接口已在 ADR 0004 定型`
- `Unit: 04 打点与复盘脚本 who=codex scene=work basis=独立 Python 工具链与夹具测试`（与 03 无共享文件时可并发或按依赖串行）
- `Unit: 05 准则散文与预算测试 who=self basis=无磁盘参照源的新准则与协调件，由主代理定稿；docs/zh 孪生与 README 经同模或 worker 同步`
- `Unit: 06 版本手册与发版收尾 who=self basis=协调件、批次验收与待授权发版`
- `Unit: 验收 who=codex scene=review basis=工单 02–05 核心代码与文档改动第 3 层跨厂验收`

**串行与隔离约束：**
- 工单 02 需先落地（确立 `routing-profile.md` 新表、`runner-common.mjs`、事件格式与 `dispatch.mjs` CLI），03、04、05 均直接依赖 02 锁定的文件名、参数名与回执字段。
- 工单 03 与 04 无共同修改文件时，可通过独立工作树或分别限定 `files` 并发推进；工单 05 在 02、03 接口落地并稳定后编写，确保文档、命令示例与 `test_context_budget.py` / `test_gate_list_parity.py` 一次对齐。

## 椰椰的决定（2026-12-12）

1. **`codex` 车道入口（1A）：** 采用双模架构——底层共用零依赖 `dispatch.mjs` / `run-codex.mjs`，顶层包一层极薄本地 stdio MCP 服务（4 个工具，经 `command-gate.py` 浅合并 `overwrite.Arguments` 自动注入会话 ID）；子 `swarm` worker 屏蔽 MCP 时直走 CLI `dispatch.mjs`。
2. **多模型范围（2A）：** 首轮聚焦 AGY 原生与 Codex（GPT）双引擎协同，`runner-common.mjs` 预留未来扩展口。
3. **原生调度分工（3A + 补充确认）：** 彻底退役 `explorer` / `worker` / `advisor` 三角色 × 三档填充表、`Route:` 行与 `route-gate.py`；宽读取回归原生 `invoke_subagent(research)`；单流交 `Orchestrator` + `plan-gate.py`；在判断卡写入条件显式授权允许 2+ 并行不重叠可写模块自主调 `swarm`，同时解除原门禁对 `/swarm` 的一切误拦；Codex 车道收敛为 `plan`、`check`、`work`、`review` 四场景 × 两级拨盘（升级需 `escalate_reason`）。
4. **双关口力度（4A）：** `edit-gate.py`（每条用户消息首次写入硬拒一次；且利用探针 2a 实测零同消息误拒）与 `plan-gate.py`（拦截 `exit_plan_mode`）同步上线。
5. **目标版本（5）：** 定版为 **`1.0.0`**（破坏性重构，脱离 `6.6.0` 旧架构）。
6. **GPT 型号与推理强度拍板（2026-12-12）：** 全部四个场景（`plan`、`check`、`work`、`review`）统一使用 `gpt-6.3-astra`，默认均为 `gpt-6.3-astra[medium]`、升级均为 `gpt-6.3-astra[high*, xhigh]`，任何情况不使用 `low` 档；`run-codex.mjs` 静态强度白名单维持 `low | medium | high | xhigh | max` 五档（暂不纳入 `ultra` 与 `persistent`），并保留 `gpt-6.2-astra`、`gpt-6.2-sol`、`gpt-6-astra`、`gpt-6.1-sol` 静态模型名兼容。

## Batch checks

- **WSL + Windows 插件严格校验：** 在 WSL 运行 `agy plugin validate plugins/gemini-advisor --strict --json` 并在 Windows 运行 `agy.exe plugin validate ... --strict --json`，均须退出码 `0` 且无 error/warning（仅允许说明性 note）。覆盖工单：02、03、05、06；执行者：主代理；时机：工单 05 合入后与工单 06 发版前；结果：`passed`（最终改码后实测 WSL 与 Windows 均退出码 `0`、`hooks: 5`、`mcpServers: 1`、`rules: 1`、`skills: 1`、`findings: []`；`docs/manuals/1.0.0.html` `61832` 字符零外链、无未渲染反引号、双流程 SVG 与标签闭环通过）。
- **Python 全量单元测试（WSL）：** 逐一运行 `tests/test_*.py`（含新增的 `test_dispatch.py`、`test_mcp_server.py`、`test_session_start.py`、`test_plan_gate.py`、`test_edit_gate.py`、`test_command_gate.py`、`test_telemetry.py`、`test_flag.py`、`test_audit_telemetry.py`、`test_context_budget.py`、`test_gate_list_parity.py`，以及更新后的 `test_runner_contract.py`、`test_runner_lifecycle.py`、`test_receipt_gate.py`、`test_shipped_wording.py`、`test_zh_mirror.py`）。覆盖工单：02–05；执行者：主代理；时机：工单 06 统一执行；结果：`passed`（最终改码后实测 `task-896` 16/16 套件全过：预算 `7/7`、镜像 `13/13`、措辞 `50/50`、`dispatch` `4/4`、`mcp_server` `2/2`、`session_start` `2/2`、`receipt_gate` `13/13`、`runner_contract` `27/27` 及 `runner_lifecycle` 全量通过；另有第 3 层 `codex` `review` 三轮追溯 `2569835a...` -> `bb418abc...` -> `8a1cc5cf...` 到达 3 轮上限后的 4 项收口修复已纳入并经本轮全量复测验证）。
- **Windows 原生生命周期与钩子回归：** 在 Windows 原生 Node 运行 `node tests/test_runner_lifecycle_windows.cjs` 与 `node tests/test_hooks_windows.cjs`（覆盖 `run-hook.cmd`、Windows 长提示词与进程树清理）。覆盖工单：02、03；执行者：主代理；时机：工单 03 合入后与工单 06 发版前；结果：`passed`（最终改码后 `task-901` Windows 暂存目录实测：生命周期 3/3 通过 `2481ms`/`982ms`/`2671ms`，`cmd /c` 钩子 `PASS 1`..`PASS 6` 全过）。
- **复盘审计脚本端到端校验：** 运行 `python3 scripts/audit-telemetry.py --home <wsl-home> --since 2026-11-16 --redact` 验证零报错且正常输出事件统计与脱敏报告。覆盖工单：04；执行者：主代理；时机：工单 04 完成后；结果：`passed`（最终改码后 `task-896` 实测 `elapsed=0.085s`、`rc=0`，`tests/fixtures/` 8 份合成夹具已取消 `.gitignore` 屏蔽并在 `git status` 可见）。
- **双端安装后实机冒烟（需椰椰授权）：** 在授权提交推送并执行双端 `agy plugin install` 后，于新会话验证 `SessionStart` 注入、`edit-gate` 拦截放行、`plan-gate` 校验、`advisor_doctor`、一次 `advisor_dispatch` / `advisor_review` 与原生 `/swarm` 无干扰运行。覆盖工单：06；执行者：主代理配合椰椰；时机：工单 06 收尾；结果：`passed`（已提交推送 `52cd4ec`，WSL 与 Windows 双侧 `agy plugin list` 均显示 `1.0.0` 与 `1 skill, 1 rule, 1 MCP server, 5 hooks`；WSL 隔离仓三项实机冒烟通过：`SessionStart` 注入、`edit-gate` 缺 `Unit:` 拒后带 `Unit:` 放行、`advisor_doctor` `1.0.0` 通过、`advisor_review` `13s` 返回 `ACCEPT` 且 `main_session_id` 回填准确、`Orchestrator` `plan_gate`+`approved_plan` 免拒放行、` /swarm` 无干扰完成，WSL `~/.gemini-advisor/telemetry.jsonl` 写入 `11` 条 `v1.0.0` 事件；Windows 隔离仓实机冒烟通过：`SessionStart` 注入、`edit_gate` `unit_present` 放行、`command_gate` `mcp_inject` 与 `advisor_doctor` 返回 `ok: true` / `plugin_version: 1.0.0`，Windows 台账写入 `3` 条 `v1.0.0` 事件）。
