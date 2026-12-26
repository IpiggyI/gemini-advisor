# Codex 运行器

## MCP `codex`

- `advisor_dispatch`：`plan`/`work`/`review`。
- `advisor_review`：只读；传 `files` 取最近 `.git` 差异，省略取 `cwd` 与未跟踪非忽略文件。
- `advisor_status`：`spec_hash` 可选（省略列出待验收、运行中与 `recent_receipts`）。
- `advisor_doctor`：二进制、`routing-profile.md`、场景、认证与冷却。

除 `advisor_doctor` 外均需 `cwd`。默认 `async: true`；`async: false` 超 50 秒返回 `await_command`。

## 命令行备用

```bash
node "<plugin-root>/scripts/dispatch.mjs" --scene work --objective "修复" --files a.py --verification "pytest" --async
```

`--cwd` 默认当前目录；`--files`/`--images`/`--verification` 可重复（`--help`）。推荐 6 至 14 字中文 `title`。用 `WaitMsBeforeAsync: 500` 跑 `await_command` 并停；勿轮询。Windows 无 MCP 时省略 `--async`，改用同步 `dispatch.mjs` 配合后台任务。

## 说明

`--force` 覆盖 300 秒冷却。`work` 省 `verification` 报 `none_unverified`。报告类场景将已有检查结果写入 `constraints`/`objective`，而非 `verification`。

## 验收

读回执 JSON、日志与 `run_status`/`verification_summary`/`verdict`。`work` 哈希 `spec.files` 计 `changed_files`（非 Git 可用）。
