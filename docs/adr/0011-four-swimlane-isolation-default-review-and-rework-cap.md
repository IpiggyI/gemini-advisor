# 0011 — 四泳道隔离分工、自包含判断卡瘦身、压缩后补发与高一档跨厂商评审

- **Status**: accepted（2026-12-26 椰椰拍板直接按 1.4.0 发版收口，后续以日常真实任务自然复盘；对照基线 `e4463e9`，随 `1.4.0` 发布）
- **Date**: 2026-12-26
- **影响范围**:
  - 随包文档与中文孪生（12 份收敛为 9 份）：更新 `plugins/gemini-advisor/rules/AGENTS.md`、`skills/orchestration/{delegation-card,SKILL,routing-profile,scenes/review}.md` 与对应 `docs/zh/**`；删除 `skills/orchestration/{plan-gate,runners,lanes-swarm}.md` 与对应 `docs/zh/**`。
  - 钩子、脚本与测试：新增 `plugins/gemini-advisor/hooks/compaction-card.py`（`PreInvocation`）与 `tests/test_compaction_card.py`；删除 `hooks/judgment-reminder.py` 与 `tests/test_judgment_reminder.py`；精简 `hooks/unit_rules.py`、`hooks/session-start.py`、`hooks.json`、`run-hook.{sh,cmd}`；更新 `scripts/dispatch.mjs` `--help`、`scripts/mcp-server.mjs` 工具描述与 `tests/{test_context_budget,test_gate_list_parity,test_routing_defaults,test_hook_launcher,test_hooks_windows.cjs,test_dispatch,test_mcp_server}`。
  - 维护文档：`AGENTS.md`、`CONTEXT.md`、`README.md`、`docs/agents/periodic-review.md`。
- **关联**: 修订 [ADR 0009](0009-reminders-not-refusals-and-surface-alignment.md)（用 `compaction-card.py` 取代 `judgment-reminder.py`）与 [ADR 0010](0010-code-over-prose-text-self-check-and-manual-tables.md)（文件归属表与字符上限：`TOTAL_BUDGET` 由 `12,000` 降至 `7,500`，`delegation-card.md` 由 `1,550` 调整为 `2,000`）。证据来源：2026-12-26 周度复盘（`.scratch/review-2026-12-26/report.md`）、基线提交 `e4463e9`、补验会话 `8854e922` 与讨论板「插件整洁与评审定位讨论」「插件瘦身与输出量提醒讨论」。

## 背景

1. 2026-12-26 周度复盘确认 `1.3.0` 去除硬门禁后，`Orchestrator` 仍容易把大任务留在主会话且跳过评审；基线草稿（`e4463e9`）在无流程提示跨端改码补验 `8854e922` 中已验证四项核心自触发：自主触发 `codex` `scene=plan` 盲双轨、单次 `ask_question` 审批四列分工表、并行执行 `codex` `scene=work` 与前端直写、按作者拆分并行跨厂商评审（Codex 审前端拦下 4 个真阻塞项并在第 2 轮收敛 `ACCEPT`）。
2. `8854e922` 同步暴露了四处具体问题：
   - 派发前额外连读 8 份随包文档（`10,284` 字符，含重复读判断卡）与 3 份 MCP schema（`3,569` 字符）。
   - `judgment-reminder.py` 在写入已获批前端单元时误触 1 次 `who=self` 提醒且零效（连同周度复盘共 0/17 改派）。
   - 审批前主会话自读 `247,405` 字符，未派 `research` 读取约 `5.8` 万字符的非自改后端代码。
   - 审后端子代理（`Model="pro"`，实跑 `gemini-helium-tiered-xhigh`）产出 `Blocking: 0`、4 条 `Suggestion`、4 条 `Rare`，其中 1 条清空并发丢版本隐患按规则属「用户数据不可恢复丢失」，且主会话最终汇报漏报全部 4 条 `Rare`。
3. 本机轨迹实测：在压缩前出现过判断卡的 9 个 WSL 会话里，8 个在最后一次 `CHECKPOINT` 后丢失判断卡（8/9）；同时在 `2026-12-22` 至 `2026-12-26` 的 14 轮 100k+ 真实交互轮次（剔除 7 条 `[车道]` 无头会话）中，仅 3 轮属旧规则下明确漏委派。
4. 2026-12-26 实机探针验证：
   - `invoke_subagent(TypeName="research", Model="Gemini Neon (XHigh)")` 可用；不存在的模型名当场报错并列出可选值，不会静默切模型。
   - `PreInvocation` 钩子在 `/compact` 生成 `CHECKPOINT` 后收到有效 `transcriptPath` 与 `conversationId`，`injectSteps` 成功向模型注入且仅注入 1 次 `SYSTEM_MESSAGE`，下一轮未重复注入（探针会话 `ddaa397a`）。

## 决策

