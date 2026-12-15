# Codex 运行器

## MCP 服务 `codex`

- `advisor_dispatch` 接收场景与目标。`work` 须提供验证命令。
- `advisor_review` 执行只读审查。按各仓库的会话基线收集 `git diff` 和协调件以外的未跟踪文件；没有基线时用 `HEAD`。传 `base_ref` 时只审根仓库。自行提供证据时传 `no_diff: true`。内联 `diff --git` 会跳过自动收集，显式指定基线时除外。
- `advisor_status` 显示运行中任务、冷却状态与回执，可按 `spec_hash` 查询。
- `advisor_doctor` 检查前提、档案、模板与认证文件是否存在，不发起推理。

两个派发工具均默认 `async: true`。传 `async: false` 时，等待 50 秒后仍未完成就返回 `running_in_background` 和 `await_command`，工作者继续运行。

## 命令行备用入口

```bash
node "<plugin-root>/scripts/dispatch.mjs" --scene work --cwd . --objective "修正解析器" --files parser.py --verification "python3 test_parser.py" --async
```

省略 `title` 时从任务目标首个有效行提取会话标题，最多 40 个码点。显式标题限单行、最多 80 个码点。通过 `images` 或重复 `--images` 附加图片。

用 `run_command` 执行返回的 `await_command`（`scripts/wait-receipt.mjs`），传 `WaitMsBeforeAsync: 500`。结束本轮等待唤醒。禁止用轮询循环包裹运行器。

## 验收与恢复

读取 `.gemini-advisor/receipts/<spec_hash>.json`、验证日志和 `next_action`。脏工作区按契约基线核对 `git diff HEAD -- <Files>` 和 `git status --porcelain -- <Files>`，直接查看新文件。`changed_files` 和 `no_diff` 都不能确定本次交付归属。

从 `lane_finished_at` 起 1 小时内将 `codex_session_id` 传给 `resume_session_id`。超时新开会话或给出 `allow_stale_reuse_reason`。续审时 `dispatch.mjs` 按当前工作区内该会话已完成的审查回执计数。完成一轮后自动在目标前加 `=== Round 2 ===`，完成两轮后拒绝续审。失败不计数。

启动停滞或 Codex 不可用会触发 300 秒冷却。解决原因后才可用 `force: true` 或 `--force` 覆写。
