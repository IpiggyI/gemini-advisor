# 0005 — 1.1.0 精简路由与审查收敛、移除自动台账、解耦标题并收紧上下文预算

- **Status**: accepted（2026-12-12 椰椰确认 1.1.0 范围、测试缝、移除自动台账与维护指南入仓，并完成 `codex` `plan` 场景双轨规划核对，回执 `85f725c5d859ce1b6153a255c5f2c5ddcdc73b4e42b94269eb5b13e4501b4284`；已于 2026-12-12 随 1.1.0 发布；已向 [ADR 0004](0004-swimlane-workflow-native-agy-and-thin-mcp.md) 追加回指；总规格见 [`.scratch/simplify-1-1/spec.md`](../../.scratch/simplify-1-1/spec.md)；2026-12-22 追记：其中决策 1 的「偏离默认须带依据」硬拦与决策 2 的 `command-gate.py` 防轮询拦截已由 [ADR 0009](0009-reminders-not-refusals-and-surface-alignment.md) 撤回）
- **Date**: 2026-12-12
- **影响范围**:
  - 运行器与薄 MCP：`plugins/gemini-advisor/scripts/` 下修改 `routing-profile.mjs`、`runner-common.mjs`、`run-codex.mjs`、`dispatch.mjs`、`mcp-server.mjs`；**移除** `telemetry.mjs` 与 `flag.py`。
  - 生命周期钩子：`plugins/gemini-advisor/hooks.json` 与 `plugins/gemini-advisor/hooks/` 下修改 `command-gate.py`、`run-hook.sh`、`session-start.py`、`plan-gate.py`、`edit-gate.py`、`receipt-gate.py`；**移除** `telemetry.py`。
  - 随包文档与中文孪生：`plugins/gemini-advisor/rules/AGENTS.md`、`plugins/gemini-advisor/skills/orchestration/` 下全部 12 份 `.md` 文件及对应 `docs/zh/**` 中文孪生；`README.md`、`plugins/gemini-advisor/plugin.json`（版本 `1.1.0`）与 `docs/manuals/1.1.0.html`（新建）。
  - 测试与离线工具：更新 `tests/test_runner_contract.py`、`tests/test_runner_lifecycle.py`、`tests/test_runner_lifecycle_windows.cjs`、`tests/test_dispatch.py`、`tests/test_mcp_server.py`、`tests/test_session_start.py`、`tests/test_plan_gate.py`、`tests/test_edit_gate.py`、`tests/test_command_gate.py`、`tests/test_receipt_gate.py`、`tests/test_hooks_windows.cjs`、`tests/test_context_budget.py`、`tests/test_gate_list_parity.py`、`tests/test_shipped_wording.py`；**移除** `scripts/audit-telemetry.py`、`tests/test_telemetry.py`、`tests/test_flag.py`、`tests/test_audit_telemetry.py` 与 `tests/fixtures/telemetry/`。
  - 协调件：`CONTEXT.md`、`AGENTS.md`、`docs/agents/plugin-release.md`、新增 `docs/agents/periodic-review.md`、`.scratch/simplify-1-1/*`。
- **关联**: 修订 [ADR 0004](0004-swimlane-workflow-native-agy-and-thin-mcp.md) 决策 3、4、5、6、7、8、9；吸收同级仓 `fable-advisor` ADR 0043、0044、0046 的审查三级定级、工作树按需建立与「代码优于散文」收敛原则。

## 背景

`gemini-advisor 1.0.0` 上线当天对照 `fable-advisor 7.1.0` 至 `7.2.0` 的踩坑记录与本机 `152` 条真实运行数据做了一次全面自查，暴露出六项结构性问题：

