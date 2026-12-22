# 0007 — 轻量获批分工表门禁、去全盘 Git 依赖与严格跨厂商审查

- **Status**: accepted（2026-12-19 完成实施、全部 18 条验证命令与 6 项隔离端到端场景通过，Codex 文档与集成终审阻断项及 Gemini 核心终审均已关闭；2026-12-19 椰椰选定选项 C 简化跨周期摘要重算逻辑，并按 `P6` 将审查失败上限修正为按载体各计 2 次，Windows 桌面端 GUI 实时钩子读取子代理日志待人工核验；2026-12-22 追记：决策 1–6 的无状态批准周期、强制对面厂商闭环、两轮上限硬停与 `review_sha256` 冻结字段已由 [ADR 0009](0009-reminders-not-refusals-and-surface-alignment.md) 撤回）
- **Date**: 2026-12-19
- **影响范围**:
  - 钩子与核心：`plugins/gemini-advisor/hooks.json`、`hooks/gate_core.py`、`hooks/unit_rules.py`、`hooks/gemini_adapter.py`、`hooks/edit-gate.py`、`hooks/plan-gate.py`、`hooks/command-gate.py`、`hooks/receipt-gate.py`、`hooks/session-start.py`、`hooks/run-hook.sh`、`hooks/run-hook.cmd`；**移除** `plugins/gemini-advisor/hooks/read-gate.py`。
  - 运行器与 MCP：`plugins/gemini-advisor/scripts/runner-common.mjs`、`run-codex.mjs`、`dispatch.mjs`、`mcp-server.mjs`、`wait-receipt.mjs`。
  - 随包文档与中文孪生：`rules/AGENTS.md`，`skills/orchestration/` 下的 `SKILL.md`、`delegation-card.md`、`plan-gate.md`、`lanes-swarm.md`、`runners.md`、`routing-profile.md`、`scenes/review.md`，以及对应 `docs/zh/**`、`README.md`。
  - 协调件与测试：`CONTEXT.md`、`AGENTS.md`、`.scratch/light-gate-1-2/spec.md`、`tests/replay/**` 及 `tests/test_*.py`、`tests/test_*.cjs`（**移除** `tests/test_read_gate.py`）。
- **关联**: 修订 [ADR 0001](0001-agy-swarm-and-codex-dual-lane-fork.md) 第 36 行（`swarm` 写作者强制 `share`/`branch`）与 [ADR 0004](0004-swimlane-workflow-native-agy-and-thin-mcp.md) 决策 2、4、5（并行默认、Gemini 评审拨盘、单文件差异与摘要）；取代 [ADR 0006](0006-gate-core-numbered-approval-and-session-coverage.md) 决策 1（移出 Git 状态）、决策 5、决策 6、决策 8（下线 `read-gate`），并局部修订 ADR 0006 决策 2、4、7、10。前置依据：[`.scratch/review-2026-12-19/report.md`](../../.scratch/review-2026-12-19/report.md)、[`.scratch/review-2026-12-19/direction.md`](../../.scratch/review-2026-12-19/direction.md)、[`.scratch/review-2026-12-19/probes.md`](../../.scratch/review-2026-12-19/probes.md)。

## 背景

### 1. 历史归因修正（取代 ADR 0006 背景第 4 条的动机表述）
- 2026-12-19 独立回查证实，`70115ac0`（`2026-12-14`，`gemini-advisor 1.1.0` 提交 `ab9ff55`，非 Git 父目录下嵌套子仓）改用 Python/PowerShell 写盘的直接动机是保护 **GBK（CP936）编码**，不是逃避 `edit-gate`（全会话对 `.java` 调写工具为 `0` 次，对 UTF-8 文档正常调写工具 `51` 次）。
- 该次零审查提交 `a7fcfb3` 由 `1.1.0` 多项设计缺陷叠加导致：`edit-gate` 把任意含合法 `Unit:` 行的 `exit_plan_mode` 视作已批准、上下文压缩清空开场判断卡、`receipt-gate` 只扫 `pending/`、`command-gate` 不管 `git commit`、且用户直令提交。事后补审回执 `c04929476` 报 `REJECT`（6 项阻断，其中 3 项位于已执行测试库的 `.scratch` SQL 脚本），因此「获批编程表必须过审或 `豁免验收` 才闭环」仍须保留。

