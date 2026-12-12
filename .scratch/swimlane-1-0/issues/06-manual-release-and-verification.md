# 06 — 版本说明书 `1.0.0.html`、全局入口更新指引与全量验收发布

Status: resolved

依据：[ADR 0004](../../../docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md) 决策 10；发布流程：`docs/agents/plugin-release.md`。

## 目标

完成 `1.0.0` 发布前收尾：编写自包含双段中文 HTML 版本说明书 `docs/manuals/1.0.0.html`，产出仓外 WSL/Windows `~/.gemini/AGENTS.md` 可选一行更新指引，执行 `spec.md` 全部批次检查（WSL + Windows 双侧测试与校验），经椰椰明确授权后升版提交推送并重装更新双侧插件、完成实机冒烟。

## 文件范围

- 新增：
  - `docs/manuals/1.0.0.html`
- 修改：
  - `plugins/gemini-advisor/plugin.json`（仅将 `"version"` 升为 `"1.0.0"`）
  - `docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md`（若尚未转为 `accepted`，按椰椰审定更新状态与发布记录）
  - `.scratch/swimlane-1-0/spec.md`（更新 `## Batch checks` 实测结果）
- 仓外（需椰椰确认与授权）：
  - WSL 与 Windows 两侧 `~/.gemini/AGENTS.md`（可选增加一行入口说明，例如引导新会话配合判断卡使用 `gemini-advisor:orchestration` 与 `codex` MCP）

## 验收标准

1. `docs/manuals/1.0.0.html` 完整包含两部分：第一部分完整描述 `1.0.0` 架构、四阶段泳道、三种入口适配（单模型 / `Orchestrator` / `/swarm`）、Codex 四场景表、薄 MCP 工具与五钩子行为；第二部分逐条列明相对 `0.3.0` 的破坏性改造与迁移点；文件通过基础 HTML 结构检查且自包含无外链断链。
2. `spec.md` 中 `## Batch checks` 全部 5 项均已实际执行并记录为 `passed`（其中实机冒烟待授权安装后执行）。
3. 经椰椰当次明确授权后：
   - 按 `docs/agents/plugin-release.md` 分文件名精确 `git add`（禁用 `git add -A`），审核 `git diff --cached --stat` 后提交并推送到 `origin main`；
   - 在 WSL 与 Windows 两侧执行 `agy plugin install https://github.com/IpiggyI/gemini-advisor`（Windows 侧安装前确认无桌面进程锁文件），核实 `agy plugin list` / `agy.exe plugin list` 显示 `1.0.0` 且组件完整；
   - 在新会话完成实机冒烟并记录结果，随后将本工单与 `spec.md` 状态置为 `resolved`。

## 依赖

- 前置：[工单 02](02-runner-common-codex-dispatch-and-mcp.md)、[03](03-hooks-session-edit-plan-command-receipt.md)、[04](04-telemetry-flag-and-audit-script.md)、[05](05-skills-scenes-rules-zh-mirror-and-budget.md) 全部验收通过。

## Comments

- **2026-12-12 里程碑 4 发版与双端实机验收完成：**
  - 完成个人路径脱敏扫描（变更集零敏感泄露）并将 `docs/manuals/1.0.0.html` 按交互式双部结构升级至 `61,832` 字符（零外链、无未渲染反引号、两张交互 SVG 泳道图与结构校验通过）。
  - `plugins/gemini-advisor/plugin.json` 升版 `1.0.0` 并重跑 WSL 全量 16 套件（含 Live 审计 `0.087s`）与 Windows 暂存校验及生命周期 `3/3` / `cmd /c` 钩子 `1..6` 全部通过；精确暂存 94 个文件提交 `52cd4ec` 并推送至 `origin main`。
  - WSL 与 Windows 双侧经 `agy plugin install https://github.com/IpiggyI/gemini-advisor` 升级到位，两侧 `agy plugin list` 均报告 `gemini-advisor (enabled, 1.0.0)` 与 `1 skill, 1 rule, 1 MCP server, 5 hooks`；按椰椰拍板保留两侧 `~/.gemini/AGENTS.md` 不变。
  - **Batch Check 5 双端实机冒烟通过：**
    - WSL 隔离临时仓库三场实机新会话验证：`SessionStart` 注入、`edit_gate` 无 `Unit:` 硬拒一次并带 `Unit:` 放行、`advisor_doctor` 与同步 `advisor_review`（`13s` 返回 `ACCEPT` 并写入带 `main_session_id` 的 `runner_receipt`）、`Orchestrator` `plan_gate` + `approved_plan` 放行、原生 `/swarm` 只读子 worker 无干扰回收；WSL `~/.gemini-advisor/telemetry.jsonl` 录得 `11` 条 `1.0.0` 事件。
    - Windows 隔离临时仓库实机新会话验证：`SessionStart` 注入、`edit_gate` `unit_present` 放行、`command_gate` `mcp_inject` 与 `advisor_doctor`（`ok: true`、`plugin_version: 1.0.0`）；Windows 台账录得 `3` 条 `1.0.0` 事件。
