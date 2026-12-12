# 03 — 五项生命周期钩子改造（`session-start`、`plan-gate`、`edit-gate`、`command-gate`、`receipt-gate`）

Status: resolved

依据：[ADR 0004](../../../docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md) 决策 1、7、9；实机基线：[工单 01](01-agy-hooks-and-mcp-probes.md)。

## 目标

1. 退役 `route-gate.py`（解除对原生 `/swarm` 的拦截，移除旧角色池路由测试），落地精简清晰的五项生命周期钩子：`SessionStart`（开场判断卡注入与清理）、`PreToolUse(exit_plan_mode)`（规划分工表与复杂方案核验）、`PreToolUse(write_file|edit_file)`（首次写入硬拒绝一次，且利用探针实测零同消息误拒）、`PreToolUse(call_mcp_tool|run_command)`（MCP 自动注入会话 ID + 拦截轮询循环）与 `Stop`（回执防漏验）。
2. 全部钩子通过共用模块写入 `~/.gemini-advisor/telemetry.jsonl`，支持 WSL 与 Windows 双侧运行并保证缺 Python 或输入异常时严格 fail-open。

## 文件范围

- 新增：
  - `plugins/gemini-advisor/hooks/telemetry.py`
  - `plugins/gemini-advisor/hooks/session-start.py`
  - `plugins/gemini-advisor/hooks/plan-gate.py`
  - `plugins/gemini-advisor/hooks/edit-gate.py`
  - `plugins/gemini-advisor/hooks/command-gate.py`
  - `tests/test_session_start.py`
  - `tests/test_plan_gate.py`
  - `tests/test_edit_gate.py`
  - `tests/test_command_gate.py`
- 修改：
  - `plugins/gemini-advisor/hooks/receipt-gate.py`
  - `plugins/gemini-advisor/hooks/run-hook.sh`
  - `plugins/gemini-advisor/hooks/run-hook.cmd`
  - `plugins/gemini-advisor/hooks.json`
  - `tests/test_receipt_gate.py`
  - `tests/test_hooks_windows.cjs`
- 删除：
  - `plugins/gemini-advisor/hooks/route-gate.py`
  - `tests/test_route_gate.py`
  - `tests/test_routing_profile_parity.py`

## 接口与契约

1. **`hooks/telemetry.py`（仅用 Python 标准库）：**
   - `append_event(event, fields)` 追加 `v: 1` JSONL 到 `Path.home() / ".gemini-advisor" / "telemetry.jsonl"`（`4096` 字节单行封顶，读取 `Path(__file__).resolve().parents[1] / "plugin.json"` 的 `version`）；外层独立 `try/except`，写失败最多 stderr 一行告警，绝不改变钩子返回值。
2. **`hooks/session-start.py`（`SessionStart`）：**
   - 子代理与跳过识别：
     - 当 stdin `conversationId` 与 `rootConversationId` 均为非空字符串且 `conversationId != rootConversationId` 时，或环境变量 `GEMINI_ADVISOR_SKIP_CARD=1` 时，写 `session_start` 台账（`card: "skipped"`）并输出 `{}`（不注入判断卡，但仍可安全执行过期清理或按主会话控制）。
   - 判断卡注入：读取 `<plugin_root>/skills/orchestration/delegation-card.md`，将 `{plugin_root}` 替换为插件根目录绝对路径，返回 `{"injectSteps": [{"systemMessage": {"systemMessage": card_text}}]}`；写 `session_start` 台账（`card: "injected"`）。
   - 7 天过期清理：遍历 `cwd/.gemini-advisor/{receipts,running,state}/`，使用 `lstat` 跳过符号链接与 Windows junction，删除 `mtime` 早于 7 天的文件，但保护与 `pending/*.json` SHA-256 匹配的回执与 `verification-*.log`。
   - 读不到判断卡或 stdin 非法时严格 fail-open（输出 `{}`）。
3. **`hooks/plan-gate.py`（`PreToolUse`，matcher `exit_plan_mode`）：**
   - 豁免子代理（`conversationId != rootConversationId`），放行输出 `{"decision": "allow"}`。
   - 解析 `toolCall.args.plan`：须含至少一行合法 `Unit:` 行，匹配：
     `^\s*Unit:\s+\S+.*?\swho=(self|research|swarm|codex)(?:\s+scene=(plan|check|work|review))?\s+basis=\S.*$`
     且当 `who=codex` 时必须提供合法 `scene=`（`plan|check|work|review`），否则返回 `{"decision": "deny", "reason": "gemini-advisor plan gate: ..."}` 并附一行可直接套用的示例。
   - 复杂方案核验：若 `plan` 含 `Plan: complex`（独立一行或标记），同时校验包含四栏合并标题（如一致结论、采纳增量、代码核验排除项、待拍板分歧或对应约定标记）以及 `Codex: <64位hex>`（且 `<cwd>/.gemini-advisor/receipts/<hash>.json` 存在且 `scene == "plan"`、`error_class == "complete"`）。
   - 写入 `plan_gate` 台账（`session_id`、`decision`、`reason_code`、`has_unit`、`is_complex`）；异常严格 fail-open。
