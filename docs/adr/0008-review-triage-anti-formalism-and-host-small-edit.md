# 0008 — 审查定级收敛、反形式主义路由与方式 B 宿主层无表小改

- **Status**: accepted（`P11` 首轮 B1 已通过；阻断项 B2 按椰椰 2026-12-20 指示记录并跳过，待后续复盘归因；2026-12-22 追记：决策 3 的方式 B 宿主层无表小改通道与决策 4 的撤销口令解析定论已由 [ADR 0009](0009-reminders-not-refusals-and-surface-alignment.md) 撤回）
- **Date**: 2026-12-19
- **影响范围**:
  - 钩子宿主层（预期）：`plugins/gemini-advisor/hooks/gemini_adapter.py`、`edit-gate.py`、`plan-gate.py`（`gate_core.py` 保持零改动）。
  - 随包文档与中文孪生：`plugins/gemini-advisor/rules/AGENTS.md`、`plugins/gemini-advisor/skills/orchestration/delegation-card.md`、`SKILL.md`、`plan-gate.md`、`scenes/review.md` 及对应 `docs/zh/**`。
  - 测试：`tests/test_context_budget.py`、`tests/test_gate_list_parity.py`、`tests/test_edit_gate.py`、`tests/test_plan_gate.py`。
  - 说明书与协调件：`docs/manuals/1.2.0.html`、`README.md`、`CONTEXT.md`、`AGENTS.md`、`docs/agents/periodic-review.md`、`.scratch/review-triage-path-b/spec.md`。
- **关联**: 推翻 [ADR 0007](0007-approved-plan-gate-and-cross-vendor-review.md) 决策 1 中“单行 `who=self` 跳过拍板”一律视为偷懒并拒绝的假设及决策 3 的全量强审范围（对正式 `Plan-ID` 编程表保持全单元对面厂商审查，无表小改走宿主层通道）；补记 [ADR 0005](0005-simplify-routing-review-triage-and-drop-telemetry.md) 决策 5 的“一轮无新增阻断即验收”已被 [ADR 0006](0006-gate-core-numbered-approval-and-session-coverage.md) 决策 1 取代；与同级仓 `fable-advisor` ADR 0048 决策 14、16、17、18、19 对齐。

## 背景

1. **`P12` 至 `P14` 边缘阻断反复升级**：实测回执（`afa6a7ec1e07`、`04244bd6183a`、`462e0093ecf8`、`f29c08522d3a`、`b99d46d79803`）在 `HEAD`（`559a1a9`）与当前工作区上的表现后证实，`P12`、`P13` 前期属于真回归，而 `P14` 的前 6 项在 `HEAD` 上同样触发批准，属于新增屏蔽未覆盖的罕见排版而非回归。`scenes/review.md:14` 的 `count contract-named scenarios as common` 叠加 `docs/manuals/1.2.0.html:1540` 的全称承诺，把挂靠保护声明的罕见反例一律抬成 `common` 阻断；Codex 在 `P14` 从未引用窄红线第 1 条。此外 `SKILL.md:40` 仍写 `Accept when zero blockers remain.`，与 `gate_core.py` 只认对面厂商 `ACCEPT` 或 `豁免验收` 矛盾。
2. **形式主义的“全部都派发”“全部都评审”**：`P11` 将约二十余行确定性改动派给 Codex `scene=work`，增加了异步等待并拆出双链审查；现行 `gemini-advisor` 对 1 行文案或错别字改动同样强锁亮表获批与对面厂商审查。椰椰指出议题二与议题三本质相同，应回归工程判断而非形式主义。
3. **跨仓架构与实机探针**：椰椰选定方式 B（宿主层无表小改通道），使本仓与 `fable-advisor` ADR 0048 第二期（决策 14、16、17、18、19）重新对齐。WSL AGY CLI 实机探针确认 `exit_plan_mode` 成功后只写入 `type=GENERIC`（`Plan mode is off.`）与 `type=SYSTEM_MESSAGE`（`source=SYSTEM`），不插入 `USER_INPUT`；规划与执行同属一个用户回合，但被拒的 `exit_plan_mode` 调用也会留在轨迹中。

## 决策

