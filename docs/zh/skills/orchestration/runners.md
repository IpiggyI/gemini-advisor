# Codex 运行器

## MCP `codex`

- `advisor_dispatch`：`plan`、`work`、`review`。
- `advisor_review`：只读。传 `files` 取最近 `.git` 差异；省略取 `cwd` 整树与未跟踪非忽略文件。
- `advisor_status`：需 `cwd`；`spec_hash` 可选（省略列出待验收、运行中与 `recent_receipts`）。
- `advisor_doctor`：查二进制、`routing-profile.md`、场景、认证与冷却。

默认 `async: true`；`async: false` 超 50 秒返回 `await_command`。

## 命令行备用

```bash
node "<plugin-root>/scripts/dispatch.mjs" --scene work --objective "修正解析器" --files parser.py --verification "python3 test_parser.py" --async
```

`--cwd` 默认当前目录；`--files`/`--images`/`--verification` 可重复（`--help`）。推荐 6 至 14 字中文 `title`。用 `WaitMsBeforeAsync: 500` 跑 `await_command` 并停；勿轮询。

## 执行要点

`--force` 覆盖 300 秒冷却。`work` 省 `verification` 静默运行，结束报 `none_unverified`。报告类场景将已有检查结果写入 `constraints`/`objective`，而非 `verification`。

## 验收

读回执 JSON、日志与 `run_status`/`verification_summary`/`verdict`。`work` 哈希 `spec.files` 计 `changed_files`（非 Git 可用）。