### 2. ADR 0006 全盘 Git 指纹门禁的 4 天实测后果（`2026-12-15` 至 `2026-12-19`）
- 4 个写盘会话的工作区根全部是非 Git 目录或不含 `.git` 的父目录（`0/4` 根为 Git 仓），重型验收覆盖实际生效 `0/4`。
- 多子仓大脏目录触发 5 秒 Git 超时雪崩（`868f53d4` 仅读文件墙钟区间并集 **24.3 分钟 / 1,457 秒**、逐次累加 **44.3 分钟 / 2,659 秒**，并导致 `plan-gate` 超时失效开放），`<repo-6>` 状态文件膨胀至 **2.32 MB** 且 Stop 钩子静默未拦。
- 非 Git 工作区 `scene=work` 5/5 假失败（`git_status_failed`），且 `60b9e861` 受误报与运行器 `nextAction` 提示引导而手动删除待办契约 5 次；多子仓回执与父工作区基线双向断链；外部插件运行标记触发 1 次 Stop 误拦事件并覆盖外部 `[车道]` 最终报告。
- `21d09ff4` 因 MCP 未校验未知键及 2 轮上限仅绑定 `resume_session_id`，失控跑了 11 轮 `FRESH` 审查。
- `read-gate.py` 0 次拦截仍造成 7 个非雪崩会话 534 秒墙钟并集 / 988 秒累加开销；`run-hook.sh` 与 `run-hook.cmd` 存在双重 Python 探测且 Windows 端缺少命令快筛。
- 并行规则仅列禁止条款且插件自加 Git 隔离限制，`routing-profile.md` 将四场景全配在 `gpt-6.3-astra[medium]`，导致 `swarm` 零触发、跨厂商审查单向。

### 3. 前置实机探针定论（`agy` / `agy.exe` `1.6.1`，见 `probes.md`）
1. **探针 A（子代理日志实时读取）：** WSL CLI（`31055a20` → `35d1816d`，`parse_ms` `0.28–0.31` ms）与 Windows CLI（`0f0e195a` → `78d49f2b`，`parse_ms` `0.68–0.76` ms）均证实父会话收到回报后的 `PreToolUse` 与 `Stop` 钩子可按 `logAbsoluteUri` 实时读到子代理最后一次 `send_message` 裁决。父会话等待子代理唤醒时会触发一次 `Stop`（此时尚无回报），故收尾门禁必须允许在途审查挂起。
2. **探针 B（并发异步 `scene=work`）：** 两条不相交车道真实并行重叠约 `22.8 s`，均 `complete` 且单测退出码 `0`，`makeSlug` 同名标题不碰撞，旧 `changed_files` 与 `work_snapshot` 确实相互混入兄弟车道文件与 `__pycache__`。
3. **附带核查：** `9a008a13` 7 条带写入动词命令交付物写入为 `0` 次；`tests/test_shipped_wording.py:71` 禁止随包文件出现外部插件目录字面量。

## 决策

1. **信任边界与放行信号重述（取代 ADR 0006 决策 1）。**
   - 门禁定位为防惯性偷懒（单行 `who=self` 跳过拍板）与压缩遗忘，不再按敌对偷改假设扫描全盘 Git 状态。
   - 放行信号仅认三类：**用户原话、运行器回执、宿主记录的子会话裁决**（彻底移出 Git 状态）。

