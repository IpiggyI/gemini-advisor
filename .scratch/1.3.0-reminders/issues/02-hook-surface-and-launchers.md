# 02 — 删除硬关口、精简共用模块并重建钩子入口与启动器

Status: resolved

Dependencies: 01

Files:
- `plugins/gemini-advisor/hooks.json`（改写）
- `plugins/gemini-advisor/hooks/run-hook.sh`（改写）
- `plugins/gemini-advisor/hooks/run-hook.cmd`（改写）
- `plugins/gemini-advisor/hooks/unit_rules.py`（精简改写）
- `plugins/gemini-advisor/hooks/plan-gate.py`（删除）
- `plugins/gemini-advisor/hooks/edit-gate.py`（删除）
- `plugins/gemini-advisor/hooks/command-gate.py`（删除）
- `plugins/gemini-advisor/hooks/receipt-gate.py`（删除）
- `plugins/gemini-advisor/hooks/gate_core.py`（删除）
- `plugins/gemini-advisor/hooks/gemini_adapter.py`（删除）
- `tests/test_hook_launcher.py`（新建）

## Objective

移除全部 `PreToolUse` 硬拦截钩子、无状态门禁核心与旧适配器，精简 `unit_rules.py` 作为三个新/留钩子的唯一轻量公共模块，并更新跨平台启动器与 `hooks.json`。

## Requirements

1. 删除 `plan-gate.py`、`edit-gate.py`、`command-gate.py`、`receipt-gate.py`、`gate_core.py`、`gemini_adapter.py`。
2. `hooks.json` 仅注册三个钩子，绝不包含任何 `PreToolUse` 条目：
   - `session-start`：`SessionStart` 调用 `session-start.py`
   - `judgment-reminder`：`PostInvocation` 调用 `judgment-reminder.py`
   - `receipt-reminder`：`Stop` 调用 `receipt-reminder.py`
3. 精简 `unit_rules.py`（零外部依赖，仅 Python 3 标准库），彻底移除对 `gate_core` 的动态 `__getattr__` 导入，保留并整理以下共享辅助函数：
   - `read_input()`、`emit(payload)`、`as_dict(value)`
   - `is_subagent(data)`（比较 stdin `conversationId != rootConversationId`）
   - `resolve_cwd(data)`、`collect_workspace_roots(data)`、`find_workspace_relpath(target_path, roots)`
   - `is_temp_path(target_path)`、`is_bare_temp_root(root_path)`
   - `is_coordination_relpath(path)`（`.scratch/`、`.memory/`、`.gemini-advisor/`、`.trellis/`、`.agent-discuss/`、`docs/adr/`、`docs/agents/` 及根 `CONTEXT.md`、`AGENTS.md`、`GEMINI.md`）
   - `is_external_running_marker(path)`（`^\.[a-z0-9-]+-advisor/running/[0-9a-f]{64}\.json$`）
   - `write_target(data, args, skip_temp=True)`（识别 `write_file`/`edit_file` 目标路径并过滤豁免项）
   - `load_transcript_rows(transcript_path)`（优先同目录 `transcript_full.jsonl`）
   - `extract_latest_judgment(rows)`（同时识别 `Unit:` 行与三/四列中英文分工表，忽略代码块围栏、引用块、用户输入与系统注入消息；返回 `(who, step_index, raw_line)` 或 `None`）
   - `claim_reminder_marker(session_id, kind, subject)`（在 `~/.gemini-advisor/reminded/` 下用独占创建生成 `<session>-<kind>-<sha256>`，已存在返回 `False`，写失败写 stderr 并返回 `False`）
4. `run-hook.sh` 与 `run-hook.cmd` 移除 `command-gate` 快筛分支、Windows 临时文件缓冲与 `GEMINI_ADVISOR_BUFFERED` 环境变量，白名单仅留 `session-start`、`judgment-reminder`、`receipt-reminder`；保留 UTF-8 与缺 Python 时的 fail-open 输出（`session-start` 与 `judgment-reminder` 输出 `{}`，`receipt-reminder` 输出 `{"decision":"allow"}`）和零退出码。
5. `tests/test_hook_launcher.py` 断言：`hooks.json` 无 `PreToolUse`、无旧钩子名；`run-hook.sh` 正常路由三项钩子、未知钩子与缺 Python 均以退出码 0 放行；不输出任何 `deny`。

## Verification

- `python3 tests/test_hook_launcher.py`
- `agy plugin validate plugins/gemini-advisor --strict --json`（待工单 03、04 脚本落盘后执行完整校验）

## Comments

- 2026-12-22：随 `.scratch/1.3.0-reminders/spec.md` 创建，等待批准。
- 2026-12-22：已由 Codex `work` 回执 `956e40f3c897` 完成，`python3 tests/test_hook_launcher.py` 3 项通过。