4. **`hooks/edit-gate.py`（`PreToolUse`，matcher `write_file|edit_file`）：**
   - 豁免清单：
     - 子代理（`conversationId != rootConversationId`）；
     - 无 `cwd` / 目标路径为空 / 目标路径在 `workspacePaths` 与 `cwd` 之外；
     - 系统临时目录（`/tmp/*`、`*/Temp/*`、`/var/tmp/*`）；
     - 仓库协调件与状态目录（相对工作区根归一化为 POSIX 路径后匹配：`.scratch/**`、`.memory/**`、`.gemini-advisor/**`、`.trellis/**`、`docs/adr/**`、`docs/agents/**`、以及根级 `CONTEXT.md`、`AGENTS.md`、`GEMINI.md`）。Windows 路径使用 `os.path.normcase` + 盘符统一比较，且 `realpath` 解析防路径穿越误判。
   - `transcriptPath` 解析：若为 `transcript.jsonl` 且同目录存在 `transcript_full.jsonl`，优先读 `transcript_full.jsonl`（探针 1 已实测 hook stdin 通常直接给 `transcript_full.jsonl`）。缺失或解析失败严格 fail-open。
   - 最新用户边界：逆向扫描找到最近一条 `type == "USER_INPUT"` 且 `source == "USER_EXPLICIT"` 的记录（记 `last_user_step_idx`）。
   - 放行条件（工单 01 探针 2a & 3a 已实测确认均已先于 `PreToolUse` 落盘）：边界之后存在任一即放行：
     1. 已完成放行的 `exit_plan_mode`：存在 `PLANNER_RESPONSE` 其 `tool_calls` 含 `exit_plan_mode`（其 `args.plan` 含合法 `Unit:` 行），且其后存在对应的 `GENERIC`（`status == "DONE"`，含 `"Plan mode is off."`）或 `SYSTEM_MESSAGE`（含 `"Plan mode is off"`）；或
     2. 任意 `PLANNER_RESPONSE.content` 中按行匹配到合法编程阶段 `Unit:` 行：`who=self` 且 `basis=` 不属于只读意图词（`只读`、`不改动`、`排查`、`诊断`、`澄清`、`探查`、`readonly`、`read-only`、`investigate`、`diagnose`）。
   - 每条用户消息硬拒一次（deny-once）：均不满足时，以 `<cwd>/.gemini-advisor/state/edit-deny-<sha256(conv_id + ':' + last_user_step_idx)>.lock`（若无合法工作区则退回系统临时目录下稳定子目录）做 `os.open(..., os.O_CREAT | os.O_EXCL | os.O_WRONLY)`：
     - 新建成功 → 返回 `{"decision": "deny", "reason": "gemini-advisor edit gate: ..."}`（`reason_code` 区分 `missing_unit`、`readonly_unit`、`non_self_unit`），明确提示小改先输出 `Unit: <名称> who=self basis=<依据>`，新功能或跨两模块+ 先发方案待拍板；写 `edit_gate` 台账（`decision: "deny"`, `reason_code`, `tool_name`）。
     - 文件已存在（`FileExistsError`） → 放行并写 `edit_gate` 台账（`decision: "allow_after_deny"`, `tool_name`），避免同一消息死循环。
5. **`hooks/command-gate.py`（`PreToolUse`，matcher `call_mcp_tool` 与 `run_command`）：**
   - `call_mcp_tool`：仅当 `toolCall.args.ServerName == "gemini-advisor_codex"` 且 `ToolName` 在 `("advisor_dispatch", "advisor_review", "advisor_status", "advisor_doctor")` 时：
     - 读取 `Arguments`（支持 `dict` 或 JSON 字符串），浅拷贝并设置 `_injected_conv_id = data.get("conversationId")`，返回 `{"decision": "allow", "overwrite": {"Arguments": updated}}`（工单 01 探针 3b 已验证此形式）；否则返回 `{"decision": "allow"}`。
   - `run_command`：用 `shlex.split`（失败则容错拆分）提取命令词，仅当实际命令链里存在 `node` 调用 `run-codex.mjs` / `dispatch.mjs` / `wait-receipt.mjs`，**且**同一命令行中同时出现独立命令词 `sleep`、`while`、`until` 或 `pgrep` 时（排除引号文本、`grep`/`rg` 搜索文本），返回 `{"decision": "deny", "reason": "gemini-advisor command gate: ..."}` 指示改用 `--async` + `wait-receipt.mjs`（`WaitMsBeforeAsync: 500`）后台等待，并写 `command_gate` 台账。
6. **`hooks/receipt-gate.py`（`Stop`）：**
   - 保持对 `.gemini-advisor/pending/*.json`、`running/*.json`（`180s` 活性）和 `receipts/*.json` 检查；将阻塞文案里的 `<plugin-root>` 替换为 `PLUGIN_ROOT`（或模块上级目录），并提示用 `dispatch.mjs` / `run-codex.mjs` 或 `wait-receipt.mjs` 等待完成；当存在 pending 契约时记录 `receipt_gate` 台账。
