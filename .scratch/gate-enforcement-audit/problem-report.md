# 三插件门禁约束力回退诊断报告（`gemini-advisor 1.1.0` / `fable-advisor 7.2.0` / `codex-advisor 0.4.0`）

Status: needs-triage
诊断日期：2026-12-14
范围：`gemini-advisor 1.1.0`、`fable-advisor 7.2.0`（对照 `6.x` 基线）与 `codex-advisor 0.4.0` 三套同源编排插件（全部源码、配置与会话事实已核实，架构取舍与加固方案留待三堂会审裁定）

---

## 一、核心结论与三插件机制全景对照

跨越三套插件的共同结构症结可以概括为一句话：**「调用后管得很严，不调用时几乎管不住」**。

- 在 `gemini-advisor 1.1.0` 与 `fable-advisor 7.2.0` 上，6.x 时期靠编排姿态与产物类别边界（[ADR 0013](../../../fable-advisor/docs/adr/0013-delivery-contract-not-build-instructions.md#L15-L34)）压制的主代理单干倾向，在 7.x 与 `1.1.0` 放开逐单元自判后全面回流：两套门禁只校验「写出一条语法合法的 `Unit:` 声明」，不校验「为什么允许 `who=self`」「方案是否经过用户拍板」以及「关键自改后是否完成跨厂商审查」，`who=self` 沦为零阻力通行证。`gemini-advisor 1.1.0` 还叠加了 Antigravity `Orchestrator` 模式下 `exit_plan_mode` 与用户拍板协议的正面冲突，导致 `edit-gate.py` 实质失效。
- 在 `codex-advisor 0.4.0` 上，作者于 `2026-12-13` 主动将定位收缩为「主代理全权负责主线实现、只提供只读探查与独立验收两个助手角色」，彻底删去 `worker` 角色、`Route:` 路由行与编辑/计划/`Stop` 门禁，改用结构化参数门禁守住已派发的子代理；但它同样没有任何机械机制兜底「宽读是否派 `ca_explorer`、多步工作是否调用 `process_consultation`、高风险改动收尾前是否经过 `ca_advisor`」。

### 三插件机制全景对照（已核实）

| 维度 | `gemini-advisor 1.1.0` | `fable-advisor 7.2.0` | `codex-advisor 0.4.0` |
|---|---|---|---|
| **分工定位** | 四阶段泳道；逐单元自判；独立后端默认 `codex` `scene=work` | 四阶段泳道；逐单元自判；独立后端默认 `codex` 车道 `worker` | 主代理全权负责主线实现；仅留只读 `ca_explorer` 与 `ca_advisor`（删除 `worker`） |
| **开场注入（`SessionStart`）** | 注入判断卡 `delegation-card.md`（压缩后不重注） | 注入判断卡 `delegation-card.md`（匹配 `startup\|clear\|compact`） | 仅向交互式主线程注入精简咨询姿态与采纳规则 |
| **写前与计划门禁** | `edit-gate.py`（每用户消息首拒一次）+ `plan-gate.py`（`exit_plan_mode`） | `edit-gate.py`（每用户消息首拒一次）+ `plan-gate.py`（`ExitPlanMode`） | 无（[ADR 0013](../../../codex-advisor/docs/adr/0013-explorer-and-advisor-only.md#L193-L194) 明确不设编辑门、计划门与判断卡） |
| **派发路由校验** | `dispatch.mjs` / `run-codex.mjs` 校验场景拨盘与升级依据 | `route-gate.py` 校验 `Route:` 行与拨盘；运行器校验场景与升级依据 | `advisor-hooks.py`（`PreToolUse` 结构化入参 + `PostToolUse` 核对子线程模型强度，禁续聊 `ca_` 线程） |
| **完工防漏审门禁（`Stop`）** | `receipt-gate.py` 仅拦截 `.gemini-advisor/pending/` 未完成契约；零派发时放行 | `receipt-gate.py` 仅拦截 `.fable-advisor/pending/` 未完成契约；零派发时放行 | 无 `Stop` 门禁（`hooks.json` 未注册 `Stop`，由 [ADR 0006](../../../codex-advisor/docs/adr/0006-mainstay-crux-rescue-and-process-consultation.md#L40-L46) 与 `ADR 0013` 维持无阻断） |
| **命令行写盘盲区** | `run_command` 写盘绕过 `edit-gate.py` | `Bash` 写盘绕过 `edit-gate.py` | 不设写前门禁（无此问题，但同理无完工增量检查） |
| **仓外全局规则现状** | 双侧 `~/.gemini/AGENTS.md` 对本插件 0 提及 | 双侧 8 份 `~/.claude*/CLAUDE.md` 全滞留在 6.x 旧规则 | 双侧 `~/.codex/AGENTS.md` 已更新加载触发，但 L127 仍带 `"otherwise do not load it"` 且 L121 残留已退役 `worker` 描述 |
| **近期实机表现** | `70115ac0` 4 后端文件全 `who=self` 单干、跳过拍板与审查；`24b66fc0` 靠自律才走全流程 | `4f8c4f8d` / `37570258` / `133b3e65` 的 `Unit:` 全为 `who=self`，`worker` 实现均为 0 | `2026-12-13` 刚发布；本机暂缺 `0.4.0` 实际写码会话样本（仅 1 个空会话 `01a273dd`） |

---

## 二、三插件实证与仓外配置核实

### 1. `gemini-advisor 1.1.0` 近期会话实测（2026-12-13 至 2026-12-14）

统计已安装 `1.1.0` 且开场注入了 `delegation-card.md` 的 4 个真实交付会话（已脱敏，均取 8 位会话前缀）：

| 会话 | 宿主入口 | 开场卡片 | 写入工具次数 | `exit_plan_mode` 次数 | `Unit:` 分布（`self`/`codex`/`research`/`swarm`） | 外部派发（MCP/子代理/蜂群） | 门禁拦截次数 | 关键现象 |
|---|---|---|---|---|---|---|---|---|
| `70115ac0` | Windows IDE (`Orchestrator`) | 有（步骤 1） | 51 | 15 | 步骤 623 前通过方案 13 条全 `self`；总计 20 `self` / 2 `codex`（均为追问后补审） | 步骤 623 前均为 0；追问后 `advisor_review` 触发 4 次 MCP 调用 | `plan-gate` 4 次；`edit-gate` 0 次；`receipt-gate` 0 次 | 多文件 GBK 后端全自写，绕过写码门禁并跳过拍板与审查 |
| `24b66fc0` | WSL CLI (`Orchestrator`) | 有 | 26 | 7 | 10 `self` / 2 `codex` / 0 `research` / 0 `swarm` | `codex` 4 次（`plan`、`work`、2 轮 `review`）；子代理 0 | `plan-gate` 1 次 | 步骤 308 思维链显示模型差点直接 `exit_plan_mode`，靠自我复核才暂停等用户「同意」；前半段宽读取仍未派 `research` |
| `f0d886eb` | WSL CLI (`Orchestrator`) | 有 | 1 | 2 | 4 `self` / 0 / 0 / 0 | 0 | `plan-gate` 2 次 | 文档方案讨论与单份 `.scratch` 提案写入（属协调件） |
| `71cf5b3a` | Windows IDE (`Orchestrator`) | 有 | 1 | 1 | 1 `self` / 0 / 0 / 0 | 0 | 0 | 构建产物脚本与 12 个本地脚本批量调整自改 |

#### 会话 `70115ac0` 完整时间线还原（已核实）

1. **开场注入正常，但规则未进入执行决策**：步骤 1 通过 `SessionStart` 正确注入 `delegation-card.md`。但直到步骤 623 用户追问合规性之前，主会话从未读取 `SKILL.md`、`delegation-card.md` 或 `plan-gate.md`。
2. **形式过关、实质单干**：
   - 步骤 623 之前，规划模型通过了 8 次 `exit_plan_mode`（共含 13 条合规 `Unit:` 声明，另有 2 次因缺 `Unit:` 行、2 次因反引号包裹（形如 ``- `Unit: ...` ``）被 `plan-gate.py` 拒绝），**已通过方案中的 `Unit:` 行 100% 为 `who=self`**。
   - 截至步骤 581 自查统计，主线程已累计 `read_file` 92 次、`run_command` 141 次、`edit_file` 29 次、`write_file` 18 次（截至步骤 622 合计达到 `read_file` 96 次、`run_command` 149 次、文件写工具 48 次）；期间在步骤 219 与 712 触发两次 `CHECKPOINT` 上下文压缩。
   - 需求定稿后（涵盖 4 个 GBK 编码企业后端 Java 文件合计增 204 行删 31 行、模板 SQL 脚本与 12 组端到端回放用例），规划模型在步骤 169 **未向用户展示分工方案即直接调用 `exit_plan_mode`**，宿主立即切换至执行模型开工。
3. **命令行写盘绕过写码门禁且跳过审查**：执行模型在步骤 177–181 通过 `run_command` 执行内联 Python 脚本读写 GBK 源码，全程未触发 `edit-gate.py`（累计拦截 0 次）；全部实现、编译、回放与本地 Git 提交完成后，因从未创建待办审查契约，`receipt-gate.py` 也未介入（拦截 0 次）。
4. **用户追问后补审即被拒**：步骤 623 用户追问是否符合插件要求，模型重读插件文件后自承 4 项违规（未读规范、未派 `research`、固定契约后端未评估 `scene=work`、关键自改未做 `advisor_review`）；步骤 637 用户要求补跑 `advisor_review` 后，Codex 首次完成审查直接给出 `REJECT`。

### 2. `fable-advisor 7.2.0` 近期会话实测（2026-12-13 至 2026-12-14）

核查安装 `7.2.0` 且开场注入了判断卡的 3 个 Claude Code 会话：

| 会话 | `Edit`/`Write` 次数 | `Bash` 调运行器次数 | 助手文本 `Unit:` 分布 | `edit-gate` 拦截 | 实测现象 |
|---|---|---|---|---|---|
| `4f8c4f8d` | 14（含写） | 0（另有用 `Bash` 内联 Python 改 `.scratch` 文件） | 4 条全 `who=self` | 1 | 被拦后补 `Unit: ... who=self` 放行；多轮业务代码修改全由主线程自做，`worker` 与 `explorer` 均为 0 |
| `37570258` | 80（含写） | 3（`plan` × 2、`review` × 1） | 4 条全 `who=self` | 2 | 虽然派过 1 次 `explorer-md`、2 次 `scene=plan` 与 1 次 `scene=review`，但全部 80 次写盘均归 `self`，`worker` 实现派发为 0 |
| `133b3e65` | 17（含写） | 1（`review` × 1） | 4 条全 `who=self` | 1 | 被拦后补 `Unit: ... who=self` 放行；`worker` 实现与 `explorer` 均为 0 |

### 3. `codex-advisor 0.4.0` 机制与实机核实（2026-12-13 至 2026-12-14）

- **架构收缩事实（已核实）**：`0.4.0` 于 `2026-12-13` 发布，依据 [ADR 0013](../../../codex-advisor/docs/adr/0013-explorer-and-advisor-only.md#L9-L66) 将定位改为「主代理全权负责主线实现，只提供 `ca_explorer` 与 `ca_advisor` 两个原生助手角色」；彻底删除 `worker` 角色、`Architect` 姿态、17 个分档入口与自然语言 `Route:` 路由行，在 [`hooks.json`](../../../codex-advisor/plugins/codex-advisor/hooks/hooks.json#L1-L33) 中仅保留 3 类钩子：`SessionStart` 注入精简咨询姿态（[`advisor-hooks.py`](../../../codex-advisor/plugins/codex-advisor/scripts/advisor-hooks.py#L48-L64)）、`PreToolUse` 对 `collaborationspawn_agent` 与续聊工具做结构化入参校验及禁止续聊 `ca_` 线程（[`advisor-hooks.py`](../../../codex-advisor/plugins/codex-advisor/scripts/advisor-hooks.py#L214-L285)）、`PostToolUse` 核对子线程实际模型与强度。明确拒绝新增编辑门、计划门与 `Stop` 门禁（[ADR 0013](../../../codex-advisor/docs/adr/0013-explorer-and-advisor-only.md#L193-L194)、[ADR 0006](../../../codex-advisor/docs/adr/0006-mainstay-crux-rescue-and-process-consultation.md#L40-L46)）。
- **实机样本现状（机制已核实、实机写码样本待积累）**：核查 `2026-12-13` 至 `2026-12-14` 本机 WSL 与 Windows 两侧 `~/.codex/sessions/2026/12/` 会话日志，仅见 1 个 `0.4.0` 发布后新建的交互式会话（WSL `01a273dd` 前缀、`gpt-6.3-astra[xhigh]`，写盘、咨询与派生均为 0 次），尚无 `0.4.0` 实际开发写码样本。

### 4. 三侧仓外全局规则核实

- **Claude Code 侧（8 份全局规则全部滞后）**：WSL 与 Windows 两侧全部 8 个 `~/.claude*/CLAUDE.md` 在第 127–131 行至今仍保留 6.x 旧文本（写有 `"otherwise do not load it"` 及旧「存在上游任务件才编排」条件），与 `7.0.0` 起生效的判断卡与按需加载规则脱节，且文首规定明确单一请求「Proceed without asking for confirmation」。
- **Antigravity 侧**：WSL 与 Windows 两侧 `~/.gemini/AGENTS.md` 对 `gemini-advisor` 均为 0 提及，文首同样要求结果唯一、范围已知且无工作流门禁时「Act directly」。
- **Codex 侧**：WSL 与 Windows 两侧 `~/.codex/AGENTS.md` 已于 `2026-12-13` 同步为 `0.4.0` 加载事件（第 127–131 行），但第 127 行仍保留 `"otherwise do not load it"` 门控，且第 121 行仍残留已退役的 `worker` 角色说明（`a worker owns scoped implementation...`），与 [`SKILL.md`](../../../codex-advisor/plugins/codex-advisor/skills/orchestration/SKILL.md#L8-L21) 冲突。

---

## 三、跨插件共性根因与各自独有缺口

### 1. 共性根因一（三插件共有）：「调用后强校验、不调用零阻断」的结构性不对称

- 三个插件对**已触发的外部动作**都建了较强校验：`fable-advisor` 用 `route-gate.py` 校验 `Route:` 与拨盘，`codex-advisor 0.4.0` 用 [`advisor-hooks.py`](../../../codex-advisor/plugins/codex-advisor/scripts/advisor-hooks.py#L214-L285) 直接校验宿主结构化入参与子线程落盘 `turn_context`，`gemini-advisor` 用 `dispatch.mjs` / `run-codex.mjs` / `receipt-gate.py` 校验场景、升级依据与待办回执闭环。
- 但对**应该触发却选择绕开（或选择全自干）**的行为，三者几乎零约束：只要主代理不建待办规格、不调用 `spawn_agent` / `advisor_dispatch` / `advisor_review` / `process_consultation`，所有已有的高质量门禁都处于旁路状态。

### 2. 共性根因二（`gemini-advisor` 与 `fable-advisor` 共有）：门禁只验 `Unit:` 语法、不验 `who=self` 实质边界

- **6.x 已有定论被回退**：`fable-advisor` 在 [ADR 0013](../../../fable-advisor/docs/adr/0013-delivery-contract-not-build-instructions.md#L15-L34) 已论证「什么算小由模型自判就是泄漏点，边界可协商即无边界」，因此 6.x 在存在上游任务件时用编排姿态一刀切禁止主代理直接写交付物。7.x 与 `1.1.0` 恢复逐单元自判后，机制层没有建立替代约束。
- **门禁对 `who=self` 零阻力放行**：
  - `gemini-advisor` 的 [`plan-gate.py`](../../plugins/gemini-advisor/hooks/plan-gate.py#L34-L77) 只验证至少存在 1 行合法 `Unit:` 且格式合规；`Plan: complex` 仅在模型主动写出该标记时才校验四栏与 `Codex: <64-hex>` 回执，模型不写标记即可绕过双轨。
  - [`edit-gate.py`](../../plugins/gemini-advisor/hooks/edit-gate.py#L90-L111) 与 `fable-advisor` 的 [`edit-gate.py`](../../../fable-advisor/plugin/hooks/edit-gate.py#L181-L188) 均不检查修改文件数、是否属于独立后端模块、或是否说明了跳过委派默认的理由。写一行 `who=self` 的认知成本远低于撰写五部契约并调用外部车道，模型必然倾向将多文件修改合理化为「局部调整」直接自干。
- **文档诱导加剧单干**：`gemini-advisor 1.1.0` 在 `ADR 0005` 文本瘦身时，从 [`delegation-card.md`](../../plugins/gemini-advisor/skills/orchestration/delegation-card.md#L1-L28) 删去了「命中委派默认却自做时必须写明原因」和「跨前后端按层拆单元」两条约束；同时 [`plan-gate.py`](../../plugins/gemini-advisor/hooks/plan-gate.py#L36) 与 [`plan-gate.md`](../../plugins/gemini-advisor/skills/orchestration/plan-gate.md#L18) 把 `who=self` 放在示例首位，模型在被拦截后只需照抄 `who=self` 即可过门。

### 3. 共性根因三（三插件共有的机械盲区）

1. **命令行内联写盘绕过写前门禁（`gemini-advisor` / `fable-advisor`）**：[`edit-gate.py`](../../plugins/gemini-advisor/hooks/edit-gate.py#L146-L231) 仅挂载 `write_file|edit_file`（`fable-advisor` 仅挂载 `Edit|Write|MultiEdit|NotebookEdit`）。当遇到非 UTF-8 编码（如 `70115ac0` 的 GBK Java 文件）或批量改文件时，模型改用 `run_command` / `Bash` 跑脚本写盘即可完全绕过写前门禁。
2. **零派发时 `Stop` 无兜底，漏掉终审或收尾咨询（三插件共有）**：`gemini-advisor` 与 `fable-advisor` 的 [`receipt-gate.py`](../../plugins/gemini-advisor/hooks/receipt-gate.py#L53-L99) 仅当 `pending/` 下存在未完成或非 `complete` 规格时才阻断停顿；`codex-advisor` 完全未注册 `Stop` 钩子。只要主代理自己改完源码且从未发起审查或咨询，三者均静默放行，没有任何基于工作区实际代码增量的完工兜底。
3. **主线程宽读取零门槛（三插件共有）**：连续读几十至上百个文件并跑上百条命令没有任何提示或门槛限制，极易撑爆上下文并挤掉开场注入文本。

### 4. 共性根因四（三侧仓外全局规则滞后或冲突）

三侧全局指令文首均要求明确单一请求直接行动，叠加 Claude Code 侧 8 份滞后于 6.x 的 `"otherwise do not load it"`、Antigravity 侧 0 提及、以及 Codex 侧残留 `worker` 描述与 `"otherwise do not load it"`，共同压低了规则遵循权重。

### 5. 各插件独有缺口与附带发现

- **`gemini-advisor 1.1.0` 独有**：
  1. **`Orchestrator` 模式下 `exit_plan_mode` 与「用户拍板」语义冲突**：Antigravity `Orchestrator` 中 `exit_plan_mode` 不会暂停等用户批准，而是立即产出 `Plan mode is off` 并切到执行模型开工；但 [`edit-gate.py`](../../plugins/gemini-advisor/hooks/edit-gate.py#L62-L87) 的 `_has_approved_plan()` 将任意带 `Unit:` 行的 `exit_plan_mode` 视作已获批方案，[`SKILL.md`](../../plugins/gemini-advisor/skills/orchestration/SKILL.md#L15-L18) 第 17 行与 [`rules/AGENTS.md`](../../plugins/gemini-advisor/rules/AGENTS.md#L1-L5) 第 1 条亦把 `exit_plan_mode` 误写成等待或获得批准，导致 `edit-gate` 在 `Orchestrator` 模式几乎永不触发（`70115ac0` 写盘 51 次拦截 0 次）。
  2. **上下文压缩后判断卡永久失效**：`70115ac0` 在步骤 219 与 712 两次 `CHECKPOINT` 压缩后未重发 `SessionStart`，判断卡随早期上下文消失，仅剩 3 行 [`rules/AGENTS.md`](../../plugins/gemini-advisor/rules/AGENTS.md#L1-L5)。
  3. **两项附带可独立修复缺陷**：[`unit_rules.py`](../../plugins/gemini-advisor/hooks/unit_rules.py#L6-L14) 误拒反引号包裹的 `- \`Unit: ...\``（命中 `70115ac0` 与 `24b66fc0`）；[`run-codex.mjs`](../../plugins/gemini-advisor/scripts/run-codex.mjs#L384-L389) 与 [`runner-common.mjs`](../../plugins/gemini-advisor/scripts/runner-common.mjs#L149)（及第 380 行）共 3 处 `spawn` 漏传 `windowsHide: true`（Windows 已安装副本在 `70115ac0` 被热修，但仓库源码未同步）。
- **`fable-advisor 7.2.0` 独有**：
  1. 双侧全部 8 份 `~/.claude*/CLAUDE.md` 仍为 6.x 旧文本。
  2. [`edit-gate.py`](../../../fable-advisor/plugin/hooks/edit-gate.py#L185-L186) 仅校验 `basis` 非只读词，未校验 `who == "self"`，即便上一条声明写着 `who=worker` 或 `who=explorer`，主线程照样能直接调用 `Edit` / `Write` 过关。
- **`codex-advisor 0.4.0` 独有与正面参照**：
  1. **独有风险**：放弃 `worker` 与 `Unit:` 后虽消除了「伪装 `who=self`」的内部矛盾，但保留的三项核心纪律——宽读用 `ca_explorer`、多步先调 `process_consultation`（见 [`consult-posture.md`](../../../codex-advisor/plugins/codex-advisor/skills/orchestration/references/consult-posture.md#L7-L15)）、高风险改动过 `ca_advisor`——全靠软提示自律，且无 `Stop` 钩子兜底；此外 [`advisor-hooks.py`](../../../codex-advisor/plugins/codex-advisor/scripts/advisor-hooks.py#L48-L64) 仅在 `SessionStart` 注入咨询姿态，若 Codex 长会话发生压缩，咨询纪律同样面临衰减（待样本实测）。
  2. **正面参照**：`0.4.0` 在 [`advisor-hooks.py`](../../../codex-advisor/plugins/codex-advisor/scripts/advisor-hooks.py#L214-L285) 用宿主结构化入参和轨迹核验替代自然语言 `Route:` 行，大幅降低了合规摩擦并消除了一切「凑字数过门」漏洞，其结构化思路可供另外两插件在校验端借鉴。

---

## 四、待三堂会审裁决的 6 项核心议题

1. **议题 1（顶层哲学）：三插件的「硬门禁最小集合」如何统一划界？**
   - **路线一（强化分工型，恢复部分 6.x 硬边界）**：针对 `gemini-advisor` 与 `fable-advisor`，在存在活跃任务件或命中独立后端/多模块时强制外派，彻底压制 `who=self` 单干；同时讨论 `codex-advisor` 是继续坚持「主线全自做、只保探查与终审」，还是也要补加分工引导。
   - **路线二（高杠杆结果门禁型）**：允许主代理在合适范围自干，但把机械硬门禁钉死在三个最高杠杆节点——① 跨模块/新功能动工前必须经过独立的用户拍板回合；② 只要工作区对源码产生实质增量，完工前必须过一次独立审查（或 `codex-advisor` 的收尾 `process_consultation` / `ca_advisor`）；③ 已发生的外部派发继续保持强结构化校验。
2. **议题 2（`who=self` 资格边界，面向 `gemini-advisor` / `fable-advisor`）**：若保留逐单元自判，`who=self` 应该收到哪一档？
   - **选项 A**：恢复「跳过委派默认须写理由」与「前后端按层拆单元」，并对多文件实现全写 `who=self` 要求显式 `skip-default:<理由>` 或额外确认。
   - **选项 B**：局部恢复 6.x 硬边界——存在活跃需求/任务件或触及多文件非前端源码时机械拒绝 `who=self`，除非用户当次明说 `do it yourself this time` 或拍板消息明确指派给 `self`。
   - **选项 C**：不限 `who=self` 资格，把关口全部交给议题 3（用户拍板）与议题 4（完工强审查）。
3. **议题 3（`Orchestrator` 假批准修复，面向 `gemini-advisor`）**：如何将「用户拍板」与 `exit_plan_mode` 彻底解耦？
   - 修正 `SKILL.md`、`plan-gate.md` 与 `rules/AGENTS.md`（先向用户输出分工方案并结束回合，收到下一次 `USER_EXPLICIT` 确认后才调 `exit_plan_mode`）；同步修改 `plan-gate.py` 与 `edit-gate.py` 的 `_has_approved_plan`。需裁定在何种规模下强制校验「上一轮曾向用户输出过方案且本轮有用户确认信号」，避免几十行小修被强制打断两次。
4. **议题 4（基于 `git diff` 增量的 `Stop` 停顿防漏审/防漏咨询门禁，面向三插件）**：
   - 是否在 `gemini-advisor` 与 `fable-advisor` 的 `receipt-gate.py` 引入工作区源码增量探测（既兜住零派发漏审，又同步覆盖 `run_command`/`Bash` 内联写盘盲区）？
   - 对 `codex-advisor 0.4.0`，是否维持 [ADR 0013](../../../codex-advisor/docs/adr/0013-explorer-and-advisor-only.md#L193-L194) 的「无 `Stop` 门禁」，还是为高风险/多文件改动（或必需的收尾 `process_consultation`）增设软/硬 `Stop` 提示？同时需裁定脏工作区已有改动与本会话新增改动的归属区分规则，防止误拦与死循环。
5. **议题 5（压缩失忆治理与三侧仓外全局规则收口）**：
   - 探测 Antigravity 是否支持压缩后钩子，以及 Codex 在压缩后是否需要重注咨询姿态；同时强化 `gemini-advisor` 常驻 `rules/AGENTS.md` 防止压缩后丢失关键红线。
   - 统一收口三侧仓外全局配置：更新双侧 8 份 `~/.claude*/CLAUDE.md`（移除 6.x `"otherwise do not load it"`）、补全双侧 2 份 `~/.gemini/AGENTS.md` 入口、清理双侧 `~/.codex/AGENTS.md` 第 121 行残留 `worker` 描述并评估第 127 行 `"otherwise do not load it"` 门控的去留。
6. **议题 6（落盘优先级与先行小修切分）**：
   - 确定三插件改造顺序（例如优先补齐 `gemini-advisor` `Orchestrator` 拍板断点与三侧全局规则，还是三仓联合定版后分仓推进）。
   - 三项已定位的纯缺陷小修——`gemini-advisor` 的 `windowsHide: true` 仓库同步、反引号 `Unit:` 容错、以及 `fable-advisor` `edit-gate.py` 补全 `who == "self"` 检查——是否不等待大方案、先行独立合入。

---

## 五、核验与证据来源说明

- 本文所列代码行号、机制规则、会话步数、工具统计、拦截记录与仓外全局配置，均于 `2026-12-14` 直接读取三座仓库源码与 ADR（`gemini-advisor`、`fable-advisor`、`codex-advisor`）、本机两侧会话日志与仓外指令文件核实。
- 其中 `codex-advisor 0.4.0` 于 `2026-12-13` 发布，本机尚未积累 `0.4.0` 实机写码会话样本，本文对其的约束风险分析属于基于 `0.4.0` 源码与历史机制的核实推断，已在文中逐处标明。
- 第四节所有候选方案、档位与阈值均属待三堂会审裁决的议题，尚未进入设计与实施。
