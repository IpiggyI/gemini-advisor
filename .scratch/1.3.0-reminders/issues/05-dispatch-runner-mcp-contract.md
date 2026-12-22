# 05 — 三场景重构、删除门禁字段与三类拒绝收缩

Status: resolved

Dependencies: 01

Files:
- `plugins/gemini-advisor/scripts/routing-profile.mjs`（删除）
- `plugins/gemini-advisor/skills/orchestration/scenes/check.md`（删除）
- `docs/zh/skills/orchestration/scenes/check.md`（删除）
- `plugins/gemini-advisor/skills/orchestration/scenes/plan.md`（添加 frontmatter 与诊断兼容句）
- `plugins/gemini-advisor/skills/orchestration/scenes/work.md`（添加 frontmatter）
- `plugins/gemini-advisor/skills/orchestration/scenes/review.md`（添加 frontmatter）
- `plugins/gemini-advisor/scripts/runner-common.mjs`（更新）
- `plugins/gemini-advisor/scripts/dispatch.mjs`（更新）
- `plugins/gemini-advisor/scripts/run-codex.mjs`（更新）
- `plugins/gemini-advisor/scripts/mcp-server.mjs`（更新）
- `tests/test_routing_defaults.py`（新建）
- `tests/test_dispatch.py`（更新）
- `tests/test_runner_contract.py`（更新）
- `tests/test_runner_lifecycle.py`（更新）
- `tests/test_mcp_server.py`（更新）

## Objective

删除 `check` 场景、`routing-profile.mjs` 运行时核对、7 个遗留门禁/校验字段及 `escalated`，将派发入口、运行器与 MCP 收缩为三类拒绝加宽松规范化，确保默认值由场景文件提供且一致性由测试守住。

## Requirements

1. **三场景与 frontmatter**：
   - 删除 `scenes/check.md`（及中文孪生）和 `routing-profile.mjs`。请求 `check` 时明确报错并列出 `plan`、`work`、`review`。
   - `scenes/{plan,work,review}.md` 顶部使用 YAML frontmatter 声明 `scene`、`mode`（`report`/`implement`）、`default_dial: gpt-6.3-astra[medium]`、`escalation_dial: gpt-6.3-astra[high]`、`auto_diff`、`after`。`dispatch.mjs` 解析 frontmatter 时剥离头信息再拼入提示词。
   - `scenes/plan.md` 补充一句：诊断或事实核查任务可直接按所问问题给出 `file:line` 证据与根因分析，不必套用设计单元章节。
   - 新增 `tests/test_routing_defaults.py`：断言三场景模板 frontmatter 的 `default_dial` 与 `escalation_dial` 均与 `routing-profile.md` 表格一致，且 `run-codex.mjs` 的已知型号表覆盖表格中的全部 GPT 候选。
2. **删除 7 个旧字段与 `escalated`**：
   - 从 `dispatch.mjs` CLI/规格、`run-codex.mjs` `SPEC_KEYS`/回执、`mcp-server.mjs` schema 及错误提示中彻底删除：`plan_id`、`unit_names`、`review_sha256`、`review_files`、`review_frozen_at`、`allow_stale_reuse_reason`、`escalate_reason` 以及派生字段 `escalated`。
   - 收到上述旧字段时按未知键报错并附简明迁移说明；读取历史回执时宽容忽略旧字段。
3. **三类保留拒绝**：
   - 递归防护：检测环境变量 `GEMINI_ADVISOR_LANE_ACTIVE=1`，在 `dispatch.mjs`、`mcp-server.mjs`、`run-codex.mjs` 均拒绝且 `force` 不可绕过；启动 `codex` 子进程时注入 `GEMINI_ADVISOR_LANE_ACTIVE: "1"`。
   - 300 秒冷却期：保留现有冷却记录，CLI `--force` 与 MCP/规格 `force: true` 覆盖。
   - 不可读或无事可做输入：未知键/参数、重复标量/布尔参数、`--no-diff` 与 `--diff` 互斥、无效场景/模式、空目标、无效 `cwd`、不可读文件、`files` 越界、待验收文件冲突（`dispatch.mjs` 使用 `flag: "wx"` 独占创建，失败时仅清理本次创建的文件）。
4. **宽松规范化与警告送达**：
   - `files`/`verification` 传入单字符串时转为单元素数组；`interfaces`/`constraints` 传入字符串数组时按行拼接；数字/对象/空项仍报 `spec_invalid`。
   - `work` 允许省略或为空 `verification`。
   - `title` 规范化（合并换行、超 80 Unicode 码点截断加 `…`、空白回退派生标题或 slug），不再因格式拒绝。
   - 清单外 `model`/`effort`/`service_tier` 原样透传并给出警告；未知型号未传 `effort` 时不向 Codex CLI 传 `-c model_reasoning_effort`。在 Windows `shell: true` 分支下安全转义或校验控制字符，避免自由字符串引起命令注入或批处理截断。
   - 移除超窗续用拒绝与硬轮次上限；保留 `=== Round <n> ===` 轮次前缀标记（按回执中已完结轮次递增）。
   - `dispatch.mjs` 在 `prepareDispatch` 收集全部规范化与调整 `warnings`，异步模式随 JSON `warnings: [...]` 直接返回，同步模式写入 stderr。
5. **CLI 与 MCP 细节**：
   - `dispatch.mjs` 支持 `--help`（退出码 `0`，不写文件）；区分可重复参数（`--files`、`--verification`、`--images`）与单值参数；禁止重复标量与重复布尔标记；`--no-diff` 与 `--diff` 互斥。
   - `mcp-server.mjs` 的 `validateToolArguments` 支持联合类型（`string` 或 `string[]`），覆盖 `files`、`verification`、`interfaces`、`constraints`；移除 `service_tier` 固定枚举；允许 `advisor_review` 接收 `verification`；`advisor_doctor` 改为直接校验 `routing-profile.md` 可读性与三场景模板 frontmatter（不再导入 `routing-profile.mjs`）。
   - 保持 `receipt_version: 1`；删除无用的评审冻结哈希逻辑，但完整保留 `runner-common.mjs` 中 `expandScopedFiles` 的工作区越界、符号链接与目录循环检查。

## Verification

- `python3 tests/test_routing_defaults.py`
- `python3 tests/test_dispatch.py`
- `python3 tests/test_runner_contract.py`
- `python3 tests/test_runner_lifecycle.py`
- `python3 tests/test_mcp_server.py`

## Comments

- 2026-12-22：随 `.scratch/1.3.0-reminders/spec.md` 创建，等待批准。
- 2026-12-22：已由 Codex `work` 回执 `a016fdfde969` 完成；`test_routing_defaults.py`、`test_dispatch.py`、`test_runner_contract.py`、`test_mcp_server.py` 通过；`test_runner_lifecycle.py` 复跑通过（记录 `codex idle trap` 偶发 `AssertionError: sigint`，未放宽断言）。