1. **审查定级收敛与闭环口径对齐**：
   - `scenes/review.md:14` 将 `count contract-named scenarios as common` 改为 `count contract-named scenarios in usual forms as common`；`scenes/review.md:22` 将 `Defects needing exotic settings,` 改为 `Defects needing exotic settings or input,`。
   - `SKILL.md:40` 将 `Accept when zero blockers remain.` 改为 ``Closure follows `plan-gate.md`.``；零实质阻断默认出口选 `(a)`，即先在第 2 轮附证据反驳，仍被拒再交用户裁定。
   - 精简 `docs/manuals/1.2.0.html` 第 1470、1540 行，去掉全称承诺与内部正则分支，改为用户可感知的生效边界。
   - **窄红线第 1 条判据记录（不改随包文本）**：区分标准是“谁能写出触发输入”——仅用户能写的输入按频率判，写作者或工具能写的输入进红线。现行 `gate_core.py` 只解析 `kind == 'user'` 事件，故用户侧输入均按频率判。
   - **历史取代登记**：ADR 0005 决策 5 的“一轮无新增阻断即验收”已被 ADR 0006 决策 1（只认对面厂商 `ACCEPT` 或用户 `豁免验收`）取代，特此补记。

2. **反形式主义两把判断尺子**：
   - 派发与审阅均不再套用“全部都派发”“全部都评审”或机械行数阈值，而是在 `delegation-card.md` 直接采用问句形式（附“拿不准就亮表”默认护栏）：
     - 这个改动值得一次车道级派发吗（还是主会话自己或子代理就够了）？
     - 这个改动值得一次跨厂商评审吗（如果不经跨厂商评审是否可能出问题）？
   - 契约明显短于实现且具备清晰独立验证命令时，派发 `work` 才划算；Orchestrator 执行模型属于 `self`。

3. **方式 B 宿主层无表小改通道（`gate_core.py` 零改动）**：
   - `gate_core.py` 与全部 46 条 `tests/replay/` 回放用例保持原样不改；正式获批 `Plan-ID` 编程表继续严格要求对面厂商 `ACCEPT` 或 `豁免验收`。
   - 方式 B 宿主层无表小改通道：在 `edit-gate.py`、`plan-gate.py` 及 `gemini_adapter.py` 中仅于核心返回 `no_approved_plan` 时改判放行；显式维护 `transcript_ok`（缺失 `transcriptPath` 时保持拒绝），收紧单行声明原始形态（禁重复控制字段、无编号 Markdown 表与尾随残缺 `Unit:` 行），同时要求当前用户回合无未获批 `Plan-ID:` 表、当前用户回合用户消息不含 `撤销 P<n>`（本仓补充防绕过）、活动锁取 `load_session()` 已收集全部有效活动 `work` 路径并集（且不可读 `pending/*.json` 时拒绝），仅在 `exit_plan_mode` 返回无错误的 `Plan mode is off.` `GENERIC` 结果后采纳交接声明且同消息含正文时按一次交接处理；`plan-gate.py` 额外要求计划本身仅含合格 `who=self` 单元、无 `Plan-ID:` 表、非 `Plan: complex`。
   - **撤销周期截断说明**：普通开放批准周期覆盖后续写入；已撤销周期按撤销时刻截断。
   - 提交与收尾门禁不改（无未闭环批准周期时自动放行；已有未闭环批准周期时后续写入仍并入该周期审查范围）。

4. **撤销口令规则定论**：
   - 现行规则（「独立口令 + 句首带标点分隔的显式口令 + 单行口令」通过，其余拒绝）符合椰椰预期，例如 `撤销 P1 可以停工了` 拒绝、`撤销 P1；可以停工了` 通过；不作代码修改。

5. **打包发布与预算调整**：
   - 议题一、议题二与方式 B 全部打包进 `1.2.0`。
   - 总预算保持 `<= 17,000`；实测为 `15,930 / 17,000` 字符，仅将 `rules/AGENTS.md`（`590 / 600`）与 `SKILL.md`（`3,799 / 3,820`）单文件上限上调；`delegation-card.md` 为 `1,925 / 1,950`、`plan-gate.md` 为 `1,602 / 1,608`、`scenes/review.md` 为 `1,417 / 1,450`。

## 未采纳

