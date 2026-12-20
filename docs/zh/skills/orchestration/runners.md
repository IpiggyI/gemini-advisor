# Codex 运行器

## MCP 服务 `codex`

所有参数按 `inputSchema.properties` 校验并拒绝未知键（续用传 `resume_session_id`，勿传 `session_id`）。
- `advisor_dispatch` 运行 `plan`、`check`、`work`、`review`；`work` 须填验证命令，可选 `plan_id` 与 `unit_names`。
- `advisor_review` 对 `files` 执行只读审查：逐文件向上找最近 `.git` 取 `git diff <base_ref|HEAD> -- <file>`，未跟踪、无 `HEAD`、非 Git 或仓外文件附全文。非 UTF-8 文件输出编码诊断并冻结原始字节 `review_sha256`。删除文件记 `<deleted>`，不可用 `no_diff: true` 跳过。
- `advisor_status` 必填非空 `cwd`，支持 64 位或唯一 8 至 12 位十六进制 `spec_hash` 前缀。
- `advisor_doctor` 检查前提、档案、模板与认证文件存在性，不发起推理。

优先使用默认 `async: true`。传 `async: false` 时，50 秒后转 `running_in_background` 并返回 `await_command`。

## 命令行备用入口

```bash
node "<plugin-root>/scripts/dispatch.mjs" --scene work --cwd . --objective "修正解析器" --files parser.py --verification "python3 test_parser.py" --async
```

推荐 6 至 14 字中文 `title`（对象 + 动作，不带路径；硬限制单行 80 码点）；省略时从目标截断最多 24 码点。支持 `--plan-id`、`--unit-names` 与重复 `--images`。

用 `run_command`（`WaitMsBeforeAsync: 500`）执行返回的 `await_command`（`wait-receipt.mjs`，12 位前缀）并结束回合等唤醒。禁止轮询。

## 验收与恢复

读 `.gemini-advisor/receipts/<spec_hash>.json`、验证日志与 `next_action`。每次派发在算哈希前写入唯一 `dispatch_id`。`scene=work` 按运行前后 `spec.files` 的 SHA-256 摘要判 `changed_files`（支持非 Git 目录）。

从 `lane_finished_at` 起 1 小时内用 `resume_session_id` 续用 `codex_session_id`（超时新开或传 `allow_stale_reuse_reason`）。续审在已有完成审查时自动加 `=== Round 2 ===`；按批准周期的审查上限由钩子强制拦截。

启动停滞或不可用触发 300 秒冷却；解决原因后再传 `force: true` 或 `--force`。
