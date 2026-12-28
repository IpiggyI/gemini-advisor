# gemini-advisor

本仓库的公共词汇表：钉死核心术语，供编排、提醒与版本说明统一取词。只定义「是什么」，历史演变留在 ADR 0004–0009。

## Language

### 钩子与提醒

**session start（`hooks/session-start.py`）**:
Antigravity 插件级 `SessionStart` 钩子，fail open。通过 stdin `conversationId != rootConversationId` 豁免 `invoke_subagent` 子代理，支持 `GEMINI_ADVISOR_SKIP_CARD=1` 跳过；在父会话注入展开 `{plugin_root}` 的判断卡 `delegation-card.md`，并用 `lstat` 与重解析点检测独立清理 `<cwd>/.gemini-advisor/{receipts,running}/` 与 `~/.gemini-advisor/reminded/` 中超过 30 天的过期文件（保留待验收规格关联回执与验证日志，不因工作区目录缺失而跳过主目录清理）。
_Avoid_: 用环境变量 `ANTIGRAVITY_CONVERSATION_ID` 判断子代理；创建全盘 Git 基线或 `state/sessions/*.json`；沿用 7 天清理期限；随手跟踪或删除符号链接 / Windows junction。

**压缩后补发判断卡（`hooks/compaction-card.py`）**:
Antigravity 插件级 `PreInvocation` 钩子，fail open，绝不拒绝动作。豁免子代理、`GEMINI_ADVISOR_SKIP_CARD=1`、无 `conversationId` 或无 `transcriptPath` 情况。若轨迹存在 `CHECKPOINT` 且其后尚无 `# Delegation card` 系统消息，则在 `~/.gemini-advisor/reminded/` 独占创建标记后通过 `injectSteps` 补发一次展开 `{plugin_root}` 的 `delegation-card.md`（与 `session-start.py` 复用 `load_delegation_card()`）。
_Avoid_: `judgment-reminder.py`（已移除）；`edit-gate.py`、`plan-gate.py`、`command-gate.py`（1.3.0 移除）；日常逐单元 `Unit:` 判断行。

**收尾提醒（`hooks/receipt-reminder.py`）**:
Antigravity 插件级 `Stop` 钩子，fail open。子代理、`continuationActive=true` 或非 `NO_TOOL_CALL` 终止态直接放行。扫描工作区及轨迹中派发目录的 `.gemini-advisor/pending/*.json`，对没有 `complete` 回执且无新鲜（`< 180s`）运行标记的规格，按 `(norm_root, spec_hash, state)` 在 `~/.gemini-advisor/reminded/` 独占创建标记后合并返回一次 `continue`（前缀 `gemini-advisor receipt reminder:`）。仅在回执文件不存在（`no_receipt`）时提供重跑命令；回执不可读、JSON 损坏或缺少 `error_class` 时标为 `invalid_receipt` 并指向回执路径；其余有回执失败指向 `next_action`，并说明「非本会话排出的规格勿删勿重跑」及已被新完成规格替代时的清理方式。与审批、评审或 `REJECT` 无关。
_Avoid_: `receipt gate`（`receipt-gate.py`，1.3.0 移除）；`read-gate.py`（1.2.0 移除）；未闭环批准周期拦截；两轮非 `ACCEPT` 硬停；在 `USER_CANCELED` 或 `ERROR` 终止态拦截。

**决策类型门**:
五项决策以 `delegation-card.md` 为准：前三项（架构/迁移/API/重构策略、推翻既定方案、改公共接口或跨模块依赖）除用户免除外默认走盲双轨 `codex` `scene=plan` 并交用户拍板；第 4 项放宽验收标准直接交用户；第 5 项同一问题两次失败（仅限实现或检查失败，排除审查返工上限）用只读 `plan` 契约或只读子代理复核诊断。
_Avoid_: 与机械脚本门禁混淆；写成按文件行数或步数触发；`check` 场景（1.3.0 移除）。

### 调度原语与机制

**方案表与审批拍板**:
新功能或跨模块改动在计划中写出 `| 单元 | 执行方 | 评审方 | 依据 |`（或英文 `| Unit | Who | Reviewer | Basis |`）及具体派发与评审调用，经宿主 `ask_question` 一次确认；单模块 `work` 派发无需单独弹窗。用户直接打字时由主代理按语义判断（撤销先停受影响动作；否定、条件或存疑先复述确认）。用户在本会话或仓库指令文件写明的声明（含免审要求或分工约定）压过判断卡默认规则。
_Avoid_: 日常逐单元 `Unit:` 行；`orchestrate throughout` / `do it yourself this time` 固定英文短语；`Plan-ID: P<n>` 编号强校验。