1. **GPT 审查偏保守且缺少停补收敛：** 本机 `5` 次 `codex` 派发全为 `review`，其中 `4` 次完成共产出 `30` 条阻断项与 `7` 条建议项（阻断占比 `81%`）；同一 `gpt-6.3-astra[high]` 会话连续三轮 `REJECT`（阻断数 `15`、`11`、`4`），突破了文档中的两轮封顶，且缺少三级分级、频率检验、窄红线与同处两轮停补纪律。
2. **静态模型白名单阻碍换代：** `run-codex.mjs` 硬编码 `VALID_MODELS` 与 `DEFAULT_EFFORTS`，叠加 `routing-profile.mjs` 表外拦截，导致 OpenAI 推出新型号或用户当面点名真实模型时，在改代码重发插件前一律被拦成 `spec_invalid`。
3. **自动事件台账与打点属于低收益重型负担：** 两个插件里 `flag.py` 调用次数均为 `0`；`audit-telemetry.py` 出现工作区外路径误报 `ungated=70` 的失真；为台账服务的 `_injected_conv_id` 与 `main_session_id` 贯穿了 `hooks.json`、`command-gate.py`、`mcp-server.mjs`、`dispatch.mjs` 与 `run-codex.mjs` 五层代码，而 1 至 2 周一次的复盘完全可以直接遍历真实会话日志与回执。
4. **子代理选型与命名粗糙：** `invoke_subagent` 默认 `Model="inherit"` 且插件未说明档位，导致全部 `research` 子代理继承主会话的 `gemini-4-neon-xhigh`（2026-12-12 实测 `Model="flash"` 映射 `gemini-4-hydrogen-tiered-high`、`Model="pro"` 映射 `gemini-4-hydrogen-tiered-xhigh`、`Model="flash_lite"` 映射 `gemini-3.5-flash-lite`）；Codex 省略 `title` 时直接把带 `13` 位时间戳与 `8` 位随机十六进制的待处理文件名写成 `[车道]` 首行，且 `validateTitle` 禁数字与标点容易误拒。
5. **蜂群与工作树反向边界及脏工作区验收口径空白：** 缺少禁止单跑、只读评审、宽检查及串行收尾小修新开 `share` 工作者或工作树的明文约束，缺少固定槽位复用规则与脏工作区按 `Files` 路径范围验收的说明。
6. **面向代理的散文重复度高且预算过松：** 决策门清单在 3 份文档抄写 3 遍（并被测试锁死），`Unit:` 示例与默认拨盘复述 4 遍，`runners.md` 穷举已被 MCP schema 与回执覆盖的细节，`lane-preamble*.md` 与 `scenes/*.md` 重叠，`routing-profile.md` 残留无运行时作用的 `Declared assumptions`；同时存在 `shouldUsePromptFile()`、`resolveSceneDial()` 与提示词临时文件读写往返等死代码。

## 决策

### 一、路由、运行器与标题契约

1. **删除硬编码模型与强度白名单，统一走「默认拨盘 + 偏离默认须带依据」契约。**
   - 删除 `run-codex.mjs` 的 `VALID_MODELS`、`VALID_EFFORTS`、`DEFAULT_MODEL`、`DEFAULT_EFFORTS` 以及 `routing-profile.mjs` 的 `resolveSceneDial()`。
   - `validateSceneSpec()` 保留公开签名与返回结构，内部按以下规则工作：
     - 显式传入的 `model` 与 `effort` 必须为非空安全标识符（`model` 匹配 `^[A-Za-z0-9][A-Za-z0-9._:/-]*$`，`effort` 匹配 `^[A-Za-z0-9][A-Za-z0-9_-]*$`），兼容 Windows 壳参数与 `-c model_reasoning_effort=...`，不枚举模型名或强度名；
     - 省略的 `model` 与 `effort` 分别独立补齐为当前场景的 `entry.defaultPick.model` 与 `entry.defaultPick.effort`，不做反向猜测；
     - 最终组合落在 `entry.defaultDials` 内时放行且 `escalated: false`；任意偏离默认拨盘的组合（包括 `low`、`high`、`xhigh` 或档案外的新型号与新强度）均标记 `escalated: true`，要求非空 `escalate_reason`，随后原样透传给 `codex` CLI，由服务端裁定模型与强度是否存在；
     - 三个入口（`dispatch.mjs`、MCP、`run-codex.mjs`）复用同一组错误正文；`run-codex.mjs` 仅在读取或解析 `routing-profile.md` 失败时附带配置文件路径前缀，不再给用户输入校验失败误加该前缀。

