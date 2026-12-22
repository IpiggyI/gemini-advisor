# 0010 — 代码优于散文、文字自检体系、预设下调上限与说明书可见表格基线

- **Status**: accepted（2026-12-22 椰椰补充文字自检要求，并经选择题确认随 1.3.0 一并落盘首轮去复述裁剪、下调上限、`README.md` 上限、文档卫生测试、会话残留审计指南与可见表格版式版本说明书）
- **Date**: 2026-12-22
- **影响范围**:
  - 随包文档与中文孪生：`plugins/gemini-advisor/rules/AGENTS.md`、`skills/orchestration/{delegation-card,SKILL,plan-gate,runners,lanes-swarm}.md` 与对应 `docs/zh/**`；`README.md`。
  - 维护文档与规范：`docs/agents/session-residue-audit.md`（新建）、`docs/agents/plugin-release.md`、`docs/agents/periodic-review.md`、`AGENTS.md`、`CONTEXT.md`。
  - 版本说明书与测试：`docs/manuals/1.3.0.html`、`tests/test_context_budget.py`、`tests/test_doc_hygiene.py`（新建）、`tests/test_gate_list_parity.py`。
  - 历史规格规范化：`.scratch/light-gate-1-2/spec.md`、`.scratch/review-triage-path-b/spec.md`。
- **关联**: 接续 [ADR 0009](0009-reminders-not-refusals-and-surface-alignment.md)（1.3.0 一次性提醒与功能面收缩）；参照相邻仓库 `fable-advisor` ADR 0044 决策 1、8 与 ADR 0053。任务件见 [`.scratch/1.3.0-reminders/spec.md`](../../.scratch/1.3.0-reminders/spec.md)。

## 背景

1. 近期多个迭代集中于插件逻辑与钩子重构，未专门做文字自检。1.3.0 初稿虽低于旧总上限 17,000，但多条规则在 `rules/AGENTS.md`、`delegation-card.md`、`SKILL.md` 与 `plan-gate.md` 间重复书写。
2. `runners.md` 仍手写已被代码校验与 `--help` 接管的参数细节；第 6 阶段 Codex 审查（回执 `681830483174`）发现多处手写细节与源码行为不一致。
3. 此前版本说明书将常查信息（钩子、路由表、拒绝与宽松边界）藏在下拉试算与折叠抽屉中，增加了查阅点击成本，并罗列了易随源码漂移的键名与行号锚点。

## 决策

1. **代码优于散文与第 3 层散文验收豁免**
   - 确定性参数校验、运行标记、报告类跳过验证说明及低频异常处置统一由代码、报错信息、回执摘要或 `--help` 表达，静态散文不预先穷举代码分支。
   - 运行时文字面向执行模型，删去无操作后果的铺垫、同仓复述与字面自明字段解说。
   - 第 3 层散文审查（含跨厂商审查）仅核对两件事：未写进代码的判断规则是否准确；已写出的引用是否与代码一致。「静态文字未穷举代码分支」不判为 `Blocking`。

2. **每条规则只留一处（归属表）**

   按读者在何时需要该规则决定唯一归属，其他文件只留简短指向，不删规则本身：

   | 规则主题 | 唯一归属文件 | 其他文件处理 |
   |---|---|---|
   | 单元归属格式、提醒读法、`research`/异步 `scene=work` 默认、五项决策门、小改豁免、用户声明与两条覆写原话 | `skills/orchestration/delegation-card.md` | `rules/AGENTS.md`、`SKILL.md`、`plan-gate.md` 只留指向 |
   | `ask_question` 审批触发条件、打字回复语义（撤销先停、否定/条件/存疑先复述）、盲双轨可选、四类高代价错误与跨厂商闭环规则 | `skills/orchestration/plan-gate.md` | `delegation-card.md`、`rules/AGENTS.md`、`SKILL.md` 只留指向 |
   | 四阶段流程、五项契约字段、3 次尝试目标、三级验收、三段交回与审查定级/两轮停补规则 | `skills/orchestration/SKILL.md` | 细则仍指向 `scenes/review.md` 与 `plan-gate.md` |
   | MCP/CLI 调用入口、`--force` 覆盖冷却、`work` 省 `verification` 静默报 `none_unverified`、报告类勿传 `verification` 与非 Git 哈希验收 | `skills/orchestration/runners.md` | 参数细节、拒绝列表与诊断交由 `--help` 及运行时报错/警告表达 |
   | 并发隔离条件与工作树槽位 `wt-1`/`wt-2` | `skills/orchestration/lanes-swarm.md` | 其他文件只留指向 |
   | 场景拨盘默认值、Gemini 评审拨盘与 1 小时续用窗口 | `skills/orchestration/routing-profile.md`（并由场景模板 frontmatter 与 `tests/test_routing_defaults.py` 校验） | 其他文件不写型号表与续用窗口 |
   | 发现分级（`Blocking`、`Suggestion`、`Rare`）与续审规则 | `skills/orchestration/scenes/review.md` | `SKILL.md` 只留指向与一句话后果/频率要求 |

   `rules/AGENTS.md` 在 `SessionStart` 钩子不可用或判断卡滑出上下文时提供常驻兜底，因此有意保留三行极简指向（归属说明、并发 `research`/`scene=work` 与 `swarm` 入口），不承载细则复述。

