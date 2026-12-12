# 02 — 共用内核 `runner-common.mjs`、Codex 四场景路由、`dispatch.mjs`、`wait-receipt.mjs` 与薄 MCP 服务端

Status: resolved

依据：[ADR 0004](../../../docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md) 决策 4、5、6、9；实机基线：[工单 01](01-agy-hooks-and-mcp-probes.md)。

## 目标

1. 抽离并加固车道无关的共用运行器内核 `runner-common.mjs` 与家目录台账写入器 `telemetry.mjs`。
2. 将 `routing-profile.mjs` 与 `routing-profile.md`（及中文孪生）从 3×3 角色池重构为 Codex 四场景两级表（`## Codex scenes`），并让 `run-codex.mjs` 支持四场景、`escalate_reason`、`images` 透传 `-i`、1 小时续用窗口检查、`reason`/`next_action`、中文分组标题发现计数修复与长摘要截断。
3. 新增单命令统一派发入口 `dispatch.mjs`（含 `--async` 后台模式）、零轮询等待器 `wait-receipt.mjs`、以及零依赖薄本地 stdio MCP 服务 `mcp-server.mjs` + `mcp_config.json`。

## 文件范围

- 新增：
  - `plugins/gemini-advisor/scripts/runner-common.mjs`
  - `plugins/gemini-advisor/scripts/telemetry.mjs`
  - `plugins/gemini-advisor/scripts/dispatch.mjs`
  - `plugins/gemini-advisor/scripts/wait-receipt.mjs`
  - `plugins/gemini-advisor/scripts/mcp-server.mjs`
  - `plugins/gemini-advisor/mcp_config.json`
  - `tests/test_dispatch.py`
  - `tests/test_mcp_server.py`
- 修改：
  - `plugins/gemini-advisor/scripts/routing-profile.mjs`
  - `plugins/gemini-advisor/scripts/run-codex.mjs`
  - `plugins/gemini-advisor/skills/orchestration/routing-profile.md`（`## Codex scenes` 与 `Session reuse windows`）
  - `docs/zh/skills/orchestration/routing-profile.md`（同步中文孪生，确保档案测试自第一天起即在真实档案上通过）
  - `tests/test_runner_contract.py`、`tests/test_runner_lifecycle.py`、`tests/test_runner_lifecycle_windows.cjs`

## 接口与契约

1. **`telemetry.mjs`（ESM，零外部依赖）：**
   - 导出 `appendEvent(event, fields)`，向 `path.join(homedir(), ".gemini-advisor", "telemetry.jsonl")` 追加 `v: 1` JSONL，单行 UTF-8 上限 `4096` 字节（超限依次截断 `LIST_FIELDS`、`reason`、`note`、其余长字符串并记录 `truncated`）。
   - `pluginVersion()` 读取 `../plugin.json`（注意相对路径，本插件无 `.claude-plugin/` 目录）；`main_session_id` 默认取传入字段，其次取 `process.env.ANTIGRAVITY_CONVERSATION_ID ?? null`。
   - 调用方包装异常，任何台账写失败最多 stderr 一行告警，绝不改变运行器退出码或回执。
2. **`runner-common.mjs`（车道无关基础能力，可从 `fable-advisor/plugin/scripts/runner-common.mjs` 移植并适配 `.gemini-advisor` 路径）：**
   - 导出 `PROCESS_GRACE_MS = 2_000`、`INTERRUPT_GRACE_MS = 5_000`、`MARKER_STALE_MS = 180_000`、`COOLDOWN_MS = 300_000`、`validateTitle`、`hashSpec`、`createDeadlineTimer`、`monitorProcess`、`captureProcess`、`killProcessTree`、`parseChangedFiles`、`collectChangedFiles`、`runVerification`、`recordReceipt`、`latestLaneActivity`、`acquireRunningMarker`、`readCooldown` / `recordCooldown`（存于 `~/.gemini-advisor/cooldown.json`）、以及：
     - **长提示词防截断：** Windows 提示词 `> 20_000` 字节（POSIX `> 100_000` 字节）或经 `.cmd`/`.bat` 启动且含 `[\r\n&|<>^%]` 时写临时 UTF-8 文件并传短引导句，结束后 `finally` 清理。
     - **审查自动附 diff（含新建未跟踪文件）：** 当 `review` 场景未自带 diff 时导出 `git diff HEAD` 与未跟踪文件内容 diff，总长 `≤ 60 KB` 内联进提示词，超出写临时 `.diff` 文件并在结束清理。
     - **Markdown 安全截断工具 `truncateMarkdown(text, maxChars = 8000)`：** 保护代码块围栏、表格与 UTF-16 代理对边界，供 `run-codex.mjs`、`wait-receipt.mjs` 与 `mcp-server.mjs` 共用。