2. **去全盘 Git 基线与无状态批准周期（取代 ADR 0006 决策 5 的基线部分，修订决策 2）。**
   - 移除 `SessionStart` 全盘 Git 基线、全盘 blob 覆盖/工作快照、`state/sessions/*.json`、`current-baseline.json` 与 `豁免验收` 快照。
   - 保留 `Plan-ID: P<n>`、用户中文独立口令（`批准 P<n>`、`撤销 P<n>`、`豁免验收`）及 `edit-gate` 持续拒绝（无首拒锁）。
   - 批准周期标识为 `plan_id + approval_step_index`；保留所有未闭环批准周期集合，展示新表不静默抹除旧表闭环义务；已被更晚批准周期覆盖且在覆盖前获有效验收的旧表保持闭环，无需新增可变状态文件或「不可变闭环回执」。
   - `gate_core.py` 拆分为 `prepare(session)` → `evaluate(session)` 两阶段纯函数，仅对有机会闭环的 Codex `ACCEPT` 回执计算范围内文件 sha256。
   - 展示与解析统一采用标准三列 Markdown 分工表（`| 单元 | 执行方 | 依据 |` / `| Unit | Who | Basis |`，可选第 4 列 `范围`/`Files`），`Plan-ID:` 使用 `^Plan-ID:\s*(P[0-9]+)\b` 精确提取编号，`执行方` 列识别自然写法（`主会话`/`self`、`Codex 执行`/`codex/work`/`work`、`蜂群`/`swarm`、`调研`/`research`、`交叉审查`/`Codex 审查`/`Gemini 审查`/`codex/review`/`review`、`Codex 规划`/`plan`、`Codex 核查`/`check`），`Codex:` 默认展示 12 位短哈希并支持 12–64 位唯一前缀匹配；所有表格与复杂标记扫描基于 `_visible_lines` 忽略代码块围栏；去掉表内强制 `files=`，保留旧单行 `Unit:` 作为解析回退，并将范围全属协调件或只读/仅提交交接的 `who=self` 单元归类为非编程单元。

3. **严格对面厂商交叉审查与取消单 `work` 免审（修订 ADR 0004 决策 2、4，取代 ADR 0006 决策 5 的直覆条款）。**
   - `who=self` 与 `who=swarm` 编程单元（Gemini 写）→ Codex `advisor_review`（GPT）评审，冻结审查范围内文件原始字节 sha256（闭环时比对一次，不调 Git）。
   - `who=codex scene=work` 编程单元（GPT 写）→ 原生只读 Gemini `invoke_subagent` 评审（常规 `Model="flash"`、深度 `Model="pro"`，路由档案在 `## Codex scenes` 表外新增独立拨盘 `gemini-4-hydrogen[high*, xhigh]`）；取消单个 `work` 单元免审直闭环特例。
   - 子代理契约：派审首行 `Review: P<n> unit=<u1[,u2]>`，次行 JSON 数组 `Files: [...]` 并声明只读；回报前两行 `Verdict: ACCEPT` 或 `Verdict: REJECT` 与 `Blocking: <n>`。钩子按父轨迹 `logAbsoluteUri`（`urllib.request.url2pathname`）直读子代理日志最后一次 `send_message`，不挂 `PreToolUse(invoke_subagent)`。
   - `@verifier` 保留为蜂群内部开发期互审与回归测试手段，不作门禁闭环信号。

4. **六项轻量审查约束与按载体两轮上限（修订 ADR 0006 决策 7）。**
   1. 状态完结，且 `verdict == ACCEPT`、`blocking_count == 0`。
   2. 契约冻结时刻（Codex）或子代理创建时刻（Gemini）晚于当前表批准时刻及最后一次已知写入（写工具调用或工作回执完成）；不得用异步回执完成时刻比较。
   3. 审查范围路径集合非空，覆盖 `可选表内范围 ∪ 批准后写工具改动文件 ∪ work 回执 spec_files`（纯命令写盘 GBK 改动由 `advisor_review` 传入非空 `Files` 并冻结 sha256 兜底）；子代理派审支持 `Review: P<n> unit=<u1[,u2]|all>`。
   4. `no_diff: true` 在 `Files` 非空且文件存在时不整体禁用（已跟踪删除文件记 `<deleted>`，不可用 `no_diff: true` 跳过）。
   5. Codex `advisor_review` 回执在分工表闭环时核对一次范围内文件原始字节 sha256（不调 Git）。
   6. 非 `ACCEPT` 裁决（含 `REJECT`、`ACCEPT-WITH-REWORK`）按批准周期在任一载体累计满 2 次（`max(Codex 失败数, Gemini 失败数) >= 2`）即停手，不绑定 `resume_session_id`；`edit_gate`、`plan_gate`、`command_gate` 与 `PreToolUse(call_mcp_tool)`（任一载体达上限后拦截后续 `gemini-advisor_codex` `advisor_review` 调用）共同执行硬停。

