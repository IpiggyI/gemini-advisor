# 06 — 版本说明书 `1.0.0.html`、全局入口更新指引与全量验收发布

Status: ready-for-human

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
