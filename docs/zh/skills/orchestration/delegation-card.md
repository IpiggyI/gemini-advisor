# 编排判断卡

改交付物前公开声明各单元分工。

`Unit: <name> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] basis=<reason>`

仅 `who=codex` 必填 `scene=`，其余禁填。`investigate` 等只读理由不能授权编辑。
- `Unit: typo who=self basis=修正标签`
- `Unit: api who=codex scene=work basis=独立后端`

## 委派

- 独立后端或契约已定的多文件工作交 `advisor_dispatch`（`scene=work`），或用 `node "{plugin_root}/scripts/dispatch.mjs" --scene work ...`。查阅 `routing-profile.md`。推荐升级档 `Escalation` 和其他非默认选择均须给出具体的 `escalate_reason`。
- 常规宽读取与核对用 `invoke_subagent(TypeName="research")`，显式传 `Model="flash"`。仅深度跨模块分析用 `pro` 或 `inherit`。避免 `flash_lite`。用 `Role` 写明具体任务意图。
- 仅在并行写入互不重叠的文件时允许工作树或 `swarm`（`workspace: "share"`）。先查 `lanes-swarm.md` 中的禁用条件。
- 自改涉及关键正确性时用 `advisor_review`。

## 决策门

新功能、跨至少两个模块的改动或 `scene=work` 须先提交含 `Unit:` 的方案请用户批准。琐碎常量调整、文案润色和单行配置改值免过决策门。

1. 确定架构、数据迁移、API 形态或重构策略，先咨询 `codex` 的 `scene=plan`，再请用户批准。
2. 推翻既定方案，先咨询 `codex` 的 `scene=plan`，再请用户批准。
3. 修改公共接口或跨模块依赖，先咨询 `codex` 的 `scene=plan`，再请用户批准。
4. 放宽验收标准直接请用户批准。
5. 实现或检查中同一问题两次失败，重试前先派 `codex` 的 `scene=check`。

`orchestrate throughout` 委派全部交付物编辑。`do it yourself this time` 由主代理直接编辑。两者均保留门禁。详见 `{plugin_root}/skills/orchestration/SKILL.md`。
