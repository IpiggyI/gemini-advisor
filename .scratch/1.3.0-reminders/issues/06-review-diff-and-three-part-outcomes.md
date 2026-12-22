# 06 — 整树评审差异回退、报告类禁跑验证命令与三项结果交回

Status: resolved

Dependencies: 05

Files:
- `plugins/gemini-advisor/scripts/runner-common.mjs`（更新）
- `plugins/gemini-advisor/scripts/dispatch.mjs`（更新）
- `plugins/gemini-advisor/scripts/run-codex.mjs`（更新）
- `plugins/gemini-advisor/scripts/wait-receipt.mjs`（更新）
- `plugins/gemini-advisor/scripts/mcp-server.mjs`（更新）
- `tests/test_dispatch.py`（补充用例）
- `tests/test_runner_contract.py`（补充与更新用例）
- `tests/test_mcp_server.py`（补充用例）

## Objective

修复两处真实传达缺陷并恢复无 `files` 评审能力：报告类场景收到 `verification` 时绝不执行且明示改法；运行状态、验证结果、评审判词三项分开返回；`review` 省略 `files` 时回退限定于 `cwd` 的原生 Git 整树差异（非 Git 目录优雅降级）。

## Requirements

1. **整树评审差异（限定 `cwd`）**：
   - 显式传入 `files` 时沿用逐文件差异逻辑（含已跟踪变更、删除、未跟踪文件、嵌套仓库与非 Git 文件，保留编码诊断）。
   - 省略 `files` 且未设 `no_diff` 时：
     - 位于 Git 工作树内：以 `git diff --no-optional-locks --no-ext-diff --no-textconv --no-color --binary <tree> -- .` 采集相对默认 `HEAD`（含无初始提交时退回空树对象）或显式 `--diff`/`base_ref` 的变更，并经 `git ls-files --others --exclude-standard -z -- .` 纳入 `cwd` 下未跟踪的非忽略文件（严禁用 `expandScopedFiles(["."])`）。
     - 明确区分空差异、无初始提交、无效基准与 Git 报错，不得把 Git 错误静默吞成空差异。
     - 位于 Git 工作树外：不拒绝，附上建议传入 `files` 的说明并照常只读执行。
   - 保留 `> 60 KiB` 临时差异附件机制及完成/失败/中断清理。
   - 目标文本已含 `diff --git` 且未显式指定基准时，沿用不重复附加规则。
2. **报告类绝不执行 `verification`**：
   - 在输入规范化与 `prepareDispatch` 阶段即检测报告类场景（`plan`、`review`）收到非空 `verification`：记录 `ignored_verification_count`（并清空实际待执行列表），发出明确提示（说明报告类不执行验证命令，应通过 `files`、`objective` 或 `constraints` 传入已有结果）。
   - `run-codex.mjs` 的 `renderPrompt` 在报告模式绝不输出 `# Verification` 待执行段，且 `runVerification(...)` 仅允许在 `mode === "implement"` 时调用。
   - 该说明同时出现在：`dispatch.mjs` 开始时 stderr（同步）、异步响应 JSON `warnings`、回执（可保留 `ignored_verification_count`）以及结束摘要的验证结果行。
   - `advisor_review` 不再静默剥离 `verification`，而是转发并走同一报告类提示路径。
3. **三项结果分开交回**：
   - 统一复用 `formatReceiptSummary` 覆盖：同步 CLI、`wait-receipt.mjs`、MCP `async: false` 完成与 `async: true` 查状态、`advisor_status` 单条查询与 `recent_receipts` 列表。
   - 分离三项语义：
     - `run_status`（或 `error_class` + `reason`）：运行完成、超时、中断、启动失败等；`complete` 与 `REJECT` 可同时成立。
     - `verification_summary`：明确携带 `status`（`passed` / `failed` / `none_unverified` / `not_run_report` / `not_run_aborted`）与简洁文本 `message`，无验证命令绝不显示 `all_passed: true`，`work` 无验证命令明示未经运行器验证，报告类收到验证命令明示几条未执行及改法。
     - `verdict`：仅报告类 `review` 尝试解析首行裁决词（`ACCEPT` / `ACCEPT-WITH-REWORK` / `REJECT`），无标准裁决词时取非空首行或 `null`，规划报告标题绝不误标为评审判词。
   - 同步 CLI 输出可读三行摘要（`run:`、`verification:`、报告类 `verdict:`）及 JSON，避免混说。
   - 放宽 `empty_report`：仅报告真正空白时才判 `empty_report`；非空 `review` 报告即使首行不是固定裁决词仍记 `complete`。
4. **验证用例**：
   - 哨兵副作用命令验证：`plan`、`review`（经 `dispatch.mjs`、`run-codex.mjs`、`advisor_dispatch`、`advisor_review`）均不得产生哨兵文件；`work` 对照组必须产生。
   - 整树差异用例：临时 Git 仓库覆盖暂存、未暂存、删除、重命名、未跟踪非忽略文件、空差异、无初始提交前、无效基准报错、子目录限定 `cwd`、中文及空格路径、非 Git 目录提示放行、`> 60 KiB` 临时文件清理。
   - 三项结果用例：运行完成但 `REJECT`、`verification_failed`、`work` 无验证命令、报告类收到验证命令、非空无裁决词 `review` 报告、`plan` 报告不误标 `verdict`、`recent_receipts` 字段一致。

## Verification

- `python3 tests/test_dispatch.py`
- `python3 tests/test_runner_contract.py`
- `python3 tests/test_mcp_server.py`

## Comments

- 2026-12-22：随 `.scratch/1.3.0-reminders/spec.md` 创建，等待批准。
- 2026-12-22：已由 Codex `work` 回执 `a016fdfde969` 完成（报告类禁跑验证命令、整树评审差异回退与三项独立结果均已通过 `test_dispatch.py`、`test_runner_contract.py`、`test_mcp_server.py` 验证）。
