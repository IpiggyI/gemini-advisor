---
name: orchestration
description: "仅在并行写入（swarm 或 Git 工作树）、Codex 派发失败，或同一实现/检查两次失败时加载。"
---
# 编排

## 并行写入与 `swarm`

2 个及以上并发模块按互不重叠的文件隔离；不同写作者严禁共用路径。单流写入、只读评审、调研、批次检查或快速修复均不建工作树，也不建 `workspace: "share"` `swarm` 工作者。

- Git 仓库：使用 `swarm`（`share`/`branch`）或复用固定工作树槽位 `wt-1`/`wt-2`（确认槽位空闲干净；回执与日志移到槽位外；仅在槽位内执行 `git reset --hard <baseline>` 与 `git clean -fd`；任务结束移除槽位；合并验证后再 `kill`）。
- 非 Git 目录：无共享锁的不相交写作者可用 `inherit`；只读读者用 `inherit`。子代理无 MCP 与钩子：调用 `scripts/dispatch.mjs`。`@verifier` 仅作蜂群内部检查。

## 派发失败与重试

- 运行 `await_command`（`WaitMsBeforeAsync: 500`）后即停；不要轮询或强杀活动运行器。Windows CLI 省略 `--async`，将同步 `dispatch.mjs` 放入后台运行。
- 失败任务用 `--force` 跳过 300 秒冷却重试，按 `routing-profile.md` 升档，或满 3 次尝试后问用户。
- 同一实现或检查失败两次时，先派携带两次失败证据的只读 `scene=plan` 或 `research` 子代理诊断。
- 用户打字回复：遇撤销停下受影响动作；遇否定、条件或含糊处先复述确认。
