# 并行工作区

以下情况禁止新建工作树或 `workspace: "share"` 的 `swarm` 工作者：
- 单一写入，即使主工作区已脏。开工前核对新契约 `Files` 无未提交改动；返工可保留原改动。
- 写入者退出后的只读审查或宽范围探查。
- 批次宽检查（合入后在主工作区统一跑一次）。
- 串行收尾或小修。

## 并发写入

仅并行至少两个文件不相交的模块。在各任务说明划定路径并用看板 `plan.json` 跟踪。Git 仓写入用 `share` 或 `branch`；非 Git 无共享锁的不相交写可用 `inherit`，路径并入审查。只读用 `inherit`。子代理无 MCP 和钩子，按 `runners.md` 和 `routing-profile.md` 调用 `scripts/dispatch.mjs`。`@verifier` 仅作蜂群内部检查。

复用固定工作树槽位 `wt-1`、`wt-2`。复用前确认已合入且槽位空闲无无关改动；将回执和日志存至槽位外，删遗留待处理规格，仅在槽位内执行 `git reset --hard <baseline>` 和 `git clean -fd`（不加 `-x`）。任务结束删槽位。`kill` 前须先合入并验收。

## 第 3 层

符合 `SKILL.md` 触发条件时，合入后对各单元改动文件并集统一评审一次，按 `SKILL.md` 重判。
