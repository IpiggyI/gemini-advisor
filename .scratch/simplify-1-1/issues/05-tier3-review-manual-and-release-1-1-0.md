# 05：跨厂商第 3 层终验、`1.1.0` 版本说明书与待授权发版

Status: resolved

**前置阻塞：** 工单 04（三级审查与隔离纪律、子代理默认档位、随包散文瘦身与预算收紧）

**依据：** [总规格书](../spec.md)、[ADR 0005](../../../docs/adr/0005-simplify-routing-review-triage-and-drop-telemetry.md)（决策 9）、[发布指南](../../../docs/agents/plugin-release.md)

**建设内容：** 在全部代码与双语随包文档合入并稳定后，完成 `1.1.0` 发布前的全链路收尾。通过 `advisor_review` 对全批改动完成第 3 层跨厂商审查并闭环所有主代理确认的阻断项，在 WSL 与 Windows 原生运行全量批次验收，编写自包含双段中文 HTML 版本说明书并回指更新既有架构决策记录；全部验证通过后，等待用户当次授权再提升版本号至 `1.1.0`、提交推送并完成双侧插件更新与冒烟抽检。

## 验收标准

- [x] 对工单 01 至 04 的完整差异执行 `advisor_review` 第 3 层跨厂商审查，按新版三级定级规则复判所有发现并闭环全部 `blocking` 项（最多两轮；若第二轮仍有阻断项则停下交用户裁决）。
- [x] 下方 `## Batch checks` 表中所有发布前检查项全部执行通过，结果与实测字符预算记入表中与 `## Comments`。
- [x] 编写自包含双段中文 HTML 版本说明书（第一部分完整描述 `1.1.0` 行为，第二部分逐条对照 `1.0.0` 的全部变更与迁移说明），每条行为陈述均有源文件核验依据。
- [x] 向既有的 `1.0.0` 架构决策记录追加指向 `ADR 0005` 的回指说明，并将 `ADR 0005` 状态更新为已随 `1.1.0` 发布（在获准发版时落盘）。
- [x] 获得用户当次明确授权后，将插件版本提升为 `1.1.0`，按文件名精确暂存提交并推送，在 WSL 与 Windows 两侧完成插件安装更新并确认生效。

## Batch checks

各项在工单 01 至 04 全部验收通过后集中执行一次，结果记于下表与 `## Comments`。

| 编号 | 检查 | 覆盖 | 时机 | 结果 |
|---|---|---|---|---|
| B1 | 严格插件清单与组件校验（`agy plugin validate plugins/gemini-advisor --strict --json`） | 01–04 | 01–04 完成后 | 通过（`findings: []`，`hooks=5`，`mcpServers=1`，`rules=1`，`skills=1`） |
| B2 | WSL 全量 Python 自动化测试（双语镜像、随包文案、13 份文档预算、一致性校验、运行器契约与生命周期、派发器、MCP 服务、五个钩子） | 01–04 | 01–04 完成后 | 通过（WSL 全部 13 套 Python 套件退出码 `0`：`zh_mirror` 13/13、`shipped_wording` 47/47、`context_budget` 13/13 共 `15,665/17,000` 字符、`gate_list_parity` 4/4、`runner_contract` 28/28、`runner_lifecycle`、`dispatch` 6/6、`mcp_server` 3/3、`session_start` 2/2、`plan_gate`、`edit_gate`、`command_gate`、`receipt_gate` 13/13） |
| B3 | Windows 原生测试（`test_runner_lifecycle_windows.cjs` 与 `test_hooks_windows.cjs`） | 01–03 | 01–04 完成后 | 通过（Windows 原生 `node.exe`：`test_runner_lifecycle_windows.cjs` 3/3 通过，`test_hooks_windows.cjs` 6/6 通过） |
| B4 | 残余检索（确认随包产物与测试中不再残留已删除的遥测、打点、审计脚本、`_injected_conv_id`、`main_session_id`、`VALID_MODELS`、`shouldUsePromptFile`、`resolveSceneDial`、`Declared assumptions`） | 01–04 | 01–04 完成后 | 通过（`plugins/gemini-advisor/`、`docs/zh/`、`README.md` 零遗留；`tests/` 仅剩负向断言） |
| B5 | `1.1.0` 版本说明书事实核对（覆盖全貌与相对 `1.0.0` 每项改动，所有行为锚定源文件） | 05 | 说明书写成后 | 通过（已全文核对 `docs/manuals/1.1.0.html` 18 节与源码一致、零外链、`HTMLParser` 校验通过，5 处待授权文案已于发版时切换为 `1.1.0` 正式表述） |
| B6 | 发布后双侧更新抽检（WSL 与 Windows 均安装到 `1.1.0` 且新版规则与无台账运行正常） | 05 | 获授权推送并更新双侧后 | 通过（WSL 与 Windows 均装至 `1.1.0`；双侧已装 `mcp-server.mjs` `advisor_doctor` 返回 `plugin_version: "1.1.0"` 且诊断全绿；WSL 已装 `dispatch.mjs` `check` 回执 `3c9f936a...` `complete`、`stdin` 直传、零遥测写入，旧脚本缺失与 `^run_command$` 核验通过） |

## Comments

- **2026-12-12（第 3 层终审与批次检查 B1–B4）**：
  - 首轮审查回执 `14edd42af835556661b93293a2748f604bb83581db91bb37b39abac64d0c69d1`（会话 `01a26be6-bf71-7993-a498-72f298b50711`）给出 4 项阻断与 1 项建议；经 Codex 回执 `1b9e8414b32bd13a3ed7f783417df4f4ef308a97199081aa6268293832d88853` 修复 `runner-common.mjs`、`routing-profile.mjs` 与 `tests/test_runner_contract.py`、`docs/agents/periodic-review.md:31` 更新为 `gemini-4-neon[xhigh]`、完成 Windows B3 实测并补录工单 02/03 备注后，第 2 轮复审回执 `94aea0ae39c749464a30bc59940368f761bae6795aa5ac5285bf3e2b99b92d41` 返回 `ACCEPT`（0 阻断、0 建议、0 罕见项）。
  - B1–B4 全部通过，13 份英文随包文档实测合计 `15,665 / 17,000` 字符。
- **2026-12-12（版本说明书、发版提交与双侧更新 B6 闭环）**：
  - 已生成 `docs/manuals/1.1.0.html`（回执 `458ce3a8d2511ab114b298d8ba56e986e015d2735b286f2c2f83d8f58ae1c580`）并通过 B5 全文事实核对；获椰椰明确授权后切换 5 处正式文案、将 `plugins/gemini-advisor/plugin.json` 升为 `1.1.0`、更新 `ADR 0005` 随版发布状态，复跑 `agy plugin validate`（0 发现）、`test_shipped_wording.py`（47/47）、`test_context_budget.py`（13/13）与 HTML 校验全过后，按文件名精确暂存 81 项变更提交并推送至 `origin main`（`ab9ff55`）。
  - 随后在 WSL 与 Windows 两侧分别执行 `agy plugin install https://github.com/IpiggyI/gemini-advisor` 均升级为 `1.1.0`；实机核验双侧安装目录版本号为 `1.1.0`、匹配器收窄为 `^run_command$`、已删遥测脚本均不存在，双侧安装后 `advisor_doctor`（JSON-RPC `node` 与 `node.exe`）与 WSL 已装 `dispatch.mjs` 同步只读 `check`（回执 `3c9f936a5882749acf382590337dbf7ea3da1589987448a54aa66f0a832b0e93`）均成功，且 `~/.gemini-advisor/telemetry.jsonl` 零新增记录。
