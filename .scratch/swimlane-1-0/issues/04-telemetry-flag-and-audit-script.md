# 04 — 现场打点脚本 `flag.py` 与双侧复盘审计脚本 `audit-telemetry.py`

Status: resolved

依据：[ADR 0004](../../../docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md) 决策 9；参考：`fable-advisor` `scripts/audit-telemetry.py` 与 ADR 0041/0045。

## 目标

提供跨平台现场备注打点工具与高性能（支持 `--since` 预过滤防 WSL 跨盘超时）的 WSL + Windows 双侧台账复盘脚手架，用于验证 1.0.0 上线两周后的全部 8 条复盘条件。

## 文件范围

- 新增：
  - `plugins/gemini-advisor/scripts/flag.py`
  - `scripts/audit-telemetry.py`
  - `tests/test_telemetry.py`
  - `tests/test_flag.py`
  - `tests/test_audit_telemetry.py`
  - `tests/fixtures/telemetry/`（脱敏合成夹具：WSL/Windows 模拟家目录、台账与 AGY `transcript_full.jsonl`）

## 接口与契约

1. **`plugins/gemini-advisor/scripts/flag.py`：**
   - 用法：`python3 flag.py <note...>`（无参数时从 stdin 读入）；仅用 Python 标准库。
   - 读取 `../plugin.json` 版本号；读取 `ANTIGRAVITY_CONVERSATION_ID`（或 `--session-id`）作为 `main_session_id`；从 `~/.gemini-advisor/telemetry.jsonl` 反查同一会话最近一条 `runner_receipt` 的 `spec_hash` 作为 `last_spec_hash`。
   - 向 `~/.gemini-advisor/flags.jsonl` 追加 `v: 1` 记录（单行 UTF-8 ≤ `4096` 字节，超限截断 `note` 并写 `truncated: ["note"]`）。
2. **`scripts/audit-telemetry.py`：**
   - CLI 参数：`--home <dir>`（可重复，同时合并 WSL 与 Windows 家目录）、`--since <YYYY-MM-DD|ISO>`、`--redact`（对工作目录与具体项目路径稳定脱敏为 `<repo-N>`）、`--json`（可选结构化输出）。
   - **性能优化（防 WSL 跨盘 `/mnt/c` 扫历史超时）：** 先读取各家目录 `~/.gemini-advisor/telemetry.jsonl` 与 `flags.jsonl`（结合 `--since` 过滤出活跃 `session_id` 白名单），再按文件 `mtime >= since - 1 day` 缓冲与会话白名单预过滤 `<home>/.gemini/{antigravity-cli,antigravity,antigravity-ide}/brain/*/.system_generated/logs/transcript*.jsonl`，仅解析命中会话，避免逐行扫完所有历史文件。
   - 统计指标（对应 ADR 0004 复盘条件 1–8）：
     - `session_start` 分布（`injected` vs `skipped`）及交互会话数；
     - 交付物编辑会话数（结合 `PLANNER_RESPONSE.tool_calls` 里的 `write_file`/`edit_file` 与 `run_command` 改码抽检候选）；
     - 无合法 `Unit:` 行且非 `exit_plan_mode` 放行而发生的写入与 `edit_gate` 拦截/二次放行分布；
     - `plan_gate` 通过/拦截次数与 `Plan: complex` 核验次数；
     - `command_gate` 轮询拦截与 MCP 注入计数；
     - `receipt_gate` 拦截次数；
     - `runner_receipt` 按 `scene`、`escalated`、`error_class`、`verdict`（含中文/英文发现计数）的汇总与派发率（`codex` 派发会话 / 交付物编辑会话）；
     - 技能空载统计（读 `SKILL.md` 却零 `runner_receipt` 的会话）；
     - `/swarm` 使用与规划期误调用 `scene="work"` 疑似样本提示；
     - 现场打点 `flags.jsonl` 清单关联输出。

## 约束

- 仅使用 Python 3 标准库，严禁写死本机账户名或路径。
- `--redact` 模式下同一物理路径在单次报告中映射为稳定别名，绝不输出真实业务仓库路径或客户数据。

## 验收标准

- `python3 tests/test_telemetry.py` PASS（含 `telemetry.py` 与 `telemetry.mjs` 4,096 字节截断与跨语言一致格式校验）。
- `python3 tests/test_flag.py` PASS（参数/stdin 写入、关联 `last_spec_hash`、`note` 超长截断）。
- `python3 tests/test_audit_telemetry.py` PASS（合并多 `--home` 夹具、`--since` 过滤跳过过期旧文件、`--redact` 脱敏、全部指标统计正确）。
- 端到端在本地 `--home ~ --since 2026-11-16 --redact` 运行 < 5 秒完成且零异常。
- 完成后经 `codex` `review` 场景第 3 层跨厂商验收。

## 依赖

- 前置：[工单 02](02-runner-common-codex-dispatch-and-mcp.md)、[工单 03](03-hooks-session-edit-plan-command-receipt.md) 确立的台账事件格式。

## Comments

- **2026-12-12 里程碑 2 验证通过：**
  - 新增 `plugins/gemini-advisor/scripts/flag.py`、`scripts/audit-telemetry.py`、`tests/test_telemetry.py`、`tests/test_flag.py`、`tests/test_audit_telemetry.py` 与 `tests/fixtures/telemetry/`（脱敏 WSL/Windows 双家目录夹具）。
  - `python3 tests/test_telemetry.py`：PASS（Python `telemetry.py` 与 Node `telemetry.mjs` 跨语言格式、4,096 字节上限与 fail-open 校验通过）。
  - `python3 tests/test_flag.py`：PASS（参数/stdin 写入、关联 `last_spec_hash`、`note` 超长截断）。
  - `python3 tests/test_audit_telemetry.py`：PASS（多 `--home` 合并、`--since` mtime 预过滤、`--redact` 零真实路径泄露及全部 8 项指标核对）。
  - 实机性能基线：`python3 scripts/audit-telemetry.py --home ~ --since 2026-11-16 --redact` 耗时 `0.560s`（远低于 `5s` 要求）、退出码 `0`。
  - 备注：实机第 3 层 `codex` `review` 跨厂商验收随后续里程碑排期执行。