3. **`routing-profile.mjs` & `routing-profile.md`（`## Codex scenes`）：**
   - 声明日期 `2026-12-12`，锚定 `gpt-6.3-astra`、`gemini-4-hydrogen`。
   - 表头：`| Scene | Mode | Default | Escalation |`，固定四行：`plan`（`report`）、`check`（`report`）、`work`（`implement`）、`review`（`report`），默认均为 `gpt-6.3-astra[medium]`、升级均为 `gpt-6.3-astra[high*, xhigh]`，任何情况不使用 `low` 档。
   - 导出 `parseRoutingProfile(markdown)`（返回 `{ scenes, codexReuseWindowMs }`）、`parseCodexReuseWindow(markdown)`、`resolveSceneDial(scene, model, effort, escalateReason, profile)` 与 `validateSceneSpec(spec, profile)`：
     - 若省略 `model`/`effort`，取该场景 `Default` 首位候选及其 `*`（或唯一/首列）默认强度；
     - 若显式指定的 `(model, effort)` 在该场景 `Default` 拨盘集合内，合法；
     - 若落在 `Escalation` 拨盘集合内，必须携带非空字符串 `escalate_reason`，否则返回 `valid: false` 并指明默认拨盘或要求补 `escalate_reason`；
     - 若同时不在 `Default` 与 `Escalation` 内，拒为 `spec_invalid` 并列出该场景合法拨盘。
4. **`run-codex.mjs` 升级：**
   - 支持 CLI 参数：`--spec <path>`、`--cwd <dir>`、`--force`（跳过冷却期检查）、`--main-session-id <id>`（覆盖环境变量 `ANTIGRAVITY_CONVERSATION_ID`）。
   - 支持规格键：`scene`（`plan|check|work|review`，校验 `mode` 与之一致）、`escalate_reason`、`allow_stale_reuse_reason`、`images`（字符串数组，校验文件存在且非目录，以 `-i <abs_path>` 传给 `codex exec` / `exec resume`；注意若同时存在老格式规格无 `scene` 仅当测试显式使用新规格，保持严格 fail-loud）、`main_session_id`、以及既有 `objective`、`files`、`interfaces`、`constraints`、`verification`、`model`、`effort`、`service_tier`、`profile`、`timeout_sec`、`idle_timeout_sec`、`resume_session_id`、`title`、`mode`。
   - 静态模型白名单设 `DEFAULT_MODEL = "gpt-6.3-astra"`（`gpt-6.3-astra` 默认 `medium`），并保留 `gpt-6.2-astra`、`gpt-6.2-sol`、`gpt-6-astra`、`gpt-6.1-sol` 兼容（旧代仅白名单兼容，仍需落在当前档案场景格内或判 `spec_invalid`）；`VALID_EFFORTS` 保持 `low | medium | high | xhigh | max` 五档（暂不纳入 `ultra` 与 `persistent`）。
   - 续用窗口校验：携带 `resume_session_id` 时在 `<cwd>/.gemini-advisor/receipts/*.json` 查找对应 `codex_session_id` 最新 `lane_finished_at`，找不到或距今超出 `1 hour` 且缺少非空 `allow_stale_reuse_reason` 时判 `spec_invalid` 并写出两种改法。
   - 回执补充字段：`scene`、`escalated`（bool）、`reason`（`complete` 时为 `null`）、`next_action`（含未观察到子进程退出时的进程 PID 清理警示与 `idle_timeout` 时实测 `max_idle_ms`）、`verdict`、`blocking_count`、`suggestion_count`（兼容英文行首标记及中文分组标题 `**阻断（blocking）**` / `**建议（suggestion）**` 下属条目，不重复计数）；写入 `runner_receipt` 台账。
   - `codex` 进程环境继承完整当前环境（不剥离变量，避免 Windows `env_key` 认证中断），只在回执、stdout 与台账中禁止出现环境变量值。