2. **彻底移除自动事件台账、打点工具及失效的会话归属传递链。**
   - 删除 `plugins/gemini-advisor/hooks/telemetry.py`、`plugins/gemini-advisor/scripts/telemetry.mjs`、`plugins/gemini-advisor/scripts/flag.py`、`scripts/audit-telemetry.py` 以及 `tests/test_telemetry.py`、`tests/test_flag.py`、`tests/test_audit_telemetry.py`、`tests/fixtures/telemetry/`。不主动删除用户主目录已有日志。
   - 清理全部调用链：5 个钩子移除 `append_event`；`runner-common.mjs` 移除 `recordReceipt()`；`mcp-server.mjs` 四工具移除 `_injected_conv_id`；`command-gate.py` 移除 `_handle_mcp()` 及 MCP 常量，`hooks.json` 的 `command-gate` 匹配器收窄为 `^run_command$`，`run-hook.sh` 移除 `*gemini-advisor_codex*` 快速筛选分支；`dispatch.mjs` 与 `run-codex.mjs` 移除 `main_session_id` / `--main-session-id` 及 `SPEC_KEYS` 中该键。
   - `edit-gate.py` 的首拒锁已由 [ADR 0006](0006-gate-core-numbered-approval-and-session-coverage.md) 取消：写入关口改为持续拒绝，直到用户批准编号分工表。
   - 同步更新 `docs/agents/plugin-release.md`、`README.md`、`AGENTS.md` 与 `CONTEXT.md`。

3. **解耦 Codex 会话标题与待处理文件名、放宽标题校验并删除死代码。**
   - `validateTitle(title)` 放宽为非空单行字符串（禁止 `\r`、`\n`、`\u2028`、`\u2029`），最多 `80` 个 Unicode 码点，允许数字、标点、符号、中文与英文。
   - `runner-common.mjs` 新增 `deriveTitle(objective)`：若输入含插件场景包装则取独立 `## Task Objective` 行之后的首条非空行，否则取首条非空行；去除行首 Markdown 标题与列表符号并折叠多余空白，保留原文语言、数字与标点，按 Unicode 码点截断至最多 `40` 码点（省略号计入上限）。
   - `dispatch.mjs` 在拼接场景模板与 diff 前优先填充 `title = rawInput.title ?? deriveTitle(objective)` 写入待处理规格；直接运行 `run-codex.mjs` 而未提供 `title` 时调用同一函数补齐，彻底不再拿带时间戳和随机后缀的文件名 `slug` 充当 `[车道]` 首行。文件名生成继续使用 `makeSlug` 保持 ASCII 安全与防冲突。
   - 删除 `runner-common.mjs` 的 `shouldUsePromptFile()` 与 `run-codex.mjs` 的 `writePromptFile()` / `removePromptFile()`，提示词直接由内存传入 `executeCodex` 标准输入；保留大差异临时文件的 `cleanupValidatedTempDiffs()`。
   - `run-codex.mjs` 的 `initialState()` 将 `mode`、`model`、`modelRequested`、`modelUsed`、`effort` 初值设为 `null`；`loadSpec()` 在 `normalizeSpec()` 之前记录原始 `scene` 与 `mode` 字符串，防止 `spec_invalid` 误报默认模型与实现模式。

4. **在 `dispatch.mjs` 中轻量执行 `review` 两轮封顶，并放宽首行裁决词解析。**
   - 仅当 `scene === "review"` 且传入 `resume_session_id` 时，`dispatch.mjs` 在收集差异和清理旧回执之前扫描 `<cwd>/.gemini-advisor/receipts/*.json`，统计满足 `scene === "review"`、`error_class === "complete"` 且 `codex_session_id === resume_session_id || resumed_from === resume_session_id` 的已完成回执数 `completedRounds`（失败或 `spec_invalid` 不计入）。
   - `completedRounds >= 2` 时直接报错拒绝（指明已达两轮审查封顶，请停止打补丁并向用户呈报剩余阻断项与选项），且不创建待处理文件、不删除旧回执；`completedRounds === 1` 时在任务目标前注入独立的 `=== Round 2 ===` 行以触发第二轮防发散条款。
   - `parseReviewFindings(report)` 改为读取第一条非空行，接受裸裁决词（`ACCEPT`、`ACCEPT-WITH-REWORK`、`REJECT`）或完整配对加粗（`**ACCEPT**` 等），拒绝不配对星号与附加说明；识别 `Rare` 或 `罕见` 章节标题时重置 `activeSection = null`，不新增 `rare_count`。

### 二、审查收敛、隔离纪律、子代理选型与散文瘦身