1. **自包含判断卡与 9 文件瘦身（修订 ADR 0010 归属表与上限）**：
   - 将日常委派、规划、`scene=plan`、按作者拆分批末评审、停手与未修发现汇报全部收拢进 `delegation-card.md`（上限 `1,550 -> 2,000`），明确 `research` 覆盖「你不会亲自改的代码」，并统一 `worker` 为「写明可改文件或不改文件」的多命令/大输出通用执行者。
   - 删除 `plan-gate.md`、`runners.md`、`lanes-swarm.md` 及中文孪生；删前向 `dispatch.mjs --help` 补入 `--force` 跳过 300 秒冷却与 Windows CLI 省 `--async` 后台同步运行说明，并向 `mcp-server.mjs` 的 `advisor_dispatch` 与 `advisor_review` 工具描述补入后台运行 `await_command`（`WaitMsBeforeAsync: 500`）后停止、不轮询的说明。
   - `SKILL.md`（上限 `1,450`）仅保留并行写入、`swarm`、工作树槽位 `wt-1`/`wt-2`、派发失败、同一实现/检查两次失败与打字回复语义；加载描述收窄为仅在上述情况触发。
   - 随包总预算 `TOTAL_BUDGET` 由 `12,000` 下调至 `7,500`；`rules/AGENTS.md`（上限 `320`）仅保留一行指向判断卡；`routing-profile.md`（上限 `950`）精简结构。
   - 移除两条固定英文覆写短语（`orchestrate throughout` / `do it yourself this time`），由判断卡首句「用户本会话或仓库指令文件压过本卡」统一概括；去掉「所有 `work` 派发一律先审批」，仅新功能、跨模块改动与决策门经 `ask_question` 确认一次。
2. **用 `compaction-card.py`（`PreInvocation`）替代 `judgment-reminder.py`（修订 ADR 0009）**：
   - 取消日常 `Unit:` 判断行，删除 `judgment-reminder.py`、`tests/test_judgment_reminder.py` 以及 `unit_rules.py` 中的角色与表格解析代码。
   - 新增 `compaction-card.py` 挂在 `PreInvocation`：在父会话最后一次 `CHECKPOINT` 后缺卡时自动补发一次展开后的 `delegation-card.md`（与 `session-start.py` 复用 `load_delegation_card()`，沿用子代理与 `GEMINI_ADVISOR_SKIP_CARD=1` 豁免及 `~/.gemini-advisor/reminded/` 独占标记）。钩子总数维持 3 个，零硬拦非阻断。
   - 本轮暂缓新增输出量提醒；仅当新规则用满 20 个会话后仍有过半 100k+ 交互轮次零委派，或相邻 `fable-advisor` 同类提醒改派率达 10% 时再复议（取代 2027-01-05 原复评安排）。
3. **子代理模型采用混合方案 C，跨厂商 Gemini 评审升至旗舰 `xhigh`**：
   - `research` 保持 `Model="flash"`（`gemini-4-hydrogen[high]`），`worker` 保持 `Model="pro"`（`gemini-helium[xhigh]`）。
   - 仅跨厂商 Gemini 评审（审 Codex 改动）显式指定 `Model="Gemini Neon (XHigh)"`（`gemini-4-neon[xhigh]`），不可用或报错时回退 `Model="pro"`；由 `tests/test_routing_defaults.py` 校验判断卡与路由档案双语一致性。
4. **明确五类一律阻断伤害优先于 `Rare`，并要求汇报未修发现**：
   - 在 `scenes/review.md`（EN + ZH）的 `Rare` 节补充「上述五类一律阻断的伤害即使少见仍判 `Blocking`」。
   - 在判断卡写明「仅修确认阻塞项，其余未修发现须向用户报告」。
5. **统一评审返工上限与作者配对**：
   - 维持每轮审查周期最多 2 轮返工（初审加 2 次复审，第 3 轮仍有阻断交用户），同一根因两次修补无效提前停手。
   - Gemini 改动交 `advisor_review`，Codex 改动交上述只读 Gemini 子代理，混合改动按作者拆分 `files`；用户点名审查方不可用时停下告知，默认不可用时说明后继续。

## 验证标准与回滚

- **发布与验证**：已随 `1.4.0` 发布并从 GitHub 安装到 WSL 本机；后续按 `docs/agents/periodic-review.md` 以日常真实任务做自然复盘，重点观察：① 判断卡以外是否零额外读随包文档；② 审批前是否把不会自改的代码派给 `research`；③ 自主 `scene=plan`、单次审批、按作者跨厂商评审（含 `Model="Gemini Neon (XHigh)"`）；④ 评审报告中全部未修发现是否出现在最终汇报里；⑤ 长会话 `/compact` 后 `compaction-card.py` 是否正常补发一次。
- **回滚**：对照基线为提交 `e4463e9`；前一发布版本为 `1.3.0`（`2e2b846`）。

## 2026-12-28 修订（读者视角随包文字自检）

- 将用户打字回复语义（撤销先停、否定/条件/含糊先复述）由按需 `SKILL.md` 迁回常驻 `delegation-card.md`，确保规划审批路径无需额外加载技能即可读到；补齐 `delegation-card.md` 末行加载触发（含同一实现/检查两次失败）。
- 删除 `delegation-card.md` 中 `worker`（`Workspace="inherit"`）条目下的并行文件示例，保留通用 `worker` 用法，并行写入统一先加载 `SKILL.md` 选隔离方式。
- 放宽 MCP 工具描述中的异步等待表述（去掉绝对 `and stop`），允许在后台等待完成通知期间继续独立并行工作（如盲双轨规划的自主草稿），同时保留正常等待期间禁止轮询或终止活动运行器的要求。
