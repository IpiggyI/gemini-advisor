# 05 — 精简文档架构、情景模板、兜底规则、中文孪生与上下文预算门禁

Status: resolved

依据：[ADR 0004](../../../docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md) 决策 1、2、3、8、10；规范：`AGENTS.md`「Wording of shipped text」「Chinese mirror of runtime docs」「Canonical notation」。

## 目标

按「意图能写成代码的不写散文」与「按需披露 + 硬字符上限」重写全部随包规则、技能、场景模板及双语文档；完成 `CONTEXT.md`、`AGENTS.md`、`README.md` 与 `plugin.json` 元数据同步，并新增 `test_context_budget.py` 与 `test_gate_list_parity.py` 锁定所有边界。

## 文件范围

- 新增（含 `docs/zh/` 对应孪生）：
  - `plugins/gemini-advisor/rules/AGENTS.md`
  - `plugins/gemini-advisor/skills/orchestration/delegation-card.md`
  - `plugins/gemini-advisor/skills/orchestration/plan-gate.md`
  - `plugins/gemini-advisor/skills/orchestration/lanes-swarm.md`
  - `plugins/gemini-advisor/skills/orchestration/scenes/{plan,check,work,review}.md`
  - `tests/test_context_budget.py`
  - `tests/test_gate_list_parity.py`
- 修改（含 `docs/zh/` 对应孪生）：
  - `plugins/gemini-advisor/skills/orchestration/SKILL.md`
  - `plugins/gemini-advisor/skills/orchestration/runners.md`
  - `plugins/gemini-advisor/skills/orchestration/lane-preamble.md`
  - `plugins/gemini-advisor/skills/orchestration/lane-preamble-report.md`
  - `plugins/gemini-advisor/plugin.json`（仅更新 `description` 与 `suggestedPrompts`；**本工单不修改 `version`**）
  - `README.md`、`CONTEXT.md`、`AGENTS.md`
  - `tests/test_shipped_wording.py`、`tests/test_zh_mirror.py`
- 删除（含 `docs/zh/` 对应孪生）：
  - `plugins/gemini-advisor/skills/orchestration/lanes-agy.md`（及 `docs/zh/skills/orchestration/lanes-agy.md`）

## 预算硬上限（须在修改散文前先写入 `tests/test_context_budget.py`）

| 文件 | 字符上限 |
|---|---:|
| `plugins/gemini-advisor/rules/AGENTS.md` | `800` |
| `plugins/gemini-advisor/skills/orchestration/delegation-card.md` | `3,000` |
| `plugins/gemini-advisor/skills/orchestration/SKILL.md` | `10,000` |
| `plugins/gemini-advisor/skills/orchestration/routing-profile.md` | `3,500` |
| `plugins/gemini-advisor/skills/orchestration/runners.md` | `9,000` |
| `plugins/gemini-advisor/skills/orchestration/plan-gate.md` | `4,500` |
| `plugins/gemini-advisor/skills/orchestration/lanes-swarm.md` | `4,000` |

## 核心内容要点

1. **`rules/AGENTS.md`（≤ 800 字符）：** 常驻 3 条最小纪律，提示写 `Unit:` 行再写码、独立后端/跨厂验收调用 `advisor_dispatch` / `advisor_review`（非默认全自写）、仅 2+ 独立并行可写模块才按需启用 `swarm`。
2. **`delegation-card.md`（≤ 3,000 字符）：**
   - 逐单元判断 + `Unit: <名称> who=<self|research|swarm|codex> [scene=<plan|check|work|review>] basis=<依据>`；
   - 三条委派默认（独立后端接口定死 → `codex` `work`；宽读取 → 原生 `invoke_subagent(research)`；2+ 不重叠独立可写模块 → 条件显式授权原生 `swarm` 或多隔离工作区，轻量壳 worker 建议用 `gemini-4-hydrogen`）；
   - 拍板触发句（新功能、跨两模块+ 或需派 `codex` `work` 时先发带 `Unit:` 分工表方案待拍板，细则读 `plan-gate.md`）；
   - 决策类型门 5 项清单与琐碎改值排除；
   - 正确性关键自改走 `advisor_review`（第 3 层以插件回执为准）；
   - 两条显式声明原话（`orchestrate throughout` / `do it yourself this time`）。
