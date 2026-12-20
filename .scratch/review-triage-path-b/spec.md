# 1.2.0 审查定级收敛、反形式主义路由与方式 B 宿主层无表小改规格

- **Status**: ready-for-agent（待 `codex` `scene=plan` 盲双轨合并及用户批准编码表）
- **Date**: 2026-12-19
- **来源**：多窗口讨论话题 `review-triage-and-small-edit-routing`（`gemini`、`gemini-2`、`claude`，已于 2026-12-19 按用户确认结题并归档至本文与 ADR 0008）

## 一、用户最终拍板（2026-12-19）

1. **发版节奏**：议题一、议题二与方式 B 全部一起打包进 `1.2.0`。
2. **议题一（审查定级与门禁口径对齐）**：
   - `scenes/review.md:14` 改为 `count contract-named scenarios in usual forms as common`；`scenes/review.md:22` 改为 `Defects needing exotic settings or input,`。
   - `SKILL.md:40` 改为 ``Closure follows `plan-gate.md`.``。
   - 精简 `docs/manuals/1.2.0.html` 第 1470、1540 行的全称承诺与内部正则细节，改为用户可感知的生效边界。
   - 零实质阻断默认出口选 `(a)`：先在第 2 轮附证据反驳，仍被拒交用户裁定。
   - 窄红线 1、第二轮条款与 `gate_core.py` 严格度不改；ADR 记录红线判据（仅用户能写的输入按频率判，写作者或工具能写的输入进红线）。
3. **反形式主义核心原则与委派卡措辞**：
   - 统一以两把判断尺子替代形式主义（“全部都派发”“全部都评审”）：① 这个改动值得一次车道级派发吗（还是主会话自己或子代理就够了）？② 这个改动值得一次跨厂商评审吗（如果不经跨厂商评审是否可能出问题）？
   - 委派卡直接改用问句形式（附“拿不准就亮表”默认护栏）。
4. **方式 B（宿主层无表小改通道，对齐 `fable-advisor` ADR 0048 决策 14、16、17、19）**：
   - 采纳“撤销回合不放行无表小改”本仓补充防绕过。
   - 同意将 `SKILL.md` 单文件上限提高约 50–60 字符、`rules/AGENTS.md` 提高约 10–20 字符（总计保持远低于 `17,000`）。
5. **撤销口令与罕见旁注**：
   - 现行撤销口令规则（「独立口令 + 句首带标点分隔的显式口令 + 单行口令」通过，其余拒绝）符合用户预期，不作代码改动。
   - 四空格缩进反引号围栏吞掉后续单行 `撤销 P1`（与 CommonMark 缩进规则不符）记入已知缺口，**只列不修**。
6. **讨论话题收口**：留档后运行 `discuss.py end` 结束 `review-triage-and-small-edit-routing`。

## 二、WSL 实机探针记录（2026-12-19）

核查当前 WSL AGY CLI Orchestrator 会话 `transcript.jsonl` 中 5 次 `exit_plan_mode` 边界（步骤 64–67、77–80、120–123、138–141、164–167）：
- `exit_plan_mode` 成功后，AGY 写入 `type=GENERIC`（`Plan mode is off.`）与 `type=SYSTEM_MESSAGE`（`source=SYSTEM`），**不插入 `USER_INPUT`（`USER_EXPLICIT`）**；规划与执行同属一个用户回合。
- 规划期调用 `exit_plan_mode` 时 `PLANNER_RESPONSE.content` 通常为空，计划文本仅存于 `tool_calls[].args.plan`；被钩子拒绝的 `exit_plan_mode` 调用也会留在轨迹中（后跟错误 `GENERIC`）。
- 边界声明：以上仅覆盖 WSL AGY CLI；Windows 端（CLI 与桌面端）需在落地或复盘阶段实测。

## 三、主代理独立设计草案（盲双轨，调用 `codex` `scene=plan` 前冻结）

