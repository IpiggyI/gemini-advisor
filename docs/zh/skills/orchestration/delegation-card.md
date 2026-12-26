# 编排判断卡

用 `Unit: fix who=self basis=文案修正` 或 `| 单元 | 执行方 | 评审方 | 依据 |` 说明归属，非门禁。在 `exit_plan_mode` 写入分工表与派发/评审调用。

**提醒。** 两个钩子各提醒一次，不拒绝动作：`who=self` 或无判断行下写入交付物，以及收尾存在待验收规格。改派、处理，或一句话说明；勿为消提醒改写判断行。

## 委派

- 探索与排查：并发 `research`（`flash`，写明 `Role`；深度用 `pro`/`inherit`；避免 `flash_lite`），需查库或联网时用只读 `self` 子代理。
- 后端：并发不相交异步 `scene=work`（`advisor_dispatch` 或 `scripts/dispatch.mjs`；`routing-profile.md`）。
- 隔离：2 个及以上并行非 Codex 或高噪声任务用可写 `worker`（`self` 子代理、`pro`）；串行界面与小改由 `self` 直写；`swarm` 见 `lanes-swarm.md`。

## 拍板与审查

用 `ask_question` 确认 `Who` 与 `Reviewer`；新功能与多文件改动默认批末跨厂商审查（`plan-gate.md`）。

## 决策门

琐碎调整、文案润色和单行配置跳过此处。

1. 架构、数据迁移、API 形态或重构策略：`codex` `scene=plan`，用户批准。
2. 推翻既定方案：`codex` `scene=plan`，用户批准。
3. 修改公共接口或跨模块依赖：`codex` `scene=plan`，用户批准。
4. 放宽验收标准：直接请用户批准。
5. 同一问题两次失败：重试前先用只读 `plan` 或只读子代理。

会话或仓库声明（含免审）压过默认规则。`orchestrate throughout` 委派全部交付物；`do it yourself this time` 直接编辑。两者均保留决策门。详见 `{plugin_root}/skills/orchestration/SKILL.md`。