5. **`dispatch.mjs`：**
   - 位置：`<plugin-root>/scripts/dispatch.mjs`。
   - 读取 `skills/orchestration/scenes/<scene>.md`（未传入 `objective` 时拒；支持 `--objective-file`；`review` 场景可由 `--diff <ref>` 自动收集差异；可传 `--images` 多次或逗号分隔）。
   - 校验场景与拨盘后生成 `.gemini-advisor/pending/<slug>.json`，按需写入 `main_session_id`。
   - 同步模式（默认）：运行 `run-codex.mjs` 并打印精简结果（report 超 8,000 字符安全截断并附回执路径）加 `[Next] ...` 后置核验指引。
   - `--async` 模式：使用 `detached: true` + `stdio: "ignore"` 启动 `run-codex.mjs` 并 `unref()`，等待最多 3 秒直至运行标记文件（或极快结束的回执）出现，然后向 stdout 输出 JSON：`{ ok: true, mode: "async", spec_hash, pending_path, running_marker, receipt_path, await_command }` 后退出 `0`。
6. **`wait-receipt.mjs`：**
   - 用法：`node "<plugin-root>/scripts/wait-receipt.mjs" --spec-hash <hash> --cwd <repo> [--timeout-sec <sec>]`。
   - 每 1 秒轮询磁盘 `<cwd>/.gemini-advisor/receipts/<hash>.json` 与 `<cwd>/.gemini-advisor/running/<hash>.json`（无网络、无模型轮询），每 60 秒向 stderr 输出 `[wait-receipt] running <elapsed>s; phase=<phase>; events=<n>`。
   - 取得回执：删除无用锁后向 stdout 输出精简 JSON（`spec_hash`、`error_class`、`codex_session_id`、`model_used`、`effort`、`scene`、`verdict`、`changed_files`、`verification_summary`、`report_excerpt`、`truncated`、`receipt_path`、`next_action`）并退出 `0`（具体成功与否看 `error_class`）。
   - 缺失或异常退出 `1`；运行标记 `mtime` 超 `180s` 未刷新且无回执（失活）退出 `2`。
7. **`mcp_config.json` & `mcp-server.mjs`：**
   - `mcp_config.json`：`"mcpServers": { "codex": { "command": "node", "args": ["${PLUGIN_ROOT}/scripts/mcp-server.mjs"] } }`。
   - `mcp-server.mjs` 实现 JSON-RPC 2.0 stdio（`initialize`、`notifications/initialized`、`tools/list`、`tools/call`），暴露 4 个工具：`advisor_dispatch`、`advisor_review`、`advisor_status`、`advisor_doctor`。
   - 所有 4 个工具的 `inputSchema` 允许可选 `_injected_conv_id`（`string`），调用内部逻辑时将其作为 `main_session_id` 传递（优先于环境变量）。
   - `advisor_dispatch` / `advisor_review`：默认 `async: true` 调 `dispatch.mjs --async` 语义秒返 `await_command`；当传入 `async: false` 时最多同步等待 `50_000 ms`，超时仍未结束则返回 `status: "running_in_background"` 与 `await_command`（不杀子进程）。
   - `advisor_status` 与 `advisor_doctor` 标记 `annotations: { readOnlyHint: true }`；`advisor_review` 亦标记 `annotations: { readOnlyHint: true }`。`advisor_doctor` 只检查二进制存在/版本（`node`、`codex --version`、`git --version`、`python3`/`py`）与档案解析，绝不运行 `codex exec` 探活、绝不返回环境变量值。

## 约束