3. **上限先定、再裁剪（含 `README.md`）**

   在裁剪开始前先将新上限写入 `tests/test_context_budget.py`；严禁按实测结果反推放宽。若守住某上限必须删掉一条独立规则，须按放宽验收标准交椰椰决定。

   | 文件 | 原上限 | 首轮上限 | 深度裁剪后上限 |
   |---|---:|---:|---:|
   | `rules/AGENTS.md` | 600 | 500 | 400 |
   | `skills/orchestration/delegation-card.md` | 1,950 | 1,650 | 1,550 |
   | `skills/orchestration/SKILL.md` | 3,820 | 3,100 | 2,350 |
   | `skills/orchestration/routing-profile.md` | 1,190 | 1,100 | 1,100 |
   | `skills/orchestration/runners.md` | 2,170 | 1,850 | 1,200 |
   | `skills/orchestration/plan-gate.md` | 1,608 | 1,500 | 1,150 |
   | `skills/orchestration/lanes-swarm.md` | 1,420 | 1,380 | 1,300 |
   | `skills/orchestration/lane-preamble.md` | 370 | 370 | 370 |
   | `skills/orchestration/lane-preamble-report.md` | 280 | 280 | 280 |
   | `skills/orchestration/scenes/plan.md` | 460 | 430 | 430 |
   | `skills/orchestration/scenes/work.md` | 340 | 340 | 340 |
   | `skills/orchestration/scenes/review.md` | 1,450 | 1,450 | 1,450 |
   | 随包 Markdown 总预算 | 17,000 | 14,000 | 12,000 |
   | `README.md`（独立检查，不计入随包总预算） | 无 | 9,000 | 9,000 |

4. **会话残留审计指南与仓库文档卫生测试**
   - 新增 `docs/agents/session-residue-audit.md`：按「真实性」与「归属层」两条轴识别并处置七类会话残留，否定句与禁令必须回答「阻止哪个有真实代价的错误动作」。
   - 新增 `tests/test_doc_hygiene.py`：校验 `.scratch/<slug>/` 目录命名、`spec.md` 首个 `## ` 前的规范 `Status:` 行且不重复、禁止在 `.scratch/` 跟踪附件、以及仓库入口文档与手册中的相对链接有效；自带单元测试。同时规范化历史规格 `.scratch/light-gate-1-2/spec.md` 与 `.scratch/review-triage-path-b/spec.md`。

5. **版本说明书采用可见表格基线**
   - 常查内容（判断卡摘要、三钩子与两次提醒、五项决策门与评审触发、三场景拨盘、三类拒绝与宽松执行、三项结果分离、预算条、定期复盘与删除迁移）一律用直接可见表格展示，删除下拉试算控件。
   - 每节至多保留一个折叠区，仅放低频边界说明；不罗列详尽规格/回执键名清单，不写易漂移的源码 `:line` 行号锚点（写文件名即可）。
   - `docs/manuals/1.3.0.html` 作为后续版本说明书模板，同步更新 `docs/agents/plugin-release.md`。

## 未采纳

- **给 `docs/zh/` 单独设定字符上限**：中文孪生与英文源逐段对应，英文受限时中文同步收敛，且不随插件发布。
- **删减独立规则来压缩字符数**：属于放宽或改变行为，未获单独拍板前不执行。
- **忽略历史规格让文档卫生测试留白名单**：直接补齐两份 1.2.0 规格的 `Status: resolved`，测试保持零豁免。

## 复盘条件

- 某个上限必须删除独立规则才守得住 → 按决策类型门交椰椰拍板，不得私自调高上限。
- 主代理因规则只写在另一份文件里而漏做 ≥ 1 例 → 将该条规则放回它被读取的位置，并核查是否需要缩短指向语。
- 椰椰在阅读新版本说明书时仍需反复点开折叠区才能看懂一节 → 重议决策 5。