### 1. 门禁核心与宿主层边界
- **`plugins/gemini-advisor/hooks/gate_core.py` 零改动**，`tests/replay/` 全部 46 条回放用例原样通过。
- 在 `plugins/gemini-advisor/hooks/gemini_adapter.py` 提供只读宿主辅助函数（不将 `exit_plan_mode` 入参写入 `session['timeline']`，不改变核心 `_history` 语义），供 `edit-gate.py` 与 `plan-gate.py` 在 `gate_core` 返回 `decision == 'deny'` 且 `reason_code == 'no_approved_plan'` 时调用。
- 仅当下列全部条件成立时，宿主层改判为 `allow`：
  1. **轨迹可读**：`context['evidence_errors']` 不含 `Cannot read transcript:`（无法确认同回合表与撤销状态时保持 fail-closed 拒绝）。
  2. **当前用户回合无未获批 `Plan-ID:` 表**：扫描最后一条 `USER_EXPLICIT` `USER_INPUT` 之后（若无 `USER_INPUT` 则扫描全轨迹）的 `PLANNER_RESPONSE.content`，`gate_core.parse_plans(text)` 必须全部为空。
  3. **当前用户回合不含 `撤销` 口令**：最后一条 `USER_EXPLICIT` `USER_INPUT` 的 `gate_core.parse_commands(text)` 中不含 `verb == '撤销'`。
  4. **无活动锁冲突**：
     - `edit-gate.py`：目标路径不命中 `context['active_locks']`（Windows 下按大小写折叠比较）。
     - `plan-gate.py`：计划中各 `self` 单元声明的 `files` 均不与 `context['active_locks']` 冲突。
  5. **合格的无表 `who=self` 小改声明**：
     - `edit-gate.py`：当前用户回合内（来自 `PLANNER_RESPONSE.content` 或同回合**未被拒绝**的 `exit_plan_mode` 工具调用的 `args['plan']`）存在至少一条通过 `gate_core.parse_unit_lines(...)` 解析、无 `invalid`、不含 `Plan-ID:`、不含 `Plan: complex`、仅含 `who=self` 单元且至少有一个非只读 `who=self` 编码单元的文本。
     - `plan-gate.py`：传入的 `plan_text` 本身不含 `Plan-ID:` 表（`parse_plans` 为空）、不含 `Plan: complex`（`_COMPLEX` 不匹配）、`parse_unit_lines` 无 `invalid`、全部编码单元均为 `who=self` 且至少有一个非只读 `who=self` 单元。
- 绝不改判的拒绝码：`review_limit`、`duplicate_plan_id`、`delegated_file`、`no_self_unit`、`invalid_plan`、`plan_conflict`。
- `command-gate.py` 与 `receipt-gate.py` 不改动（无未闭环批准周期时 `_obligation` 自动放行；若此前存在未闭环批准周期，后续写入仍计入该周期审查范围）。

### 2. 随包文档与预算方案
- `plugins/gemini-advisor/rules/AGENTS.md`（预算 `580 -> 600`）：第 1 条开头改为 `Before edits beyond a small edit, show ...`；同步 `docs/zh/rules/AGENTS.md`。
- `plugins/gemini-advisor/skills/orchestration/delegation-card.md`（保持 `<= 1,950`）：
  - 开头替换为两把反形式主义问句小改规则与默认亮表护栏：``Small edit: if no lane is worth it and skipping cross-vendor review breaks nothing, edit after one `who=self` `Unit:` line. Otherwise, or if unsure, show `Plan-ID: P<n>` and a table, then end the turn:``
  - 第 21 行删去 `but still need an approved table`。
  - 同步 `docs/zh/skills/orchestration/delegation-card.md`。
- `plugins/gemini-advisor/skills/orchestration/SKILL.md`（预算 `3,760 -> 3,820`）：
  - 第 17 行：``Except small edits (`delegation-card.md`), before deliverable edits show ...``
  - 第 21 行：在 `approved `self` coding unit` 后补 `or a small-edit line`。
  - 第 40 行：`Accept when zero blockers remain.` 改为 ``Closure follows `plan-gate.md`.``
  - 同步 `docs/zh/skills/orchestration/SKILL.md`。