5. **审查发现改为三级、频率检验、五类窄红线与同处两轮停补。**
   - 三级标签固定为 `blocking`（阻断）、`suggestion`（建议）、`rare`（罕见）；禁用 `high` / `medium` / `low` 以免与强度名相撞。
   - **窄红线（免于频率检验，无论触发多罕见都定为 `blocking`）：** ① 越权或认证绕过；② 凭据或其他用户数据泄漏；③ 不可恢复的用户数据丢失或损坏；④ 计费错误；⑤ 未经批准的不可逆外部写入（发出的消息、写入外部系统的数据）。
   - 其余后果（违反验收标准或保留约束、测试覆盖不足、计算错误、崩溃、发布失败等）均过频率检验：契约明文点名的场景按常见处理；契约已列验证命令未执行属已发生遗漏，直接定 `blocking`。需要罕见配置、极端并发时序、中途破坏环境或不支持平台且不越红线的发现定为 `rare`，列出但不修。结构与质量意见归入 `suggestion`，由主代理自定修或说明，不引起再审。
   - **主代理定级与收敛：** 审查者的标签与裁决只是主张；修任何发现或写返工票前，主代理先写一句说明真实用户会遇到什么以及多常见，并逐条重判；只有主代理定为 `blocking` 的发现才进返工与下一轮审查；一轮无新增 `blocking` 即验收通过结束；两轮封顶后停下把剩余阻断项与三选项（带已知问题接受、继续返工、改方案）交用户；同一处代码或机制连续两轮有 `blocking` 时停止打补丁（三选一：删掉或回退、以减少复杂度为前提一次性简化、问用户，改变已批准行为时必问用户）。
   - **分界清晰：** `plan-gate.md` 写明决策类型门第 5 项（「同一问题两次失败派 `check`」）仅适用于实现或检查失败，不适用于审查同处两轮阻断；`SKILL.md` 明确交付返工 `3` 次尝试上限与审查 `2` 轮封顶的区别。
   - **单一事实源：** 完整三级定义、红线、频率检验与发现格式只写一份在 `scenes/review.md`（避免 `plan`/`check` 白付上下文），`SKILL.md` 仅写主代理职责并指向 `scenes/review.md`。

6. **补齐蜂群与工作树反向边界、固定槽位复用及脏工作区验收口径。**
   - 明文禁止以下情形新建工作树或新开 `swarm` `workspace: "share"` 工作者：单一写入任务（主工作区不干净亦同，前提是新契约 `Files` 开工前无未提交改动，返工票除外）、写入者退出后的只读审查、全量宽检查（应在覆盖单元全部合入后于主工作区运行一次）、以及并行阶段收尾后的单步串行修复或几分钟小修。
   - 确需并发隔离时采用固定槽位名（如 `wt-1`、`wt-2`），同任务内合入清空后按顺序复用：保存回执与日志、删遗留待处理规格、执行 `git reset --hard <基线>` 与不带 `-x` 的 `git clean -fd`（保留构建缓存），任务结束再删除槽位。
   - 脏工作区验收时，`SKILL.md` 与 `runners.md` 写明直接按契约 `Files` 路径范围核对 `git diff` 与 `git status --porcelain`，不把回执的 `changed_files` 与 `no_diff` 当作交付归属依据；不改动 `run-codex.mjs` 的既有变更检测逻辑。

7. **明确原生 `research` 子代理的 `Model` 与 `Role` 规则。**
   - 在 `delegation-card.md` 与 `SKILL.md` 约定：常规宽读取与核对派 `invoke_subagent(TypeName="research")` 时显式传 `Model="flash"`（避免默认 `inherit` 浪费主会话高端高强度配额；`2026-12-12` 本机实测映射 `gemini-4-hydrogen-tiered-high`），深度跨模块分析才用 `Model="pro"`（映射 `gemini-4-hydrogen-tiered-xhigh`）或 `inherit`，不使用 `flash_lite`（回落至 `gemini-3.5-flash-lite`）；`Role` 写明具体任务意图以便交互卡片与外部视图识别。

8. **按「代码优于散文」深度瘦身、收紧全量预算并落盘维护复盘指南。**
   - 删除 `routing-profile.md` 的 `Declared assumptions` 与续用窗口来历说明；删除 `SKILL.md` 与 `plan-gate.md` 中重复抄写的五项决策门全文（保留 `delegation-card.md` 为唯一完整清单，其余写指针或阶段增量规则）；删去多处重复的 `Unit:` 教学示例、默认拨盘复述、已被 MCP schema 与回执 `next_action` 覆盖的参数/错误码/退出码穷举、以及 `lane-preamble*.md` 与 `scenes/*.md` 的重叠句。
   - 调整 `tests/test_gate_list_parity.py` 改为检验单一事实源、跨文件指针与示例解析，不再强制三份文档抄写同一清单。
   - 扩展并收紧 `tests/test_context_budget.py`，将全部 `13` 份随包 Markdown（含 `lane-preamble*.md` 与 `scenes/*.md`）纳入硬预算，总目标压降至 `17,000` 字符以内（较当前 `25,314` 字符精简超过 30%）。
   - 新增仓内维护文档 `docs/agents/periodic-review.md`（不随插件打包），固化每 1 至 2 周的只读 7 方向复盘提示词，取代自动事件台账与手工打点。

