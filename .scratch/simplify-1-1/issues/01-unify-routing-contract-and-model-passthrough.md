# 01：统一路由契约与模型透传

Status: resolved

**前置阻塞：** 无（可立即启动）

**依据：** [总规格书](../spec.md)（实施决策 1）、[ADR 0005](../../../docs/adr/0005-simplify-routing-review-triage-and-drop-telemetry.md)（决策 1）

**建设内容：** 从路由档案校验、单命令派发器、MCP 工具到 Codex 运行器全链路统一路由契约。移除运行器内硬编码的模型白名单、强度白名单、多代静态默认表以及未使用的路由包装别名。省略 `model` 或 `effort` 时分别独立补齐当前场景的默认拨盘；显式传入任何偏离场景默认拨盘的组合（含 `low`、升级强度、表外新型号或表外新强度）时，只需符合跨平台安全标识符格式并提供非空 `escalate_reason` 即可原样透传给 Codex CLI，不再被旧白名单拦死。三个入口输出一致的错误正文，并区分路由档案读取解析失败与用户输入校验失败。

## 验收标准

- [x] 省略 `model` 与 `effort`、或只传其一且与场景默认一致时，单命令派发、MCP 与直接运行器均使用场景默认拨盘且 `escalated` 为 `false`。
- [x] 显式传入 `model` 且省略 `effort` 时独立补齐场景默认强度；省略 `model` 且显式传入 `effort` 时独立补齐场景默认模型，不做反向猜测。
- [x] 任意偏离场景默认拨盘的组合（包括 `low`、`high`、`xhigh`、表外新型号、表外新强度）在附带非空 `escalate_reason` 时 `escalated` 为 `true` 并原样传给 Codex CLI；缺少或空白 `escalate_reason` 时在启动子进程前即被拒绝，且不产生临时差异文件。
- [x] 显式 `model` 仅接受安全标识符格式（`^[A-Za-z0-9][A-Za-z0-9._:/-]*$`），显式 `effort` 仅接受安全标识符格式（`^[A-Za-z0-9][A-Za-z0-9_-]*$`）；非法类型、空串、空白或含壳元字符的输入在启动子进程前被拒绝。
- [x] 运行器不再维护硬编码的模型白名单、强度白名单与多代默认表，且不再保留未使用的路由别名函数；当 Codex CLI 自身拒绝表外模型或强度时保持运行阶段失败，不做静默回退。
- [x] CLI、MCP 与直接运行器对同类路由错误返回一致正文；用户输入错误不再误带路由档案路径前缀，仅档案读取或解析失败时指出档案路径。
- [x] 跨入口离线进程边界测试（CLI、MCP、运行器）全部通过，并包含在旧白名单逻辑下必失败的表外型号与 `low` 强度透传用例。

## Comments

- **2026-12-12**：通过 Codex `scene=work`（回执 `b13537f8b3cb28fb2e980a31de34c4fcd8836b78d0926c7bb45023169e6fb75e`，会话 `01a26bc9-7a5a-7cc0-a997-1f59c2fc5cf1`）完成并核验差异：
  - `routing-profile.mjs` 统一独立补齐默认 `model`/`effort`、格式校验、非默认拨盘 `escalate_reason` 约束与 `loadRoutingProfile`，并移除 `resolveSceneDial`。
  - `run-codex.mjs` 移除 `VALID_MODELS`/`VALID_EFFORTS`/`DEFAULT_MODEL`/`DEFAULT_EFFORTS`，分离档案加载与输入校验错误，保留 CLI 失败不回退；`dispatch.mjs` 复用 `loadRoutingProfile` 与 `validateSceneSpec`。
  - 已验证：四份脚本 `node --check` 退出码 `0`；`python3 tests/test_runner_contract.py`（28/28）、`python3 tests/test_dispatch.py`（5/5）、`python3 tests/test_mcp_server.py`（3/3）全过；离线模拟 CLI 边界用例已确认默认/局部覆盖/表外新型号/表外新强度/`low` 透传、缺理由拒单无子进程且无残留临时差异文件；`rg` 确认旧静态符号已清零。