5. **收尾挂起与已闭环提交交接（修订 ADR 0006 决策 4、10）。**
   - `receipt-gate` 在存在本表仍在运行的审查子代理或新鲜运行标记的异步任务时返回 `allow` 允许挂起等待；区分运行中、格式错误、日志不可读与失联；所有拒绝与续跑提示对路径数加截断上限。
   - 维持规划阶段只读；`plan_gate` 对已闭环分工表放行仅含只读/提交交接意图（不编辑交付物）的 `exit_plan_mode` 交由执行模型提交，同时 `edit_gate` 仍持续拒绝交付物编辑。
   - `_parse()` 仅对含 `who=` 的行与 `Plan-ID:` 表声明区做严格校验，支持标准三列 Markdown 分工表与旧单行 `Unit:` 兼容回退，避免正文进度引用误判；同表单元名必须唯一；格式拒绝内联三列 Markdown 分工表示例与 `skills/orchestration/plan-gate.md` 文档路径。

6. **按派发目录收齐回执与通用外部标记忽略（修复报告问题 2、4）。**
   - `gemini_adapter.py` 从工作区根、`cwd` 及父轨迹中 MCP/CLI 派发记录可解析的 `cwd` 读取 `.gemini-advisor/{receipts,pending,running}`（不递归扫描目录），按完整 `spec_hash` 去重并统一换算工作区坐标。
   - 外部运行标记主要随移除整树 Git 扫描而消解；若写工具记录中出现，仅匹配结构受限通用正则 `^\.[a-z0-9-]+-advisor/running/[0-9a-f]{64}\.json$`（不写入受 `tests/test_shipped_wording.py:71` 禁止的字面量）。

7. **逐文件差异与 `spec.files` 工作摘要（取代 ADR 0006 决策 6，修复报告问题 3 与探针 B 污染）。**
   - `scene=work` 在运行前后仅对 `spec.files` 计算原始字节 SHA-256 判 `changed_files` 与 `no_diff`，删除对 `collectChangedFiles()`、`collectWorkSnapshot()` 的依赖；混合表主动锁覆盖表内显式委派路径（如有）与在途 `pending`/`running` `work` 契约的 `spec_files`，`work` 回执完成后对应 `spec_files` 自动释放进入 R3 可修补集合（保留目录前缀边界防越界）。
   - `advisor_review` 按单文件向上查找最近 `.git` 取 `git diff HEAD -- <file>`（显式 `base_ref` 不存在则显式失败），未跟踪、无 `HEAD`、非 Git 或仓外文件附全文；GBK 解码失败时输出路径与编码诊断并保持原始字节冻结。
   - `receipt_version: 1` 增补 `dispatch_id`、`review_frozen_at`、`review_files`、`review_sha256`、`plan_id`、`unit_names`；不再写 `work_snapshot` 与 `coverage_snapshot`；`emitReceipt()` 写盘失败时显式报错并保留 `pending/`。

8. **MCP 校验、短哈希与异步默认（修复报告问题 5、8 及第三栏第 3 项）。**
   - `mcp-server.mjs` 按 `inputSchema.properties` 校验所有工具参数并拒绝未知键（`session_id` 提示改为 `resume_session_id`）；`advisor_status` 必填 `cwd`。
   - `wait-receipt.mjs` 与 `advisor_status` 支持 8–12 位唯一十六进制前缀匹配，`buildAwaitCommand()` 输出 12 位短前缀；推荐默认使用 `async: true`。

9. **下线 `read-gate` 与消除启动器双重 Python 探测（取代 ADR 0006 决策 8，修复报告第三栏第 1、2 项）。**
   - 从 `hooks.json` 与启动器移除 `read-gate.py`，删除读取分类、读取历史与命令输出统计。
   - `run-hook.sh` 与 `run-hook.cmd` 移除每次调用前的 `python -c` 版本探测；仅在解释器缺失时回退；Windows `command-gate` 增加原生 `findstr /i` 临时缓冲快筛（不展开不可信 JSON 为批处理变量，异常回退 Python）。

10. **分层并行正向默认与非 Git `swarm` `inherit` 准入（修订 ADR 0001 第 36 行、ADR 0004 决策 2）。**
    - 常驻文档压缩腾预算（严守 `17,000` 字符总预算与各文件上限，同步 `docs/zh/**` 与权威文档）：无依赖调研默认同回合并发 `research`；文件不相交、无依赖且无共享锁的后端工作默认同回合并发异步 `scene=work`，全部返回后合并审查。
    - `swarm` 保持窄入口，对齐宿主 `native_swarm_coordination/SKILL.md:244-254`，非 Git 目录里文件不相交且无共享锁的写作者允许 `workspace: "inherit"`，`files=` 并入最终审查范围；`wt-1`/`wt-2` 仅限 Git 工作树隔离；移除 `lanes-swarm.md:17` 的 `with no_diff: true`。