- `plugins/gemini-advisor/skills/orchestration/plan-gate.md`（保持 `<= 1,608`）：第 3 行删去 `but still need an approved table`；同步 `docs/zh/skills/orchestration/plan-gate.md`。
- `plugins/gemini-advisor/skills/orchestration/scenes/review.md`（保持 `<= 1,450`）：第 14 行加 `in usual forms`，第 22 行加 `or input`；同步 `docs/zh/skills/orchestration/scenes/review.md`。

### 3. 测试、说明书与协调件同步
- 更新 `tests/test_context_budget.py`（仅调整 `rules/AGENTS.md` 与 `SKILL.md` 单文件上限，总预算维持 `17,000`）。
- 更新 `tests/test_gate_list_parity.py`（移除对 `but still need an approved table` 的旧断言，改为校验小改免表表述与关键指针）。
- 更新 `tests/test_edit_gate.py`、`tests/test_plan_gate.py` 并补充宿主层方式 B 完整测试矩阵（无表 `who=self` 放行、来自未拒绝 `exit_plan_mode` 放行、来自被拒 `exit_plan_mode` 不放行、无 `Unit:` 持续拒绝、未批 `Plan-ID:` 同回合拒绝、`撤销` 同回合拒绝、`active_locks` 冲突拒绝、`work`/`swarm`/`Plan: complex` 拒绝、`review_limit` 仍拦截、缺失轨迹拒绝、闭环后同回合无新 `Unit:` 仍拒而新回合带小改 `Unit:` 放行）。
- 更新 `docs/manuals/1.2.0.html`、`README.md`、`CONTEXT.md`、`AGENTS.md`、`docs/agents/periodic-review.md`（第 4 方向加入无表小改审计口径，覆盖 `PLANNER_RESPONSE` 正文与 `exit_plan_mode` 入参，发现 ≥ 2 次正确性关键自写未审提交即收紧）以及 `docs/adr/0008-review-triage-anti-formalism-and-host-small-edit.md`。

## 四、盲双轨合并栏（`Codex: 6a69582a1de1`，2026-12-19）

- **一致结论**：
  1. `gate_core.py`（当前 SHA-256 `88f3c7f925158756863e55eb875ecb29e4fc9d80ab0e3af40d2831892cdfa612`）与 `tests/replay/`（清单内容汇总 SHA-256 `53611da751a52d0ab17a71419750ba5b49072a4a9de94136320251a684667536`）保持字节零改动，46 例 184 步回放原样通过。
  2. `scenes/review.md` 两处插词（`in usual forms`、`or input`）；`SKILL.md:40` 改为 ``Closure follows `plan-gate.md`.``；保留窄红线 1、第二轮条款与 `plan-gate.md` 权威闭环口径。
  3. `delegation-card.md` 采用两个反形式主义问句（无数字编号，避免冲突五项决策门校验）加“拿不准就亮表”默认护栏；`rules/AGENTS.md`（上限 `580 -> 590`）与 `SKILL.md`（上限 `3,760 -> 3,810` 或 `3,820`）同步修改，总预算保持 `<= 17,000`。
  4. 方式 B 全放宿主层，仅在核心返回 `no_approved_plan` 时改判放行；不覆盖 `review_limit`、`duplicate_plan_id`、`delegated_file`、`no_self_unit`、`invalid_plan`、`plan_conflict`；不向核心 `session['timeline']` 注入 `exit_plan_mode` 入参。
  5. `command-gate.py`、`receipt-gate.py` 不改；`orchestrate throughout` 不适用无表自写；`do it yourself this time` 只改执行方不免审批与审查。
