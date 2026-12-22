# 04 — 实现收尾一次性回执提醒与 30 天清理

Status: resolved

Dependencies: 02

Files:
- `plugins/gemini-advisor/hooks/receipt-reminder.py`（新建）
- `plugins/gemini-advisor/hooks/session-start.py`（更新）
- `tests/test_receipt_reminder.py`（新建）
- `tests/test_session_start.py`（更新）

## Objective

基于 Antigravity `Stop` 协议实现一次性待验收规格提醒（彻底移除审批义务、子代理审查日志校验与两轮上限硬停），并将工作区状态与主目录提醒标记保留期统一延长为 30 天且互不阻塞清理。

## Requirements

### `receipt-reminder.py`（`Stop`）

1. 当 `continuationActive` 为 `True`、存在非 `NO_TOOL_CALL` 的 `terminationReason`、输入无效或为子代理时，直接返回 `{"decision": "allow"}`。
2. 目录发现：收集 `cwd`、`workspacePaths` 以及父轨迹中可识别到的 `dispatch.mjs` / MCP 派发记录里的 `cwd`（去重归一化），扫描各目录下 `.gemini-advisor/pending/*.json`。
3. 状态判断（与审批、评审、`REJECT` 无关）：
   - 计算待验收规格原始字节 SHA-256。
   - 若对应 `receipts/<hash>.json` 存在且 `error_class == "complete"`，跳过。
   - 若对应 `running/<hash>.json` 存在且修改时间距今 `< 180` 秒（与 `MARKER_STALE_MS` 同步），跳过。
   - 否则标记待提醒状态为 `"no_receipt"`（无回执或回执不可读）或对应非 `complete` 的 `error_class`（如 `timeout`、`verification_failed`、`cooldown` 等）。
4. 标记去重与合并提醒：
   - 以 `(norm_dir, spec_hash, state)` 为对象调用 `claim_reminder_marker(session_id, "receipt", subject)` 独占创建标记；同一规格失败状态改变时允许再次提醒一次。
   - 将本轮新命中的规格合并为一条 `{"decision": "continue", "reason": "<text>"}`，文案以 `gemini-advisor receipt reminder:` 开头，逐项列出规格名、状态与可直接运行的 `node "<plugin_root>/scripts/run-codex.mjs" --spec ... --cwd ...` 命令（冷却类提示 `--force`）；说明放弃或改派时删除本次规格并告知用户，以及**非本会话排出的规格勿删勿重跑**。
   - 无新命中规格或标记写入失败时返回 `{"decision": "allow"}`。退出码恒为 `0`。

### `session-start.py`（`SessionStart`）

1. `RETENTION_SEC` 由 `7 * 86400` 改为 `30 * 86400`。
2. 分别独立执行两处清理，工作区不存在 `.gemini-advisor/` 时不得跳过用户主目录清理：
   - 工作区 `<cwd>/.gemini-advisor/{receipts,running}/` 中超过 30 天的文件（保留仍被 `pending/` 引用的回执与验证日志，维持 `lstat` 与重解析点保护）。
   - 用户主目录 `~/.gemini-advisor/reminded/` 中超过 30 天的常规标记文件（维持 `lstat` 与重解析点保护）。
3. 保留子代理豁免、`GEMINI_ADVISOR_SKIP_CARD=1` 与判断卡 `{plugin_root}` 展开注入。

### 测试

- `tests/test_receipt_reminder.py`：覆盖无待办放行、`complete` 放行、新鲜运行标记放行、过期运行标记提醒、无回执提醒一次后第二次放行、失败类别变化重提一次、`continuationActive=true` 放行、非 `NO_TOOL_CALL` 放行、子代理放行、不同工作区同摘要分别提醒、轨迹派发目录发现、并发双进程仅提醒一次、存在 `REJECT` 或未审改动但无未完待办时直接放行、标记不可写降级。
- `tests/test_session_start.py`：更新为 29 天保留与 31 天清理边界断言，新增工作区无 `.gemini-advisor/` 时仍独立清理 `~/.gemini-advisor/reminded/` 的用例，并移除对 `gate_core.py`/`gemini_adapter.py` 的复制依赖。

## Verification

- `python3 tests/test_receipt_reminder.py`
- `python3 tests/test_session_start.py`

## Comments

- 2026-12-22：随 `.scratch/1.3.0-reminders/spec.md` 创建，等待批准。
- 2026-12-22：已由 Codex `work` 回执 `956e40f3c897` 完成，`python3 tests/test_receipt_reminder.py` 6 项通过，`python3 tests/test_session_start.py` 3/3 通过。