## 未采纳

- **保留全盘 Git 基线与全盘逐文件 blob 指纹：** 4 天实测生效 `0/4` 且触发 24.3 分钟超时雪崩、2.32 MB 状态膨胀与跨插件误拦。
- **在 `agy` 内套娃无头跑 `run-agy.mjs` 作 Gemini 评审载体：** 引入嵌套环境变量继承与跨插件标记风险，已由原生子代理日志直读替代。
- **把蜂群 `@verifier` 当门禁闭环信号：** 蜂群 Gemini 写作者场景属同厂商互审且看板存储未做实测，先留作内部质量手段。
- **新增运行器写「不可变闭环回执」：** 额外引入闭环步骤，改用无状态批准周期与覆盖判定替代。
- **Node 运行器调 Python 读父轨迹的跨语言桥：** 已改用 `PreToolUse(call_mcp_tool)` 在任一载体达上限后拦截后续 `advisor_review` 调用并在关口层硬停。
- **Windows `run-hook.cmd` 引入 `node.exe` 快筛：** 与启动 Python 同属解释器冷启动开销。
- **强制所有 `who=self` 单元必填 `files=` 或允许规划模型直接执行 `git commit`：** 保留小改体验与规划只读边界。

## 已知缺口与重开条件

暂不为以下 4 类场景造重型防御机制；**重开触发条件：** 任一被审计会话出现对应漏网事实。
1. 非编排 / 单模型模式下，0 次写工具、0 张分工表、纯命令行写盘（缺口宽度取决于运行模式，GBK 小改是正常形态）。
2. `ACCEPT` 闭环后不调写工具也不开新表，纯命令行偷改再提交。
3. Gemini 子代理创建后至闭环前，主会话纯命令行修补 `work` 返回的文件。
4. 已被更晚编程表覆盖且在覆盖前获有效 `ACCEPT` 的旧编程表不再跨周期重算 `review_sha256`（仅由当前最新编程表与覆盖前未获 `ACCEPT` 的旧表核对盘面摘要；纯调研表不会触发历史闭环）。（2026-12-19 椰椰按选项 C 选定，优先降低日常使用阻力并由定期复盘兜底。）

此外：Windows 桌面端 GUI 窗口内实时钩子读取子代理日志未在自动化环境实测，实施验收阶段须标注待用户核验。

## 复盘条件

本方案落地并运行两周或累计 `30` 个交付物编辑会话（先到为准）后按 `docs/agents/periodic-review.md` 复盘：
1. 任一上述 3 类已知缺口出现真实漏网事实 → 评估在提交入口补索引范围校验或挂 `PreToolUse(invoke_subagent)` 冻结摘要。
2. `edit_gate`、`plan_gate`、`command_gate` 或 `receipt_gate` 因判定错误误拒 `≥ 1` 次 → 先补 `tests/replay/` 回放用例再修 `gate_core.py`。
3. 审查子代理因等待期间误判或格式解析失败导致无谓续跑 `≥ 2` 次 → 复核子代理生命周期判定与契约提示文案。
4. 并行异步 `scene=work` 或 `swarm` `inherit` 引发文件写串 `≥ 1` 次 → 收紧对应隔离条件。

## 决策门核对

本次涉及门禁架构重构、公开接口（钩子判定、回执字段、`mcp-server` 校验、短哈希）、推翻 ADR 0006 多项已定决策及调整跨厂商路由，触发决策类型门第 1、2、3 项：
- **盲双轨与合并：** 主会话独立规划与 `codex` `scene=plan`（回执 `2a3b17e7a215b5c5fbe7c1c3be343cc0013bdcc351628009ea625bd3dd296696`）已按四栏合并记入 `.scratch/light-gate-1-2/spec.md` 第二节。
- **用户拍板：** 信任边界与 5 项大方向定夺、总规格、标准三列 Markdown 分工表规范与 `Plan-ID: P1` 已于 `2026-12-19` 获椰椰批准并移交新会话实施；实施与全量验收通过后转为 `accepted`。
