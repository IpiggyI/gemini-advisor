# 原生 `/swarm` 协同规范（`lanes-swarm`）

仅当任务可拆为两个及以上文件互不重叠、可并行写入的独立模块时，按条件授权启用原生 `/swarm`。

## 与单流及只读子代理边界

- 单流或强耦合顺序改动：保留主会话自改（`who=self`）或走 `Orchestrator` 单流，不拉起 `swarm`。
- 纯只读多路搜证：使用 `invoke_subagent(TypeName="research")`，不用 `swarm` 做只读探查。
- `2+` 独立可写模块并发：启用原生 `swarm`，并为每个写入成员隔离工作区。

## 看板、工作区与选型

1. 在 `/swarm` 下按需写入 `swarm{action: "title"}` 与 `plan.json` 点亮 Swarm Overview，并在每名成员的 `brief` 钉死互不交叉的目录/文件所有权。
2. 所有写入型 worker 必须传 `workspace: "share"`（或 `"branch"`）；仅只读验收成员保持默认 `inherit`。
3. 负责跑构建命令或经 CLI 桥接 `scripts/dispatch.mjs` 的轻量壳 worker，优先指定 `gemini-4-hydrogen[high]`（传 `model: "gemini-4-hydrogen-high"`）。

## 子 `swarm` worker 调用 Codex 方式

`swarm` 子 worker 会被宿主屏蔽 MCP 工具且不触发工作区钩子，如需调用 GPT 须改走 `run_command` 调 `dispatch.mjs`：

```bash
node "<plugin-root>/scripts/dispatch.mjs" \
  --scene work \
  --cwd . \
  --objective "按接口契约实现模块 B" \
  --files "src/mod_b.py" \
  --verification "python3 -m pytest tests/test_mod_b.py" \
  --async
```

随后按返回的 `await_command`（`WaitMsBeforeAsync: 500`）运行 `wait-receipt.mjs` 并结束当前回合等待唤醒。

## 合并收口与跨厂总审

1. 必须在将各 worker 的 `share`/`branch` 改动合入主工作区并跑通局部校验后，才可执行 `swarm{action: "kill"}`（`kill` 会永久销毁隔离工作区）。
2. 全部模块合入主工作区后，由 `@coordinator` 发起一次面向总 diff 的 `advisor_review`（`scene=review`），清零全部 `blocking` 项后再汇总交付。
