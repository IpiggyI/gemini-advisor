# 02：彻底移除自动台账与会话归属注入链

Status: resolved

**前置阻塞：** 工单 01（统一路由契约与模型透传）

**依据：** [总规格书](../spec.md)（实施决策 2）、[ADR 0005](../../../docs/adr/0005-simplify-routing-review-triage-and-drop-telemetry.md)（决策 2）

**建设内容：** 完整卸除自动事件台账、手工打点工具与离线审计脚本，并同步清除仅服务于台账的会话归属注入与透传链路。停止向用户家目录自动写入任何台账事件（不删除用户家目录已有历史文件），将命令门禁收缩为仅拦截命令执行轮询而不再对 MCP 调用挂载参数覆写钩子，保持五个生命周期钩子原有的门禁逻辑、编辑门单消息首拒锁与降级放行行为完整可用。

## 验收标准

- [x] 两端自动遥测写入模块、手工打点脚本、离线审计脚本，以及对应的专属测试与夹具目录已彻底删除；用户家目录已有历史文件不被主动清理。
- [x] 五个生命周期钩子与共用运行器内核不再写入事件台账；编辑门继续读取宿主传入的 `conversationId` 维持每条用户消息首拒一次的排他锁。
- [x] MCP 四个工具的输入结构与处理逻辑不再包含隐藏的 `_injected_conv_id` 字段；命令门禁移除 MCP 注入处理与常量，钩子注册匹配器收窄为仅匹配命令执行工具，壳层快速路径同步移除 MCP 服务名筛选分支。
- [x] 单命令派发器与 Codex 运行器移除 `main_session_id` 相关 CLI 参数、规格白名单键与内部状态传递，不再为旧待办保留兼容读取分支。
- [x] 全部五个钩子的离线测试、MCP 与派发及运行器测试、Windows 原生钩子与生命周期测试均已清理旧台账与 MCP 注入断言并全量通过；验证零台账状态下轮询拦截、规划门、编辑门、回执门与开场卡片注入全部正常。
- [x] 发布验证清单已同步移除已删除的台账与打点测试命令。

## Comments

- **2026-12-12**：通过 Codex `scene=work`（初版回执 `8eeff3c60f5465bcebc4fa6f21da64b641ddff4e1217c699a43705e108d9daa6` 与单轮返工回执 `3b8703f14dbec3168edfe6eba08bf0914bb5c9f32080c28edd07bbdc1f82013b`，会话 `01a26bce-53ef-7563-8a64-05012b6c564e`）完成并核验：
  - 已删除 `telemetry.py`、`telemetry.mjs`、`flag.py`、`audit-telemetry.py` 及其 3 份专属测试与 `tests/fixtures/telemetry/`（保留真实用户 `$HOME` 历史文件）；5 个钩子、壳层快速筛选、`hooks.json`（收窄至 `^run_command$`）、`mcp-server.mjs`、`dispatch.mjs`、`run-codex.mjs`、`runner-common.mjs` 与 `docs/agents/plugin-release.md` 清单全部清理完毕；`edit-gate.py` 保留 `conversationId` 单消息首拒锁。
  - 核实测试：返工修复 `tests/test_receipt_gate.py` 第 13 项剥离继承 `PLUGIN_ROOT` 并在 `test_runner_contract.py` / `test_dispatch.py` / `test_mcp_server.py` 补充旧参数与旧键负向断言后，4 组验证全部退出码 `0`：`agy plugin validate plugins/gemini-advisor --strict --json`（`findings: []`）、`py_compile` + 脚本与 `.cjs` `node --check`、全部 5 个钩子测试（含 `test_session_start.py` `2/2` 与 `test_receipt_gate.py` `13/13`）、`test_runner_contract.py`（`28/28`）+ `test_dispatch.py`（`5/5`）+ `test_mcp_server.py`（`3/3`）。`rg` 确认钩子、脚本与发布文档零遗留。
- **2026-12-12（Windows 原生实测补录）**：通过 `node.exe` 在真实 Windows 运行时执行全部两套 `.cjs` 套件并全量通过：`test_runner_lifecycle_windows.cjs` 3/3 通过（2447ms / 1023ms / 2666ms），`test_hooks_windows.cjs` 6/6 通过。