**判断卡（`delegation-card.md`）**:
`SessionStart` 与压缩后 `PreInvocation` 在父会话注入的自包含规则源（上限 `2,000` 字符，见 [ADR 0011](docs/adr/0011-four-swimlane-isolation-default-review-and-rework-cap.md)），覆盖常规委派（`research` 含不会亲自改的代码、通用 `worker`、异步 `scene=work` 及其错误前提停工约定）、规划与打字回复语义及 `scene=plan` 盲双轨顺序、批末按作者拆分评审（含 `Model="Gemini Neon (XHigh)"` 与未修发现汇报）、CLI `--help` 兜底与按需加载 `SKILL.md` 触发条件（含同一实现/检查两次失败）。
_Avoid_: 突破 `tests/test_context_budget.py` 的单文件与 `7,500` 总预算；重新拆回 `plan-gate.md`、`runners.md`、`lanes-swarm.md`。

**Codex 三场景（`plan`、`work`、`review`）与 Gemini 子代理拨盘**:
三场景表（`## Codex scenes`）与表外 `## Gemini subagents`（跨厂商审 Codex 改动：`gemini-4-neon[xhigh]` / `Model="Gemini Neon (XHigh)"` 回退 `Model="pro"`；调研：`gemini-4-hydrogen[high]` / `Model="flash"`；可写 `worker`：`gemini-helium[xhigh]` / `Model="pro"`）定义在 [`plugins/gemini-advisor/skills/orchestration/routing-profile.md`](plugins/gemini-advisor/skills/orchestration/routing-profile.md)。三场景默认均为 `gpt-6.3-astra[medium]`，推荐升级档 `gpt-6.3-astra[high*, xhigh]`。各场景模板顶部 frontmatter 声明 `default_dial` 与 `escalation_dial`，由 `tests/test_routing_defaults.py` 校验一致性（含判断卡与路由档案双语显式评审模型名）。
_Avoid_: `check` 场景与 `routing-profile.mjs`（1.3.0 移除）；`escalate_reason` / `escalated` 字段（1.3.0 移除）；将 Gemini 评审拨盘混入 `## Codex scenes` 表格。

**薄 MCP 服务（`codex`）与双模 CLI**:
本地零依赖 stdio JSON-RPC 2.0 服务 `scripts/mcp-server.mjs`（服务键 `codex`，AGY `ServerName` 为 `gemini-advisor_codex`），暴露 `advisor_dispatch`、`advisor_review`、`advisor_status`（必填 `cwd`）、`advisor_doctor`。`files`/`interfaces`/`constraints`/`verification` 支持字符串或字符串数组；`advisor_review` 传 `files` 时逐文件取差异，省略 `files` 时按 `cwd` 采集整树差异及未跟踪非忽略文件（非 Git 目录提示补充 `files`）。仅保留三类拒绝：递归调用（`GEMINI_ADVISOR_LANE_ACTIVE=1`，`force` 不可绕过）、300 秒冷却（`--force` / `force: true` 覆盖）、不可读或无事可做或冲突输入；其余按意图宽松执行并给出 stderr 与异步 `warnings`。报告类场景不执行 `verification` 命令并写明改法。`formatReceiptSummary` 分离 `run_status`、`verification_summary` 与 `verdict`。
_Avoid_: `plan_id`、`unit_names`、`review_sha256`、`review_files`、`review_frozen_at`、`allow_stale_reuse_reason`、`escalate_reason`（1.3.0 移除）；在 `advisor_doctor` 运行 `codex exec` 或输出环境变量值；在 `run_command` 外包轮询死循环。

**GPT 系列**:
`luna`、`sol`、`astra`。路由档案与场景写系列名；运行器启动前从 `codex debug models` 取该系列版本号最大的可见型号（ADR 0012）。回执的 `model_requested` 是所写的名称，`model_used` 是传给命令行的完整型号，两者都不证明服务端实际运行了什么。
_Avoid_: 目录读不到时换用另一个型号。

**待验证假设 / 既定前提**:
契约里标为 `to verify` 的内容是待验证假设，执行者可以用证据推翻并继续；其余事实和决定都是既定前提，执行者判断必须推翻时立即停止整个任务并报告，由主代理决定。
_Avoid_: 把既定前提冲突当成可以绕开的普通缺口；因检查通过或没有改动就验收这样停下的任务。

**拨盘（dial）**:
具体模型与推理强度写法 `model[a*, b]`：方括号内列出格内允许强度，多档用 `*` 标明默认，单档不带 `*`。
_Avoid_: 直接对比不同家族的强度名；把静态已知清单混同于路由档案当前生效格。

**续用窗口与返工上限**:
自前次回执 `lane_finished_at` 起 `1 hour` 内可传 `resume_session_id` 续用同一 Codex 会话；窗口与每张契约/每轮审查周期最多允许 2 轮返工（初派/初审 + 2 次返工或复审，第 3 轮仍有阻断交用户）由主代理维护，运行器不再拒绝超窗续用或设硬轮次上限（续审自动加 `=== Round <n> ===`）。评审完成时 `next_action` 给出续用编号，第 3 轮起改为提示停下交用户；续用沿用原型号与强度（ADR 0012）。
_Avoid_: 用包含验证耗时的 `finished_at` 计算续用窗口；`allow_stale_reuse_reason`（1.3.0 移除）。

