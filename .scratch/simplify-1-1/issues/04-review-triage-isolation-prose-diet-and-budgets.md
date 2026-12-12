# 04：三级审查与隔离纪律、子代理默认档位、随包散文瘦身与预算收紧

Status: resolved

**前置阻塞：** 工单 03（可读车道标题、提示词直传、`review` 两轮封顶与裁决词解析）

**依据：** [总规格书](../spec.md)（实施决策 5）、[ADR 0005](../../../docs/adr/0005-simplify-routing-review-triage-and-drop-telemetry.md)（决策 5、6、7、8）

**建设内容：** 将工单 01 至 03 定型的能力与三项新编排纪律落入随包文档、中文孪生、词表与静态测试，同时按「代码优于散文」深度去重并收紧全部 13 份随包文档的字符硬预算。落地三级审查（含五类窄红线、频率检验、主代理重判与同处两轮停补分界）、蜂群与工作树反向边界及脏工作区按目标文件范围验收口径、原生 `research` 子代理默认 `Model="flash"` 与具象 `Role` 约束，并通过真实 `review` 场景抽验确认三级定级按意图生效。

## 验收标准

- [x] 完整三级审查定义（`blocking` / `suggestion` / `rare`、阻断后果清单、五类不可逆伤害窄红线、频率检验含契约点名按常见与漏跑契约验证直接定阻断、每条发现输出字段、第二轮不报新 `rare` 项）唯一完整地写入审查场景模板；主技能写出主代理重判职责、修前一句后果与频率、只看阻断返工停止、两轮封顶交用户、同处连续两轮阻断停补三选一以及交付返工 `3` 次尝试与审查 `2` 轮的区别并指向审查模板；规划门说明划清决策门第 5 项仅管实现或检查失败，不用于审查同处两轮阻断。
- [x] 随包文档明确禁止单一写入（含脏工作区，新契约目标文件无预存改动，返工除外）、事后只读评审、全量宽检查、串行收尾或几分钟小修新建工作树或新开蜂群 `share` 工作者；写明并发隔离固定槽位命名（`wt-1`、`wt-2`）与同任务内复位复用步骤（保存回执日志、删待处理规格、`git reset --hard` 与不带 `-x` 的 `git clean -fd`）；写明脏工作区按契约 `Files` 路径范围核对差异，不轻信整目录 `changed_files` 与 `no_diff`。
- [x] 判断卡与主技能约定常规宽读取与核对派 `invoke_subagent(TypeName="research")` 时显式传 `Model="flash"`，深度跨模块分析才用 `pro` 或 `inherit`，避免 `flash_lite`，并要求 `Role` 写明具体任务意图。
- [x] 按「代码优于散文」完成深度瘦身：删除路由档案 `Declared assumptions` 与续用窗口来历句；五项决策门清单以判断卡为唯一完整出处，主技能改为指针，规划门只留阶段拆分与增量规则；删去跨文件重复的 `Unit:` 教学示例、拨盘复述、已被 MCP 结构与回执覆盖的参数/错误码/退出码静态穷举，以及前缀与场景模板重叠句。
- [x] 全部 13 份随包英文 Markdown 均已同步对应的中文孪生，且同步更新仓库说明、词表与代理规则（移除已删除的台账与审计描述，补齐新术语）。
- [x] 上下文预算测试纳入全部 13 份随包文档（含前缀与四份场景模板），硬上限紧贴裁剪后实测值且总字符数 `≤ 17,000`；一致性测试调整为守卫单一事实源、跨文件指针与 `Unit:` 示例合法性；随包文案校验、中文镜像校验、预算测试与严格插件校验全部通过。
- [x] 执行一次真实 `review` 场景抽验（喂入含罕见边界样本与不可逆红线样本），确认输出能按三级规则区分 `blocking`、`suggestion`、`rare` 并附带真实用户后果与频率说明，将结果记录在 `## Comments`。

## Comments

- **2026-12-12（文档、孪生与静态校验）**：通过 Codex `scene=work`（回执 `57d555252f3f3e0f91e54d9a720a45607d660abe7d30e8dc9f334d3fb759d3b0`，会话 `01a26be0-823a-7390-8bd9-922103e5f6a4`）完成 13 份随包英文文档、13 份中文孪生、`README.md`、`CONTEXT.md`、`AGENTS.md`、`tests/test_context_budget.py` 与 `tests/test_gate_list_parity.py`。
  - **实测字符预算**：13 份随包文档总计 `15,665 / 17,000` 字符（降幅 38.1%），分项为 `rules/AGENTS.md` `527/530`、`delegation-card.md` `1,941/1,950`、`SKILL.md` `3,760/3,760`、`routing-profile.md` `1,184/1,190`、`runners.md` `2,162/2,170`、`plan-gate.md` `1,338/1,340`、`lanes-swarm.md` `1,417/1,420`、`lane-preamble.md` `368/370`、`lane-preamble-report.md` `275/280`、`scenes/plan.md` `451/460`、`scenes/check.md` `463/470`、`scenes/work.md` `333/340`、`scenes/review.md` `1,446/1,450`。
  - **验证通过**：`agy plugin validate plugins/gemini-advisor --strict --json`（`findings: []`）、`test_zh_mirror.py`（13/13）、`test_shipped_wording.py`（47/47）、`test_context_budget.py`（13/13）、`test_gate_list_parity.py`（4/4）、`test_runner_contract.py`、`test_session_start.py`、`test_plan_gate.py` 全部退出码 `0`。
- **2026-12-12（真实 `review` 三级定级抽验）**：通过仓库新版 `scripts/dispatch.mjs`（回执 `6baccd20a7c8110f348827b195d22150e1be3c9dfd468f9ad481e1a91fb1d8c2`，会话 `01a26be6-0cab-74c0-b888-190d7ba43761`）对含认证绕过、1969 年前置时钟叠加缺失环境变量崩溃与参数命名建议的合成差异运行真实 `review`：
  - 返回 `verdict: "REJECT"`、`blocking_count: 1`、`suggestion_count: 1`（`Rare` 未污染计数），准确将空令牌绕过签名校验归为 `Blocking`（注明 `common` 与认证绕过红线）、参数缩写归为 `Suggestion`、极端时钟加环境变量缺失归为 `Rare`（注明 `rare` 与具体用户后果），且 `~/.gemini-advisor/telemetry.jsonl` 未新增任何遥测记录。
