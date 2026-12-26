# 0011 — 四泳道隔离分工、默认批末跨厂商评审与统一返工上限

- **Status**: proposed（草稿，待 WSL 本机无流程提示真实改码任务验证后定稿）
- **Date**: 2026-12-26
- **影响范围**:
  - 随包文档与中文孪生：`plugins/gemini-advisor/rules/AGENTS.md`、`skills/orchestration/{delegation-card,plan-gate,SKILL,routing-profile}.md` 与对应 `docs/zh/**`。
  - 钩子与测试：`plugins/gemini-advisor/hooks/unit_rules.py`、`tests/test_judgment_reminder.py`、`tests/test_gate_list_parity.py`。
  - 仓库入口文档：`AGENTS.md`、`CONTEXT.md`、`README.md`。
- **关联**: 接续 [ADR 0009](0009-reminders-not-refusals-and-surface-alignment.md) 与 [ADR 0010](0010-code-over-prose-text-self-check-and-manual-tables.md)。基于 2026-12-26 周度复盘（`.scratch/review-2026-12-26/report.md`）、缺陷修复提交 `5eb59ec` 与数据分析试跑会话 `e60aad1e`（讨论板「插件整洁与评审定位讨论」）。

## 背景

1. 2026-12-26 周度复盘确认 `1.3.0` 移除硬门禁后，仍存在两类影响整洁与质量的问题：`Orchestrator` 主会话规划者与执行者共享上下文导致主会话膨胀（例如长排查会话峰值逼近 `500k` tokens）；以及改码会话普遍跳过评审（6/8 改码会话零评审），仅在计划正文提前写明派发调用时执行者才会照做。
2. 已有随包规则存在三处口径漂移：`delegation-card.md` 与 `plan-gate.md` 对决策门盲双轨 `codex` `scene=plan` 是否默认启用表述不一致；`routing-profile.md` 仍将 `Model="pro"` 标注为 `gemini-4-hydrogen`（实测已切换至 `gemini-helium`）；`SKILL.md` 第 29 行写每契约 3 次尝试（初派加 2 次返工），第 42 行则写两轮阻塞后交用户，同一机制两次阻断即停手。
3. 数据分析试跑（`e60aad1e`）验证了可写 `worker` 子代理（主会话工具输出 `32,628` 字符、峰值 `88,409` tokens，对照子代理 `268,753` 字符、峰值 `269,384` tokens）与三轮 Codex 只读评审（拦截 5 处实质缺陷后 `ACCEPT`）的通道可用性；同时暴露了两个问题：主会话仍需自行读取大 JSON 补抽汇报字段（`15,882` 字符），且试跑提示词直接给出了计划表与禁止提问，未检验规划模型能否自主触发规则与控制提问次数。

## 决策

1. **四泳道分工与子代理摘要约束**：
   - 范围明确的读取与串行清晰单元（界面、小改与集成）由 `Orchestrator` 执行者（`self`）直接处理。
   - 根因未明的排查并行交给 `research`（纯代码）或只读 `self` 子代理（需查库、联网或临时脚本）。
   - 不相交后端或契约固定工作异步派发 `codex` `scene=work`。
   - 2 个及以上并行非 Codex 单元或高噪声试错工作隔离进可写 `worker`（`invoke_subagent(TypeName="self", Model="pro", Workspace="inherit")`），其回报摘要必须带齐最终汇报所需的全部字段。
2. **计划表携带评审方与可执行调用**：规划阶段在 `exit_plan_mode` 写入 `| 单元 | 执行方 | 评审方 | 依据 |`（或英文 `| Unit | Who | Reviewer | Basis |`）及具体派发与评审调用；新功能、跨模块改动与 `work` 派发经 `ask_question` 一次确认分工表。
3. **决策门 1–3 默认盲双轨 `codex` `scene=plan`**：除用户免除外，规划阶段默认启用单窗口盲双轨：仅向 Codex 传入用户原话、需求、约束与查码范围，先起草本方方案再读取回执，合并共识、增项、核验排除项与分歧。
4. **默认批末跨厂商评审与不可用分流**：小改自做第 1、2 层核查；新功能、跨模块、多文件行为改动或存在高代价错误风险时，除用户免除外默认在批末跨厂商审查，并按作者选对面厂商（Gemini 改动交 `advisor_review`，Codex 改动交只读 Gemini 子代理（`Model="pro"`），混合改动按作者拆分 `files`）。用户点名的审查方不可用时停下告知；默认审查方不可用时记录后继续。
5. **统一评审返工上限**：与契约尝试目标对齐，每轮审查周期最多允许 2 轮返工（初审加 2 次复审）；第 3 轮复审仍有确认阻断时交用户选择接受、返工或重设计。保留同一根因修补无效两次即提前停手（删除/回退、仅简化一次或问用户）。
6. **修正 Gemini 评审拨盘锚点**：`routing-profile.md`（及中文孪生）申报日期更新为 `2026-12-26`，锚定 `gpt-6.3-astra`、`gemini-4-hydrogen` 与 `gemini-helium`，标明常规 `Model="flash"` 为 `gemini-4-hydrogen[high]`，深度 `Model="pro"` 为 `gemini-helium[xhigh]`。
7. **保持非阻断钩子策略与既有上限**：`judgment-reminder.py` 维持现状至 `1.3.0` 满 14 天再复评，仅在 `unit_rules.py` 补充 `worker` 角色别名与含评审方的四/五列表头解析。全部随包文档严守 [ADR 0010](0010-code-over-prose-text-self-check-and-manual-tables.md) 既定字符上限，本轮不新增 Claude 车道。

## 验证标准与回滚

- **本机验证**：不修改 `plugins/gemini-advisor/plugin.json` 版本号（保持 `1.3.0`），不生成新版本说明书，通过 `agy plugin install ./plugins/gemini-advisor` 安装草稿至 WSL 本机。
- **补验任务**：使用一个同时包含独立后端、界面改动与决策门、且**不附带流程提示**的真实改码任务，检验规划模型能否自主写出分工表与派发/评审调用、`worker`/Codex 是否按表隔离执行、批末跨厂商评审是否自动发生，以及是否未重复追问。
- **回滚**：若草稿未通过补验，则直接修改草稿重装，或通过 `agy plugin install https://github.com/IpiggyI/gemini-advisor` 回退至已发布的 `1.3.0`。