- **采纳增量（Codex 独立发现的关键边界）**：
  1. **显式记录轨迹是否真实读取成功**：`gemini_adapter.py:187-188` 在缺 `transcriptPath` 时返回空时间线而不记 `Cannot read transcript:`，因此不能只检查错误字符串，必须显式维护 `transcript_ok`。
  2. **更窄的宿主小改声明准入校验**：因核心兼容解析放行重复字段（如 `who=self ... who=codex`）、无 `Plan-ID:` 单行 Markdown 表和尾随残缺 `Unit:` 行，宿主小改通道须额外验证原始形态（仅 1 条可见单行 `Unit:` 编码声明、无重复控制字段、无 Markdown 表、无残缺附加 `Unit:` 行、无 `Plan-ID:`、无 `Plan: complex`、无 `scene=`、`who=self` 且非只读）。
  3. **活动锁取全集而非仅 `context['active_locks']`**：无批准状态下 `gate_core._running()` 会过滤掉带计划编号的活动 `work` 合同，宿主层须从 `load_session()` 收集的 `in_flight` / 新鲜 `pending` 中提取全部有效活动 `work` 路径并集（编辑时核对目标路径，计划交接时核对显式声明的 `files`）。
  4. **`exit_plan_mode` 交接与正文绑定**：仅在 `exit_plan_mode` 工具返回可关联的成功结果（如 `Plan mode is off.`）后才采纳该调用的计划声明；若同一条助手消息同时含正文与 `exit_plan_mode`，作为一次交接处理，防止被拒调用借正文重复声明绕过。
  5. **复用单次轨迹扫描**：在 `evaluate_session(data, *, small_edit=None)` 中顺便收集可选的 `small_edit` 宿主证据容器，原调用签名与返回值完全不变。
  6. **补齐手册受影响位置**：除 `docs/manuals/1.2.0.html:1470,1540` 外，同步更新第 `1546`、`1552`、`1556`、`1761-1762` 行以及第 `2368-2375` 行的 `simData.tiny` 交互模拟器（不再说小改必亮表必审 Codex），以及 `README.md`、`CONTEXT.md` 的对应表述。
  7. **精准修正已撤销周期说明**：`gate_core.py:435-441` 以撤销时间为写入截止点，不能笼统宣称“任何历史未闭环周期必然涵盖后续全部写入”；文档与 ADR 按“普通开放周期覆盖后续写入，撤销周期按撤销时刻截断”准确表述。
  8. **测试结构性断言**：新增“含 `exit_plan_mode.args.plan` 正式表的轨迹不改变核心 `timeline` / `current_plan()`”与“开启/关闭宿主证据收集时 `gate_core.evaluate()` 输出一致”两项断言。
- **代码核验排除项**：
  1. 不按 `status == 'idle'` 判断能否走小改通道（`no_approved_plan` 在未亮表、未批表、已闭环、已撤销四态下均可触发，须依靠当前回合证据而非 `status`）。
  2. 不强迫小改单行声明必填 `files=`（保持可选；若填了 `files=`，计划交接时校验其不撞活动锁）。
  3. 不把“同回合未批准表”仅限为有效编号：凡可见 `Plan-ID:`（含无效编号）均禁止本回合走小改通道。
- **待拍板分歧（实施默认建议，无须推翻方向）**：
  1. 沿用 Codex 建议：小改通道单回合仅限 1 条编码声明（多个独立单元走正式表）；无 `USER_INPUT` 的完整可读轨迹允许按本回合扫描（缺 `transcriptPath` 仍拒绝）；`files=` 可选且填了则校验锁。
  2. `tests/test_context_budget.py` 仅上调 `rules/AGENTS.md`（`580 -> 600`）与 `SKILL.md`（`3,760 -> 3,820`）两项上限，总预算维持 `17,000`。
  3. 并发分派：纯宿主逻辑（`gemini_adapter.py`、`edit-gate.py`、`plan-gate.py`、`tests/test_edit_gate.py`、`tests/test_plan_gate.py`）由独立 `Codex 执行` 或主会话完成；随包文档及中文镜像统一打包给同一单元避免冲突。考虑本批涉及与核心兼容紧密耦合的轨迹结果关联细节且需核对真实 AGY 格式，建议由主会话一次串行完成全部改动（或拆为两个不相交并发单元：宿主层代码与测试 + 文档与手册），并统一接受对面厂商审查。

