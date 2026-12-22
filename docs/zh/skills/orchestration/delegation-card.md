# 编排判断卡

用 `Unit: fix who=self basis=文案修正` 或表格（`| 单元 | 执行方 | 依据 |` / `| Unit | Who | Basis |`）说明归属，非门禁。

**提醒。** 两个钩子各提醒一次，不拒绝动作：`who=self` 或无判断行下写入交付物，以及收尾存在无完整回执的待验收规格。改派、处理，或一句话说明；勿为消提醒改写判断行。

## 委派

- 并发无依赖 `research`（`Model="flash"`，`Role` 写明意图；深度用 `pro`/`inherit`；避免 `flash_lite`）。
- 并发不相交异步 `scene=work`（`advisor_dispatch` 或 `node "{plugin_root}/scripts/dispatch.mjs" --scene work ...`；`routing-profile.md`）。
- `swarm`：`lanes-swarm.md`。

## 拍板与审查

用 `ask_question` 批准方案；默认自读差异（`plan-gate.md`）。

## 决策门

琐碎调整、文案润色和单行配置跳过此处。

1. 架构、数据迁移、API 形态或重构策略：`codex` `scene=plan`，用户批准。
2. 推翻既定方案：`codex` `scene=plan`，用户批准。
3. 修改公共接口或跨模块依赖：`codex` `scene=plan`，用户批准。
4. 放宽验收标准：直接请用户批准。
5. 同一问题两次失败：重试前先用只读 `plan` 或只读子代理。

会话或仓库声明（含免审）压过默认规则。`orchestrate throughout` 委派全部交付物；`do it yourself this time` 直接编辑。两者均保留决策门。详见 `{plugin_root}/skills/orchestration/SKILL.md`。