### 交付契约、产物与观测

**交付契约（spec）**:
五部任务书（`Objective` / `Files` / `Interfaces` / `Constraints` / `Verification`），配合对应 `scenes/<scene>.md` 正文注入提示词；契约未写死的边界内细节归执行单元自主决定。
_Avoid_: 把实现教程写进契约；把 `Files` 视作不得精简阅读的穷尽清单；强制 `work` 必须带验证命令（省略时摘要明示未经运行器验证）。

**批次验收**:
全量套件、打包、构建或跨契约共享环境的宽检查集中在相关单元全部合入后统一执行一次；单卡 `Verification` 在 `run-codex.mjs` 内仅于实现模式自跑并记录于回执，已通过项不重复自跑。
_Avoid_: 每改动一步就重跑全局耗时验收，或把「归批次」误读为免验。

**交付物**:
随插件发布、进双语孪生（`docs/zh/`）、受测试或版本说明约束的仓库产物：`plugins/gemini-advisor/**`（含 `rules/`、`hooks/`、`scripts/`、`skills/`、`mcp_config.json`、`hooks.json`）、`tests/**`、`README.md`、`docs/zh/**`、`docs/manuals/**`。

**协调件**:
主代理组织规划、记录架构裁定与管理发布的文档与状态：`CONTEXT.md`、`AGENTS.md`、`docs/adr/**`、`docs/agents/**`、`.scratch/**`、`.agent-discuss/**`、`.gemini-advisor/**`，以及 `plugins/gemini-advisor/plugin.json` 的 `"version"` 字段。

**版本说明书**:
每个发布版本对应一份独立自包含中文 HTML（`docs/manuals/<version>.html`），采用可见表格基线（ADR 0010）：常查信息（判断卡摘要、钩子与提醒、决策门与评审触发、三场景拨盘、三类拒绝与宽松边界、三项结果、文档体积与删除迁移）直接展示，不放下拉试算控件；每节至多一个折叠区放低频边界，不罗列键名清单与源码行号锚点；第一部分详述当前版本行为，第二部分逐条对照上一版本改动与迁移事项。

**文字自检与散文验收豁免**:
确定性参数校验、报错与诊断由代码表达，静态散文只留唯一归属处的判断规则与简短指向；第 3 层散文审查只核对未进代码的判断规则与已有引用，不因未穷举代码分支判阻断（[ADR 0010](docs/adr/0010-code-over-prose-text-self-check-and-manual-tables.md)）。随包预算（含 `README.md`）先定上限再裁剪，不按实测值反推放宽；文档卫生由 `tests/test_doc_hygiene.py` 核验，定期按[会话残留审计指南](docs/agents/session-residue-audit.md)清理。

**三级审查与风险触发**:
小改由主代理自查。新功能、跨模块、多文件行为改动或存在高代价错误风险（数据丢失、权限认证、计费、不可逆外部写入）时，除用户免除外默认在批末跨厂商审查，并按作者选对面厂商（Gemini 改动交 `advisor_review`，Codex 改动交按 `scenes/review.md` 执行的只读 Gemini `research` 子代理 `Model="Gemini Neon (XHigh)"`，不可用回退 `Model="pro"`，混合改动按作者拆分 `files`）；用户点名审查方不可用时停下告知，默认审查方不可用时说明后继续。仅修确认阻塞项，其余未修发现须向用户报告；五类一律阻断伤害即使少见仍判 `Blocking`。两轮返工或同一根因两次修补无效后问用户。

**隔离槽位**:
在 Git 仓库并行写入互不重叠的模块时使用 `swarm`（`share`/`branch`）或复用位于主工作树外的固定工作树槽位 `wt-1`、`wt-2`；非 Git 目录无共享锁的不相交写作者允许使用 `swarm` `workspace: "inherit"`，其路径并入合入后评审范围。蜂群内部检查（`@verifier`）不替代跨厂商评审。单一写入、事后只读审查、批次宽检查、串行收尾或几分钟的小修均不建工作树或新开蜂群共享工作者。
_Avoid_: 凭整目录 `changed_files` 或 `no_diff` 判断交付归属。

**定期复盘**:
每一至两周按[定期复盘指南](docs/agents/periodic-review.md)执行只读复盘，直接遍历原始会话日志与回执（`~/.gemini-advisor/reminded/` 仅防重复，不作统计来源）。
_Avoid_: 恢复旧台账与会话注入链中的 `telemetry.py`、`telemetry.mjs`、`telemetry.jsonl`、`flags.jsonl`、`flag.py`、`audit-telemetry.py`、`_injected_conv_id`、`main_session_id` 或 `--main-session-id`。
