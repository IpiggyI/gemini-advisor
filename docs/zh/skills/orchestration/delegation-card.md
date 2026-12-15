# 编排判断卡

改交付物前，先展示一行 `Plan-ID: P<n>`，再每个单元写一行，然后结束回合：

`Unit: <name> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] [files=<paths>] basis=<reason>`

仅 `who=codex` 必填 `scene=`，其余禁填。`scene=work` 与 `swarm` 单元在 `files=` 里写相对工作区根的路径，多个路径用逗号分隔，目录写成 `dir/`。`investigate` 等只读理由不能授权编辑。用户回复 `批准 P<n>` 后再编辑。分工表有改动时换新编号。
- `Unit: typo who=self basis=修正标签`
- `Unit: api who=codex scene=work files=src/api/,api.md basis=后端`

## 委派

- 独立后端或契约已定的多文件工作交 `advisor_dispatch`（`scene=work`），或用 `node "{plugin_root}/scripts/dispatch.mjs" --scene work ...`。查阅 `routing-profile.md`。非默认拨盘须给出 `escalate_reason`。
- 常规宽读取与核对用 `invoke_subagent(TypeName="research")`，显式传 `Model="flash"`。仅深度跨模块分析用 `pro` 或 `inherit`。避免 `flash_lite`。用 `Role` 写明具体任务意图。
- 仅在并行写入互不重叠的文件时允许工作树或 `swarm`（`workspace: "share"`）。见 `lanes-swarm.md`。

## 决策门

琐碎常量调整、文案润色和单行配置改值免过决策门，但仍须有已获批的分工表。

1. 确定架构、数据迁移、API 形态或重构策略，先咨询 `codex` 的 `scene=plan`，再请用户批准。
2. 推翻既定方案，先咨询 `codex` 的 `scene=plan`，再请用户批准。
3. 修改公共接口或跨模块依赖，先咨询 `codex` 的 `scene=plan`，再请用户批准。
4. 放宽验收标准直接请用户批准。
5. 同一问题两次失败，重试前先派 `codex` 的 `scene=check`。

`orchestrate throughout` 委派全部交付物编辑。`do it yourself this time` 由主代理直接编辑。两者均保留门禁。详见 `{plugin_root}/skills/orchestration/SKILL.md`。