3. **`SKILL.md`（≤ 10,000 字符）：** 合并四阶段泳道协同、五段交付契约、1 小时续用窗口与 3 次尝试返工上限、三层验收（不重跑运行器已通过测试）、以及按需指针（`plan-gate.md`、`lanes-swarm.md`、`runners.md`、`routing-profile.md`）。彻底移除「姿态/架构师」、三角色三档填充表与 `Route:` 语法。
4. **`plan-gate.md`（≤ 4,500 字符）：** 规划期/执行期决策类型门二分（规划三项走盲双轨 + 代码核验四栏合并 + `Plan: complex` + `Codex: <hash>`；执行中途放宽验收交用户、两次失败派 `codex` `check`）、规划阶段禁调 `scene="work"`、普通方案在 `Orchestrator` 下先待拍板再 `exit_plan_mode`。
5. **`lanes-swarm.md`（≤ 4,000 字符）：** 说明何时自主启动 `swarm`（与单流 `Orchestrator` 和 `research` 边界）、写 `plan.json` 点亮 Swarm Overview、`workspace: "share"` 合并提交先于 `kill`、子 worker 通过 CLI 调用 `dispatch.mjs`（因屏蔽 MCP）、以及合入后 `@coordinator` 调 `advisor_review` 闭环。
6. **`runners.md`（≤ 9,000 字符）与 `scenes/{plan,check,work,review}.md`：** 聚焦 `advisor_dispatch` / `advisor_review` / `advisor_status` / `advisor_doctor` 薄 MCP、CLI `dispatch.mjs` 与 `wait-receipt.mjs`（`WaitMsBeforeAsync: 500`）双模用法、`--images` 传图、回执判定、1 小时续用与 4 份带防发散条款的场景模板；删除已被钩子/运行器报错覆盖的静态细则。
7. **`CONTEXT.md`、`AGENTS.md`、`test_shipped_wording.py` 与 `test_gate_list_parity.py`：**
   - `CONTEXT.md` 更新词汇表，将「姿态」「架构师」「route gate」「explorer」「worker」「advisor」旧角色池三档词归入对应 `_Avoid_` 或新词条，增补「薄 MCP 服务」「`command gate`」「`plan gate`」「`edit gate`」「Codex 四场景」「`Unit:` 行」。
   - `AGENTS.md` 更新文档孪生与产物边界说明。
   - `test_shipped_wording.py` 适配新锚定集合（保留规范记法检查与防历史漏词检查；检查 `rules/AGENTS.md` 等新文件也全部合规）。
   - `test_gate_list_parity.py` 校验 `delegation-card.md` 与 `SKILL.md` / `plan-gate.md` 的决策类型门 5 项清单与 `Unit:` 语法完全一致。

## 约束

- 遵循 `AGENTS.md`「Wording of shipped text」：随包文本只写生效规则与现状事实，不写演变史或自我解释；历史与取舍留在 ADR 0004 与 `CONTEXT.md`。
- 所有随包 `.md` 文件必须在本工单内同步写出对应 `docs/zh/**` 中文孪生并通过 `test_zh_mirror.py`。
- 遵循规范模型记法：`gpt-6.3-astra`、`gemini-4-hydrogen`（如 `gemini-4-hydrogen[high]`），不得出现 `Route:` 遗产与禁用旧词。

## 验收标准

- `python3 tests/test_context_budget.py` PASS（7 份随包文件均低于硬上限）。
- `python3 tests/test_gate_list_parity.py` PASS。
- `python3 tests/test_zh_mirror.py` PASS。
- `python3 tests/test_shipped_wording.py` PASS。
- `agy plugin validate plugins/gemini-advisor --strict --json` 退出码 `0`（仅允许 `note` 或零 finding，不允许 warning/error）。
- 英文核心准则与代码/模板均经 `codex` `review` 场景第 3 层跨厂商验收通过。

## 依赖

- 前置：[工单 02](02-runner-common-codex-dispatch-and-mcp.md)、[工单 03](03-hooks-session-edit-plan-command-receipt.md)。

## Comments

- **2026-12-12 里程碑 3 验收完成：**
  - `python3 tests/test_context_budget.py`：`7/7 passed`（`rules/AGENTS.md` `695/800`、`delegation-card.md` `2458/3000`、`SKILL.md` `6337/10000`、`routing-profile.md` `2067/3500`、`runners.md` `4325/9000`、`plan-gate.md` `2237/4500`、`lanes-swarm.md` `2298/4000`）。
  - `python3 tests/test_gate_list_parity.py`：PASS（含 5 项决策门逐行权限绑定、`Plan: complex` 四栏与 `unit_rules.py` 校验）。
  - `python3 tests/test_zh_mirror.py`：`13/13 passed`（全部随包 `.md` 与 `docs/zh/**` 一一对应）。
  - `python3 tests/test_shipped_wording.py`：`50/50 passed`。
  - `agy plugin validate plugins/gemini-advisor --strict --json`（WSL 与 Windows 原生暂存）：均退出码 `0`、`findings: []`（`hooks: 5`、`mcpServers: 1`、`rules: 1`、`skills: 1`）。
  - 第 3 层 `codex` `review` 三轮追溯（同会话 `01a26a50-c84b-7fe3-bafb-a902ca1354d7`）：
    - 第 1 轮 `2569835ab19055ffd3554909d620000ecdd5ef962645f114aabf7e4271ddbc39`：`REJECT`（`15 blocking`、`3 suggestion`）-> 已全部修复 15 项阻断与 2 项建议。
    - 第 2 轮 `bb418abc8294e2e8828c9e9c3b57d84015a14a36e5c2bff2ba43e5fe3d46e4c1`：`REJECT`（`11 blocking`、`3 suggestion`）-> 已全部修复 11 项阻断与 2 项建议。
    - 第 3 轮 `8a1cc5cf7ead4bf83fdc7ab3718c5b5e59dccf195d98e45ae949524b3d5fd26c`（第 3 次返工上限）：`REJECT`（`4 blocking`、`1 suggestion`）-> 已修复余留 4 项阻断（预校验数字标题防临时差异泄漏、`normalizeSpec` 前读取原目标做受控清理、严格首行单词元裁决、`command-gate` `#` 注释分词、空活跃名单按 `--all-transcripts` 门控）及同步截止预算建议，随后重跑 WSL 全量 16 套件（`task-896`）、`audit-telemetry.py`（`0.085s`）与 Windows 原生全量（`task-901`）全部通过；`run-hook.cmd` 有意保留直接进 Python（规避 Windows `cmd.exe` 多行 JSON 引用风险）。
