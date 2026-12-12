# Codex 执行与双模调用手册（MCP 与 CLI）

通过本地 `codex` MCP 服务或零依赖 CLI（`dispatch.mjs` + `wait-receipt.mjs`）调用 `gpt-6.3-astra`。默认拨盘 `gpt-6.3-astra[medium]`；仅在传入非空 `escalate_reason` 时升至 `gpt-6.3-astra[high]` 或 `gpt-6.3-astra[xhigh]`。

## 薄 MCP 工具（`codex` 服务）

4 个工具均支持可选 `cwd`、`timeout_sec`、`idle_timeout_sec`，并由 `command-gate.py` 自动注入会话 ID（`_injected_conv_id`）：

1. **`advisor_dispatch`：** 派发任意场景（`plan`、`check`、`work`、`review`），必填 `scene` 与 `objective`（`work` 还须提供至少一条 `verification` 命令）。默认 `async: true` 秒返 `spec_hash` 与 `await_command`；传 `async: false` 时最多等待 `50s`，未完成则返回 `status: "running_in_background"` 与 `await_command` 且不杀后台进程。
2. **`advisor_review`（只读）：** 专用于 `review` 场景。未带 `diff --git` 且未设 `no_diff: true` 时自动附带 `git diff <base_ref>`（默认 `HEAD`）及未跟踪新文件。
3. **`advisor_status`（只读）：** 查看 `.gemini-advisor/` 运行标记、冷却状态与近期回执摘要，或按 `spec_hash` 查单个回执。
4. **`advisor_doctor`（只读）：** 体检 `node`、`codex --version`、`git --version`、Python、`routing-profile.md`、场景模板与鉴权文件存在性；绝不运行 `codex exec` 探活或返回环境变量值。

## CLI 兜底入口（`dispatch.mjs` 与 `wait-receipt.mjs`）

屏蔽 MCP 的 `swarm` 子 worker 或终端脚本改用 `dispatch.mjs`：

```bash
node "<plugin-root>/scripts/dispatch.mjs" \
  --scene <plan|check|work|review> \
  --cwd <repo> \
  --objective "<任务目标>" \
  [--objective-file <path>] \
  [--files a.py,b.py] [--interfaces "..."] [--constraints "..."] \
  [--verification "cmd1"] [--images screenshot.png] \
  [--diff HEAD] [--no-diff] \
  [--model gpt-6.3-astra --effort high --escalate-reason "..."] \
  [--resume <session_id> --allow-stale-reuse-reason "..."] \
  [--async] [--force]
```

使用 `--async` 返回的 `await_command`（配合 `WaitMsBeforeAsync: 500`）运行并结束当前回合等待唤醒，严禁搭配 `sleep`/`while`/`until`/`pgrep` 轮询：

```bash
node "<plugin-root>/scripts/wait-receipt.mjs" --spec-hash <hash> --cwd <repo>
```

`wait-receipt.mjs` 退出码：`0` 取得回执（输出精简截断 JSON）；`1` 参数非法或任务缺失；`2` 运行标记超时 `180s` 失活或无回执消失；`124` 超出 `--timeout-sec`。

## 回执判读、续用窗口与现场打点

回执位于 `.gemini-advisor/receipts/<spec_hash>.json`（验证日志见 `<spec_hash>.verification-<n>.log`）：
- `error_class`：区分 `complete`、`verification_failed`、`no_diff`、`unexpected_diff`、`empty_report`、`codex_failed`、`codex_unavailable`、`preparation_stalled`、`idle_timeout`、`timeout`、`interrupted`、`spec_invalid`、`git_status_failed`。
- `reason` / `next_action`：明确失败原因与恢复步骤（`complete` 时为 `null`；`idle_timeout` 附 `max_idle_ms`；子进程未确认退出时附 PID 清理警示）。
- `verdict`、`blocking_count`、`suggestion_count`：兼容中英文审查标题计数。
- **续用与冷却：** `resume_session_id` 须距前次回执 `lane_finished_at` 不超 `1 hour`（超时须重开或传 `allow_stale_reuse_reason`）。启动失活或未就绪会触发 `300s` 冷却，修复后可传 `--force` 解除。可用 `python3 "<plugin-root>/scripts/flag.py" "<说明>"` 记录误报或异常备注。
