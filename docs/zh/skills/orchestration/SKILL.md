---
name: orchestration
description: "仅在并行写入（swarm 或 Git 工作树）、Codex 派发失败，或同一实现/检查两次失败时加载。"
---
# 编排

## 并行写入与 `swarm`

2 个及以上并发写作者按互不重叠的文件隔离；严禁共用路径。单流写入、只读评审、调研、批次检查或快速修复均不建工作树，也不建 `share` `swarm` 工作者。

- Git 仓库：使用 `swarm`（`share`/`branch`；合并验证后再 `kill`），或使用位于主工作树外的固定工作树槽位 `wt-1`/`wt-2`（复用前确认空闲、干净且旧提交已合并；在槽位内执行 `git reset --hard <baseline>` 或 `git clean -fd` 前，将需保留的 `.gemini-advisor/` 文件移到槽位外；合并后移除本次任务新建的槽位）。
- 非 Git 目录：无共享锁的不相交写作者与只读读者可用 `inherit`。
- 子代理与 `swarm` 子节点无 MCP 与钩子：运行本插件目录下的 `scripts/dispatch.mjs`。蜂群内部检查（`@verifier`）不替代跨厂商评审。

## 派发失败与重试

- 先读回执里的 `next_action`；仅在重试适用且需跳过 300 秒冷却时传 `force: true`（`--force`），按 `routing-profile.md` 升档，或满 3 次尝试后问用户。Windows CLI 省略 `--async`，将同步 `dispatch.mjs` 放入后台运行。
- 同一实现或检查失败两次（评审返工上限外）时，携带两次失败证据派发只读 `scene=plan` 或 `research` 诊断。