7. **`run-hook.sh` / `run-hook.cmd` 与 `hooks.json`：**
   - 包装脚本支持路由 `session-start`、`plan-gate`、`edit-gate`、`command-gate`、`receipt-gate`；对 `command-gate` 可按标准输入关键字（`gemini-advisor_codex`、`run-codex.mjs`、`dispatch.mjs`、`wait-receipt.mjs`）在壳层短路直接放行，避免每次普通 `run_command` 或其他 MCP 调用拉起 Python。
   - `hooks.json` 置于 `plugins/gemini-advisor/hooks.json`。

## 约束

- 全部钩子输入/输出严格遵循 AGY camelCase JSON 契约，stdout 只输出一行合法 JSON（`allow` / `deny` / `continue` / `injectSteps` / `{}`）。
- 全部钩子绝不读取或向日志/台账写入环境机密值或源码原文片段。
- 必须确保常规原生 `/swarm`（与 `post_message`）完全不被拦截。

## 验收标准

- `python3 tests/test_session_start.py` PASS（父会话注入、展开 `{plugin_root}`、`conversationId != rootConversationId` 子代理跳过、`GEMINI_ADVISOR_SKIP_CARD=1` 跳过、7 天清理与 symlink 保护）。
- `python3 tests/test_plan_gate.py` PASS（缺 `Unit:` 拒、缺 `scene=` 拒、`Plan: complex` 缺四栏或缺 `complete` 回执拒、合规放行、子代理豁免）。
- `python3 tests/test_edit_gate.py` PASS（协调件豁免、子代理豁免、工作区外豁免、同消息 `PLANNER_RESPONSE.content` 含编程 `Unit:` 直接一次放行、只读 `Unit:` 拒、无 `Unit:` 拒一次后二次放行、`exit_plan_mode` 完成后放行、台账记录正确）。
- `python3 tests/test_command_gate.py` PASS（`call_mcp_tool` 仅针对本插件 MCP 工具覆写 `Arguments._injected_conv_id`，放行其他 MCP；拦截 `node ... run-codex.mjs & sleep`，放行 `grep run-codex.mjs | while read`）。
- `python3 tests/test_receipt_gate.py` PASS（含 `<plugin-root>` 展开与 `receipt_gate` 台账验证）。
- `node tests/test_hooks_windows.cjs` 在 Windows 原生 Node/Python 通过（测试 `run-hook.cmd` 快速短路与 5 钩子调用）。
- `agy plugin validate plugins/gemini-advisor --strict --json` 通过（可在工单 05 补齐文档后一并全量通过，或本工单自测临时引用存在时通过）。
- 完成后由 `codex` `review` 场景（`gpt-6.3-astra[high]` 或 `gpt-6.3-astra[xhigh]`）执行第 3 层跨厂商验收。

## 依赖

- 前置：[工单 01](01-agy-hooks-and-mcp-probes.md)、[工单 02](02-runner-common-codex-dispatch-and-mcp.md)。

## Comments

- **2026-12-12 里程碑 2 验证通过：**
  - 已删除退役文件 `plugins/gemini-advisor/hooks/route-gate.py`、`tests/test_route_gate.py` 与 `tests/test_routing_profile_parity.py`。
  - 新增 `plugins/gemini-advisor/hooks/{telemetry.py,unit_rules.py,session-start.py,plan-gate.py,edit-gate.py,command-gate.py}`，升级 `receipt-gate.py`、`run-hook.sh`（POSIX 内建读入零 fork 快速短路）、`run-hook.cmd` 与 `hooks.json`（5 个钩子全部注册）。
  - `python3 tests/test_session_start.py`：`2/2 passed, 0 failed`。
  - `python3 tests/test_plan_gate.py`：PASS。
  - `python3 tests/test_edit_gate.py`：PASS。
  - `python3 tests/test_command_gate.py`：PASS。
  - `python3 tests/test_receipt_gate.py`：`13/13 passed, 0 failed`。
  - Windows 原生 `node.exe` 运行 `tests/test_hooks_windows.cjs`（经 `%TEMP%` 暂存目录）：`PASS 1`..`PASS 6` 全过（`cmd.exe /c` 五钩子注入/拒放/编码与缺 Python fail-open），暂存目录已清理。
  - `agy plugin validate plugins/gemini-advisor --strict --json`：退出码 `0`，`"hooks": 5`、`"mcpServers": 1`、`"findings": []`。
  - `python3 tests/test_shipped_wording.py`：全部新增与修改钩子、脚本文件 PASS（仅工单 05 待改的 `SKILL.md:97` 仍待迁移）；真实 `$HOME/.gemini-advisor` 未被写入。
  - 备注：实机第 3 层 `codex` `review` 跨厂商验收随后续里程碑排期执行。
