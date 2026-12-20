# 编排判断卡

小改判断：值得一次车道级派发吗，或不经跨厂商评审是否可能出问题？都不满足时，先写一行 `Unit: fix who=self basis=文案修正` 再直接改。否则或拿不准时，展示 `Plan-ID: P<n>` 与分工表，然后结束回合：

Plan-ID: P1
| 单元 | 执行方 | 依据 |
| --- | --- | --- |
| 修正 | 主会话 | 修正标签 |
| 接口 | Codex 执行 | 后端 |

可选第 4 列 `范围`（目录写成 `dir/`）。也接受英文表头（`Unit | Who | Basis`）和角色别名（`self`、`work`、`swarm`、`research`、`review`）。回复 `批准 P<n>`（支持小写 `p` 或整句 `批准` / `豁免，批准`）后再改。改表须换新编号。编程表须经对面厂商审查闭环：`主会话`/`蜂群` 交 Codex `advisor_review`，`Codex 执行` 交只读 Gemini `invoke_subagent`。

## 委派

- 无依赖的常规宽读取默认同回合并发 `research`（`Model="flash"`，`Role` 写明意图；深度分析才用 `pro`/`inherit`；避免 `flash_lite`）。
- 派车道划算时，文件不相交且无共享锁的后端工作默认同回合并发异步 `scene=work`（`advisor_dispatch` 或 `node "{plugin_root}/scripts/dispatch.mjs" --scene work ...`）。查 `routing-profile.md`，非默认拨盘须填 `escalate_reason`。
- `swarm` 在 Git 仓用 `share`/`branch`；非 Git 无共享锁的不相交写可用 `inherit`（见 `lanes-swarm.md`）。

## 决策门

琐碎常量调整、文案润色和单行配置改值免过决策门。

1. 确定架构、数据迁移、API 形态或重构策略，先咨询 `codex` 的 `scene=plan`，再请用户批准。
2. 推翻既定方案，先咨询 `codex` 的 `scene=plan`，再请用户批准。
3. 修改公共接口或跨模块依赖，先咨询 `codex` 的 `scene=plan`，再请用户批准。
4. 放宽验收标准直接请用户批准。
5. 同一问题两次失败，重试前先派 `codex` 的 `scene=check`。

`orchestrate throughout` 委派全部交付物编辑。`do it yourself this time` 由主代理直接编辑。两者均保留门禁。详见 `{plugin_root}/skills/orchestration/SKILL.md`。