- 零 npm 依赖（仅使用 Node.js 20+ 内置模块）。
- 不得把 `fable-advisor` 字样、`.fable-advisor` 或 `.claude-plugin` 路径带入本仓。
- `tests/test_runner_contract.py` 与 `tests/test_runner_lifecycle_windows.cjs` 若有搭建临时插件目录复制运行器的辅助函数，须同步复制 `runner-common.mjs`、`telemetry.mjs` 与 `plugin.json`。
- `mcp-server.mjs` 启动后在 stdin 关闭时必须干净退出，不留孤儿定时器。

## 验收标准

- `python3 tests/test_runner_contract.py` 全部 PASS（含旧接口兼容修正与新场景/图像/中文计数/`reason`/`next_action`/续用校验用例）。
- `python3 tests/test_runner_lifecycle.py` 全部 PASS。
- `python3 tests/test_dispatch.py` 全部 PASS（覆盖同步、异步 `--async` + `wait-receipt.mjs` 完整生命周期与失活退出码 `2`）。
- `python3 tests/test_mcp_server.py` 全部 PASS（stdio JSON-RPC 往返测试 `initialize`、`tools/list`、4 个工具调用、`_injected_conv_id` 传递、`async: false` 超时降级为 `running_in_background`、`advisor_doctor` 只读且无变量值泄露）。
- `agy plugin validate plugins/gemini-advisor --strict --json` 退出码 `0`（仅当尚未补全工单 03/05 文件时单独验证 `mcp_config.json` 在临时插件目录或合入后验证全包）。
- Windows 原生测试 `node tests/test_runner_lifecycle_windows.cjs` 通过。
- 完成后由 `codex` `review` 场景（`gpt-6.3-astra[high]` 或 `gpt-6.3-astra[xhigh]`，高危核心代码）执行第 3 层跨厂商验收并关闭全部 `blocking` 项。

## 依赖

- 前置：[工单 01](01-agy-hooks-and-mcp-probes.md)（已 `resolved`）。
- 后续：[工单 03](03-hooks-session-edit-plan-command-receipt.md)、[04](04-telemetry-flag-and-audit-script.md)、[05](05-skills-scenes-rules-zh-mirror-and-budget.md) 依赖本工单确立的接口与事件字段。

## Comments

- **2026-12-12 里程碑 1 验证通过：**
  - 将 MCP 服务键由 `codex-advisor` 缩短为 `codex`（运行时 `gemini-advisor_codex`），`agy plugin validate plugins/gemini-advisor --strict --json` 退出码 `0`、`findings: []`（`mcpServers: 1`）。
  - `python3 tests/test_runner_contract.py`：`27/27 passed, 0 failed`（含 `## Codex scenes` 四场景、`gpt-6.3-astra` 默认/升级与禁 `low`/禁 `ultra`/`persistent`、`resolveSceneDial`、`--image=`、1 小时续用窗口、冷却与 `--force`、中英文 review 计数去重、`telemetry.jsonl` 与 `truncateMarkdown`）。
  - `python3 tests/test_runner_lifecycle.py`：15 项管道/信号宽限/辅助进程退出用例全过（`exit 0`）。
  - `python3 tests/test_dispatch.py`：`4/4 passed, 0 failed`（校验拒绝、同步截断与超 60 KB diff 临时文件清理、`--async` + `wait-receipt.mjs` 退出码 `0`/`1`/`2`/`124`）。
  - `python3 tests/test_mcp_server.py`：`2/2 passed, 0 failed`（JSON-RPC 2.0 `initialize`/`tools/list`/4 工具调用、`_injected_conv_id` 透传、`advisor_doctor` 只读无泄露、`async: false` 超时降级 `running_in_background`、stdin EOF 干净退出）。
  - `python3 tests/test_zh_mirror.py`：`6/6 passed, 0 failed`。
  - Windows 原生 `node.exe`（经 `%TEMP%` 暂存目录运行 `tests/test_runner_lifecycle_windows.cjs`）：`PASS native Windows codex inherited 2375ms`、`timeout 942ms`、`hang 2610ms`，暂存目录已清理；真实 `$HOME/.gemini-advisor` 未被写入。
  - 备注：实机第 3 层 `codex` `review` 跨厂商验收将在后续规划阶段按需调度或随工单 05/06 合入一并执行。
