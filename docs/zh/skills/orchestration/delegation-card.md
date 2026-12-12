# 编排判断卡

在修改交付物前按工作单元做委派判断，并以如下格式声明：

`Unit: <name> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] basis=<reason>`

（`who=codex` 时必须带 `scene=`；具体示例：`Unit: bug-fix who=self basis=bounded single-file fix` 与 `Unit: backend-api who=codex scene=work basis=isolated backend module`）。`basis` 含只读意图词（`只读`、`排查`、`诊断`、`readonly`、`investigate`）时不得直接改交付物。

## 三条委派默认

1. **接口已定死的独立后端或多文件改造** -> 派发 `codex`（经 `advisor_dispatch` 传 `scene=work`，或运行 `node "{plugin_root}/scripts/dispatch.mjs" --scene work ...`）。默认拨盘 `gpt-6.3-astra[medium]`；仅在给出具体 `escalate_reason` 时升级至 `gpt-6.3-astra[high]` 或 `gpt-6.3-astra[xhigh]`。
2. **宽范围或可并行的只读探查** -> 使用原生 `invoke_subagent`（`TypeName="research"`）。
3. **两个及以上文件不重叠的可写独立模块** -> 显式授权自主启用原生 `swarm`（`workspace: "share"`）或多隔离工作区并发；轻量壳桥接 worker 调 `scripts/dispatch.mjs` 时优先选用 `gemini-4-hydrogen[high]`（`gemini-4-hydrogen-high`）。

## 拍板触发与决策类型门

遇到新功能、跨越两模块及以上改动，或需派 `codex` `scene=work` 时，先呈交含 `Unit:` 分工表的方案待拍板。遇到以下五类情形须按对应路径处理后再继续：
1. architecture, data migration, API shape, or refactor strategy（确定架构、数据迁移、API 形态或重构策略）→ 咨询 `codex`（`scene=plan`）并交用户拍板
2. overturning an established plan（推翻既定方案）→ 咨询 `codex`（`scene=plan`）并交用户拍板
3. changing a public interface or cross-module dependency（修改公共接口或跨模块依赖）→ 咨询 `codex`（`scene=plan`）并交用户拍板
4. relaxing acceptance criteria（放宽验收标准）→ 直接交用户拍板
5. the same problem failing twice（同一问题连续两次失败）→ 先派 `codex`（`scene=check`）核查根因再改

琐碎常量调整、文案润色或单行配置修改不触发上述门禁。关键正确性自改完成后，经 `advisor_review`（`scene=review`）获取插件回执完成第 3 层验收。

**显式声明原话：** `orchestrate throughout`（全程委托修改交付物）与 `do it yourself this time`（本次直写但仍受决策门约束）。完整流程见 `{plugin_root}/skills/orchestration/SKILL.md`。