9. **版本号定为 `1.1.0`（minor）。**
   - 按 `docs/agents/plugin-release.md` 版本规则，不兼容的运行器/钩子字段精简与规则收敛升级次版本。

## 未采纳

- **独立的 `review-rounds.mjs` 状态文件、排他锁与崩溃恢复状态机：** Codex 规划稿提出过该方案，但为极低频并发边界叠加新状态文件与锁恢复逻辑违反减法原则；`dispatch.mjs` 扫描既有已完成回执已足够覆盖主路径。
- **宽五类审查红线（将违反契约、普通功能错误与验证缺失列为免频率检验）：** 实证表明 GPT 习惯将极端边界挂到契约条目上，会导致三级定级失效。
- **在 `run-codex.mjs` 实现跨平台文件内容哈希基线差分引擎：** 跨平台转义、符号链接与自写状态目录边界高危，且脏工作区空跑在按 `Files` 路径验收时即暴露；延续延后策略。
- **账本或回执新增 `rare_count` 字段：** 审查者标签不被主代理采信，不为此加解析与字段。
- **`run-codex.mjs` 保留 `main_session_id` 短期兼容读取：** 跨版本不保留长期未清待办，直接删净。
- **规划阶段对 `scene="work"` 加轨迹启发式拦截，或提前删除 `command-gate` 轮询检查与 `Plan: complex`：** 留待 1 至 2 周定期复盘按实证决定增删。
- **在 `gemini-advisor` 内写钩子回调 `ConversationService/UpdateConversation` 改写子代理标题：** 洁净钩子无本地服务地址与凭据，`PostToolUse` 拿不到子会话编号，应由 `Role` 规范与 `cc-usage` 读取 `subagentDescriptor.role` 治本。

## 复盘条件

发布 `1.1.0` 并运行 1 至 2 周后，按 `docs/agents/periodic-review.md` 执行一次只读复盘：

1. `review` 仍出现超过 `2` 轮的循环，或同一处代码连续两轮阻断后仍继续打补丁 `≥ 1` 次 → 复查 `dispatch.mjs` 轮次拦截与 `scenes/review.md` 措辞。
2. 被定为 `rare` 的发现后续酿成真实缺陷 `≥ 1` 次 → 重议频率检验与五类窄红线。
3. 脏工作区下因整目录 `git status` 导致空跑漏报或归属误判 `≥ 2` 次 → 评估立项基线差分。
4. `command-gate.py` 轮询拦截或 `plan-gate.py` `Plan: complex` 在连续两个复盘周期内仍为 `0` 次触发 → 列入下一版删减清单。
5. 规划阶段误调 `scene="work"` `≥ 1` 次 → 评估在门禁中增加拦截。

## 决策门核对

本次涉及公开运行器/MCP/钩子契约变更（删除静态白名单、移除自动台账与会话注入链、增加 `review` 轮次上限、放宽标题与裁决解析）以及放宽审查验收标准（引入 `rare` 降级与窄红线），触发决策类型门第 1、3、4 项：
- **盲双轨与合并：** 主会话先独立形成设计，再经 `advisor_dispatch(scene="plan")` 取得 `gpt-6.3-astra[medium]` 独立规划报告（`Codex: 85f725c5d859ce1b6153a255c5f2c5ddcdc73b4e42b94269eb5b13e4501b4284`），完成四栏核对合并：采纳其独立缺省补齐、安全标识符正则、`initialState` 置空、`scenes/review.md` 集中落位与发布文档联动点；排除其 `review-rounds.mjs` 锁状态机、宽红线与旧键兼容层。
- **用户拍板：** 椰椰在 `2026-12-12` 本会话逐项确认模型透传方案、三级审查窄红线、蜂群与工作树纪律、子代理 `Model="flash"` 与命名方案、彻底移除自动台账体系、测试缝边界及定期复盘指南入仓。

## 后续演进

- **门禁核心层（见 [ADR 0006](0006-gate-core-numbered-approval-and-session-coverage.md)）：** 取消决策 2 中写入关口的首拒锁，批准改为用户回复 `批准 <编号>`；决策 4 的第 2 轮审查范围扩大到主代理附证据提出异议的阻断项；提交与收尾改为核对会话改动是否被审查覆盖。
