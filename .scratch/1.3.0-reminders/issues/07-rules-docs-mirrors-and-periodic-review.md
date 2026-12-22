# 07 — 更新规则、随包文档、中文孪生、复盘指南与文档测试

Status: resolved

Dependencies: 02, 05, 06

Files:
- `plugins/gemini-advisor/rules/AGENTS.md`（更新）
- `plugins/gemini-advisor/skills/orchestration/delegation-card.md`（更新）
- `plugins/gemini-advisor/skills/orchestration/SKILL.md`（更新）
- `plugins/gemini-advisor/skills/orchestration/plan-gate.md`（更新，保留文件名）
- `plugins/gemini-advisor/skills/orchestration/runners.md`（更新）
- `plugins/gemini-advisor/skills/orchestration/lanes-swarm.md`（更新）
- `plugins/gemini-advisor/skills/orchestration/routing-profile.md`（更新）
- `plugins/gemini-advisor/skills/orchestration/lane-preamble.md`（更新）
- `plugins/gemini-advisor/skills/orchestration/lane-preamble-report.md`（更新）
- `docs/zh/**`（一一同步上述全部运行时 `.md` 孪生）
- `CONTEXT.md`（更新）
- `AGENTS.md`（更新）
- `README.md`（更新）
- `docs/agents/periodic-review.md`（更新）
- `docs/agents/plugin-release.md`（更新）
- `tests/test_context_budget.py`（更新）
- `tests/test_gate_list_parity.py`（更新）
- `tests/test_shipped_wording.py`（复核并按需更新）
- `tests/test_zh_mirror.py`（复核通过）

## Objective

将全部随包规则、中文孪生、仓库文档与定期复盘提示词对齐到 1.3.0 语义（提醒一次不硬拦、`ask_question` 拍板、风险触发评审、三场景、三类拒绝、三项交回），并同步更新文档测试。

## Requirements

1. **随包文档核心口径**：
   - `rules/AGENTS.md`：精简为提醒式常驻规则，不再要求回复 `批准 P<n>` 才能改文件或强制对面厂商审查闭环。
   - `delegation-card.md`：说明判断行面向用户且非前提；说明两种一次性提醒的读法（改派或一句话说明后继续，无需补写判断行）；保留五项决策门、无依赖调研并发 `research`、不相交后端并发 `scene=work` 与两条覆写原话；明确用户在本会话或仓库指令文件写明的分工声明（含免审要求）压过默认规则；明确跨厂商评审仅在用户点名时必须。
   - `SKILL.md` / `plan-gate.md`：方案拍板走宿主 `ask_question` 选择题（打字由主代理读语义：撤销先停动作，否定/条件/存疑先复述确认）；盲双轨改为可选且取消四栏标题/`Codex:` 哈希强检；评审按风险触发（日常改动主代理读差异；用户要求或现有检查排不掉高代价错误时请独立读者；用户点名跨厂商而车道不可用时停下告知）；交回分开说明运行状态、验证结果、评审判词；两次失败诊断说明通过 `plan` 只读契约或只读子代理携带两次失败证据完成。
   - `routing-profile.md`：仅留 `plan`、`work`、`review` 三行（声明日期更新至 `2026-12-22`），去掉 `escalate_reason` 说明，保留 `1 hour` 续用窗口声明（注记由主代理遵循，运行器不拒）。
   - `runners.md`：更新为三类拒绝、宽松规范化、报告类不执行验证命令、`review` 省略 `files` 回退整树差异、删除 7 个旧字段与 `escalated`、30 天保留期、三项摘要、不再强制 1 小时续用拒绝和硬轮次上限。
   - `lanes-swarm.md`：去掉旧门禁闭环表述，保留并发写入隔离与合入后验收规范。
   - 保持 `test_shipped_wording.py` 纪律：随包文本只陈述当前生效规则与事实，不写历史演变、不出现旧仓名或状态目录字面量、模型与拨盘保持规范记法。
2. **中文孪生同步**：上述每份 `plugins/gemini-advisor/**/*.md` 的改动同步更新到 `docs/zh/**` 同相对路径。
3. **协调件与维护文档**：
   - `CONTEXT.md`：新增「判断行提醒」「收尾提醒」；把旧门禁术语（`plan gate`、`edit gate`、`command gate`、`receipt gate`、`check` 场景、7 个删除字段等）移入对应 `_Avoid_`；改写「决策类型门」「三场景」「盲双轨」「续用窗口」「版本说明书」等词条。
   - `AGENTS.md`：同步 1.3.0 委派边界与审查口径（去除硬门禁、旧口令与旧测试描述）。
   - `README.md`：更新功能说明、三场景表格、三钩子说明、安装与测试命令。
   - `docs/agents/periodic-review.md`：增加 1.3.0 发布后 14 天观察窗口径（用户明确要求与执行不符次数、该审未审造成后果案例、明显选错型号/强度次数、两类提醒在原始轨迹中的识别前缀及发出/改派或处理/照旧继续/未知计数、`who=self` 占比），去掉旧硬门禁及方式 B 观察项。
   - `docs/agents/plugin-release.md`：更新第 1b 节验证命令清单为 1.3.0 测试集合。
4. **文档测试更新**：
   - `tests/test_context_budget.py`：移除 `scenes/check.md` 上限条目，核对各文件与总预算 `<= 17000`。
   - `tests/test_gate_list_parity.py`：移除对 `plan-gate.py`、`gemini_adapter.py` 与旧强制闭环文案的断言，改为校验 `delegation-card.md`、`SKILL.md`、`plan-gate.md` 与中文孪生间的五项决策门、提醒前缀、三场景分离与 `Unit:` 示例合法性。

## Verification

- `python3 tests/test_zh_mirror.py`
- `python3 tests/test_shipped_wording.py`
- `python3 tests/test_context_budget.py`
- `python3 tests/test_gate_list_parity.py`

## Comments

- 2026-12-22：随 `.scratch/1.3.0-reminders/spec.md` 创建，等待批准。
- 2026-12-22：完成全部随包文档收紧至原单文件上限内（总计 `14720/17000` 字符）、12 份中文孪生同步、协调件更新及文档测试适配；`test_zh_mirror.py`、`test_shipped_wording.py`、`test_context_budget.py`、`test_gate_list_parity.py`、`test_routing_defaults.py` 全部通过。