- **路径 A（整表标记 `Plan-ID: P<n>（仅核对）`）**：虽可由用户批表把关，但需修改 `gate_core.py` 核心闭环语义并让极小改动仍走批表回合，与椰椰选定的方式 B 及 `fable-advisor` ADR 0048 第二期不一致。
- **在 `gate_core.py` 增加主代理自签降级放行通道**：破坏 ADR 0007 决策 1 信任边界，且新用户口令与现有 `豁免` / `豁免验收` 重叠。
- **纯按行数或文件数自动免审**：1 行门禁条件、正则或权限判断同样属于正确性关键改动。
- **将 `exit_plan_mode` 入参写入核心 `session['timeline']`**：会导致核心 `_history` 解析工具参数里的 `Plan-ID:` 表，改变既有回放语义。

## 已知缺口

- **混合执行方多单元声明漏拦（`P11` 首轮阻断项 B2，已记录并跳过）**：在 `plugins/gemini-advisor/hooks/gemini_adapter.py:212-219,391-408` 中，`_small_edit_unit` 在冲突检查前丢弃了非 `self` 单元；当同一条 `PLANNER_RESPONSE` 正文包含 `who=codex scene=work` 或 `who=swarm` 且 `exit_plan_mode` 入参声明另一条 `who=self` 单元时，`plan-gate.py` 与交接成功后的 `edit-gate.py` 均返回 `allow`（Codex 独立终审回执 `31c80be7ed03`，模型 `gpt-6.3-astra[medium]`，`REJECT`，1 blocking / 1 suggestion，12/12 验证日志通过）。同轮非阻断建议指出 `tests/test_edit_gate.py` 与 `tests/test_plan_gate.py` 的父子完成时间取值相同，尚未覆盖父事件较晚、子消息较晚两种不对称用例（Codex 内存轨迹已核验当前实现正确）。按椰椰 2026-12-20 拍板，两项均只记录不改代码，待后续人工审查归因。
- **四空格缩进反引号围栏吞掉后续单行 `撤销 P1`**：与 CommonMark 缩进围栏规则不符，按椰椰 2026-12-19 拍板**只列不修**，留待后续观测。
- **Windows AGY Orchestrator 回合边界**：WSL 端已实机验证 `exit_plan_mode` 后不插 `USER_INPUT`，Windows CLI 与桌面端仍待落地验证或人工核验。

## 复盘与回退条件

- 观察窗口：`1.2.0` 上线后两周或累计 30 个写交付物会话，先到为准；按 `docs/agents/periodic-review.md` 第 4 方向同时读取 `PLANNER_RESPONSE` 正文与 `exit_plan_mode` 入参，抽查所在用户回合无获批表的交付物写入。
- **收紧触发条件**：复盘发现 ≥ 2 次正确性关键自写改动经无表小改通道未审提交 → 恢复提交硬拦或收紧小改准入。
- **已观察样本（2026-12-20，单次样本暂不改动）**：`848c990f`（`cc-usage`，`gemini-advisor 1.2.0`）仅在内置价格快照新增 1 条同价模型并机械同步 11 个测试版本号与 1 个单价测试（合计 13 个文件、无业务逻辑改动），全程无门禁拦截且完全满足方式 B 小改条件；主模型因涉及多文件版本号替换与快照元数据升级而保守亮出 `Plan-ID: P1`，获批后触发两轮 Codex 审查（0 缺陷 / 0 建议；首轮回执 `5dd5115bd71b` 另因 `advisor_review` 空白 `# Verification` 块误触阻断）。待观察窗累积更多样本后再评估是否补充“机械多文件同源替换可走无表小改”引导。

## 决策门核对

- 本方案涉及修改钩子公开判定行为（决策门第 3 项）、推翻 ADR 0007 决策 1 既定约束（决策门第 2 项）及放宽审查与小改验收标准（决策门第 4 项）。
- 2026-12-19 椰椰已拍板全部 6 项方向决定并批准 `P9`、`P10` 与 `P11`；已完成 `codex` `scene=plan` 盲双轨规划（`Codex: 6a69582a1de1`，模型 `gpt-6.3-astra[medium]`）、`P9` 实施与首轮 B1/B2 返工、`P10` 含 `[` 路径精确重叠修复，以及 `P11` 子代理完成时刻（仅存宿主状态）与正文混用 `exit_plan_mode` 多单元检测修复。`P11` 首轮 Codex 终审回执 `31c80be7ed03` 确认 B1 通过且 12/12 验证日志通过，报告阻断项 B2（混合执行方多单元声明漏拦）与 1 条测试建议；2026-12-20 椰椰拍板记录该情况并跳过修复，留待后续审查归因，当前进入 `1.2.0` 发布准备环节。
