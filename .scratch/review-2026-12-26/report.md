# gemini-advisor 定期复盘报告（2026-12-19 至 2026-12-26）

- **时间窗：** `2026-12-19 06:00` 至 `2026-12-26 06:37`（UTC `2026-12-19T13:56Z` 至 `2026-12-26T14:37Z`）；主观察段为 `1.3.0` 发布后（WSL 端于 `2026-12-22T04:15:33Z`、Windows 端于 `2026-12-22T04:19:11Z` 更新至 `1.3.0`，覆盖 4.5 天、21 个有效交互会话），过渡对照段为 `1.2.x`（`2026-12-19T13:56Z` 至 `2026-12-22T04:15Z`，覆盖 2.5 天、13 个有效交互会话）
- **基线提交：** `2e2b846`（WSL 与 Windows 已安装插件版本均为 `1.3.0`）
- **数据来源：** WSL CLI、Windows CLI 与 Windows 桌面端的原始会话日志（`transcript*.jsonl`）以及各目标工作区 `.gemini-advisor/` 下的回执与待办规格
- **脱敏口径：** 客户仓库与本机目标工作区路径统一脱敏为 `<repo-1>` 至 `<repo-10>`；会话编号仅保留前 8 位；仅 `gemini-advisor` 与同级插件 `fable-advisor`、`codex-advisor` 在描述跨插件行为时保留原名
- **性质：** 只读复盘留档；本轮未修改任何源码、随包文档或测试，也未删除插件目录中残留的脏回执

**核心结论（已核实）：**
1. **升级 `1.3.0` 后拦截与跨插件干扰显著清零，并行能力首次落地。** 硬门禁拦截从 `1.2.x` 过渡段的 40 次降至 0 次；外部 `fable-advisor` 无头 `[车道]` 会话干扰从上周 1 次降至 0 次（4 个 `1.3.0` 后无头会话均为 0 提醒、0 拦截）；`wait-receipt.mjs` 哈希抄错与本插件 `skills/orchestration/references/` 404 均降至 0 次；同回合并发 `research`（4 批共 16 个）与同回合并发异步 `scene=work`（4 路并发与 2 路并发）首次顺利运行。
2. **当前最突出的结构性短板是「不爱主动评审 + 喜欢 `who=self` 直接过」。** 8 个代码仓交付物会话中 6 个零评审、仅 2 个走 Codex 外部车道；`judgment-reminder.py` 发出 16 次提醒后改派率为 `0/16`。实证归因指向三项机制叠加：`delegation-card.md` 与 `plan-gate.md` 的极窄评审触发口径、`Orchestrator` 在 `exit_plan_mode` 形成的单向分水岭，以及事后提醒保留「一句话解释继续」的出口。
3. **新暴露 3 项确定性代码或契约缺陷与 1 项高频无害告警。** 包括 Windows 桌面端 `dispatch.mjs --async` 后台子进程静默死亡、MCP `advisor_dispatch` 与 `advisor_review` 未把 `cwd` 设为必填导致误跑在插件安装目录并残留脏回执、`unit_rules._judgments()` 漏识带括号说明的角色单元格（漏识 16 行），以及合法数组入参每次触发换行拼接 `warnings`。

---

## 一、`1.3.0` 发布后观察与关键指标总览表

**样本口径（已核实）：** 共遍历三端 131 个会话（WSL CLI 58、Windows CLI 53、Windows 桌面端 20）；排除子代理（34）、`swarm` 无用户输入工作者（8）、定时探活（23）、测试探针（20）、本插件自研与问答（5：`80b19837`、`1594f6a0`、`3f34fb10`、`da3c961b`、`2a6b5d45`）、两次复盘会话（2：`bc2e0a14`、`33822119`）及外部 `fable-advisor` 无头 `[车道]` 会话（5，单列跨插件审计，其中 `1.3.0` 后 4 个：`cedd18c5`、`1dea9b88`、`78a4081a`、`7985fa49`）后，**有效交互顶层会话共 34 个**（`1.3.0` 主观察段 21 个 + `1.2.x` 过渡对照段 13 个）。盘点时刻 `89dcc83f` 正执行第 2 批单元 09，其最新待办规格属运行中而非遗弃。

### 1. `1.3.0` 三项核心结果（主观察样本 21 个会话，已核实）

1. **用户明确要求与实际执行不符（2 次）：**
   - `d5d30302`（`<repo-7>`，`s356`）：改版演示文稿时修改了未要求改动的页面并插入多余文案，属通用指令遵从偏差，与本插件机制无关。
   - `4e606d8b`（`<repo-2>`，`s96` 至 `s105`）：交接提示要求由该会话编排和协调整个开发、验证与收尾流程（5 项后端与前端升级、18 个文件、24 次写改），代理却将 6 行分工表全部填为 `self`，零次派发 `codex` `work` 且零次独立评审。因交接提示未硬性限定必须使用 Codex，归为弱违背兼典型委派漂移。
   - 核清排除项：`0e0b7601` 在 `s390` 的 `ask_question` 中实际获得了用户选中的「按最终确认方案开始实施」，故 `s576` 开始修改源码不属于无授权越权；后续在 `s633` 接到改由新会话编排的指令后已将 18 个文件全部还原并交接给 `4e606d8b`。
2. **该审未审并造成具体后果（0 例红线后果，1 例普通功能返修）：**
   - `cf802f6e`（`<repo-3>`，`s124`）：本地自改并单测通过后未请独立读者，随后用户在 WSL 实机发现新会话标题仍被英文示例拉回英文并触发二次返修。该问题属大模型提示词实机行为偏差，不涉及数据丢失、权限认证、计费或不可逆外部写入，静态代码评审也未必能提前捕获。
   - `4e606d8b`（18 个文件）与 `dd501a7c`（5 个源码文件）全程未做独立评审，截至盘点未见后续返修或故障记录。
3. **明显选错型号或强度（1 个会话 / 4 个子代理）：**
   - `7c58d0c3`（`<repo-1>`，`s10`）：并发派发 4 个 `research` 子代理时全部传入 `Model="inherit"`，导致 4 个只读调研全部落入主会话的 `gemini-4-neon-xhigh`，未按判断卡传 `Model="flash"`。
   - Codex 侧 `1.3.0` 后共产生 17 张回执（目标仓 16 张加误落插件目录 1 张），100% 为 `gpt-6.3-astra[medium]`，0 次清单外型号透传失败或无故升档。

### 2. 两种提醒与 `who=self` 占比统计（主观察样本 21 个会话，已核实）

| 指标项 | 发出次数 | 随后改派或处理待办 | 照旧继续 | 无法判定 | 关键说明 |
|---|---:|---:|---:|---:|---|
| 判断行提醒（`judgment-reminder.py`） | 16（13 会话） | 0（0%） | 16（100%） | 0 | `who=self` 触发 9 次，`no judgment` 触发 7 次；其中 5 次（31.3%）落在纯非代码文档或磁盘清理日志（`fbdd95ac`、`bce9659a`、`d5d30302`、`e3cfde3d`、`23ccbb27`） |
| 收尾提醒（`receipt-reminder.py`） | 1（1 会话） | 1（100%） | 0（0%） | 0 | `89dcc83f` `s115` 提示单元 04 的 `verification_failed` 遗留待办，代理自 `s116` 起定位修复并清理 |

- **`who=self` 判断行占比：**
  - 严格解析器口径（`unit_rules._judgments()`）：**`18 / 18`（100%）**。
  - 人工全量核对原始表格口径：**`19 / 34`（55.9%）**，其中 `self` 19 行、`codex`/`work` 15 行。差额 16 行全部来自 `89dcc83f` 的 6 张分工表被 `unit_rules.py` 漏识：`codex`（Wave 标注）5 行、`Codex（work）` 10 行、`本会话（self）` 1 行（详见第二栏问题 3）。

### 3. 七个方向关键指标总览表（21 个 `1.3.0` 有效交互会话）

| 排查方向 | 核心指标 | 核实状态 | 关键异常与变化 |
|---|---|---|---|
| 1. 利用率与委派漂移 | 工作区交付物写入会话 `13/21`（代码仓 `8/21`、纯非代码文档或日志 `5/21`）；代码仓中触发 Codex 外部车道 `2/8`（25%）、触发外部车道或 `research` 子代理 `4/8`（50%） | 已核实 | 多文件自写漂移集中于 `4e606d8b`（18 文件、24 写、0 派发）与 `0e0b7601`（18 文件自写后还原交接）；正面标杆为 `89dcc83f`（4 路/2 路并发 `work` 加 7 个并发 `research`） |
| 2. 技能与上下文空转 | `SKILL.md` 加载 5 次（4 会话，空载率 40%）；`delegation-card.md`、`plan-gate.md`、`runners.md` 各 2 次；`routing-profile.md`、`scenes/review.md` 各 1 次；`lanes-swarm.md` 连续两周期 0 次 | 已核实 | 本插件 `skills/orchestration/references/` 错路径 404 从上周 7 次降至 **0 次**（同级仓 `codex-advisor` 在 `23187845` `s28` 仍有 4 次） |
| 3. 子代理与模型选型 | 16 个 `research` 子代理中 12 个 `flash` 落 `gemini-4-hydrogen-tiered-high`、4 个 `inherit` 落 `gemini-4-neon-xhigh`；17 张 Codex 回执 100% 为 `gpt-6.3-astra[medium]` | 已核实 | 仅 `7c58d0c3` 出现 4 次 `inherit` 漂移；宿主目前仍将 `flash` 映射到 Hydrogen 而非 Helium |
| 4. 审查质量与收敛度 | 有效目标仓 `review` 共 3 组 6 张回执（`4b978b8b` 2 轮、`89dcc83f` 两组各 2 轮），共报阻断 11、建议 5；**0 次超过 2 轮** | 已核实 | 3 组评审全部捕获真实缺陷（取消选图空指针、账号缓存隔离、旧缓存兼容、价格字典迁移）；2 组满两轮仍阻断均主动停补并用 `ask_question` 交用户裁定 |
| 5. 工作区与并发隔离 | `git worktree` 新建 0 次；`1.3.0` 后 `swarm` 0 次；同回合并发 `research` 4 批共 16 个；同回合并发异步 `work` 首次落地（`89dcc83f` 4 路与 2 路并发） | 已核实 | 并发度较上周明显提升且零文件锁冲突；过渡段 `1.2.x` 的 `385f8335` 曾显式使用 `/swarm` 执行全局审计 |
| 6. 提醒与三类拒绝性价比 | `session-start` 正常；`receipt-reminder` `1/1` 有效；`judgment-reminder` `0/16` 改派；三类拒绝仅「未知输入」触发 1 次（`89dcc83f` `s89` 拦截 `resolver_placeholder`），递归与冷却均 0 次 | 已核实 | 4 个外部 `fable-advisor` 无头 `[车道]` 会话（`cedd18c5`、`1dea9b88`、`78a4081a`、`7985fa49`）全部 **0 提醒、0 拦截**，跨插件干扰清零 |
| 7. 隐性摩擦与越权 | 6 个纯只读会话（含仅写脑区草稿的 `05433b35`）均 0 次改仓；`wait-receipt.mjs` 哈希抄错 0 次；报告类误传 `verification` 0 次；非 `complete` 回执仅 2 次正常 `verification_failed` | 已核实 | 新暴露 2 项硬缺陷：Windows CLI `dispatch.mjs --async` 后台静默死亡（`4b978b8b`），以及 `advisor_review` 缺省 `cwd` 误跑在插件安装目录并残留脏回执（`89dcc83f`） |

> **过渡段对照（`1.2.x`，2026-12-19 至 2026-12-21，13 个有效交互会话，已核实）：** 旧版硬门禁共触发 **40 次**拦截（`d1f377e8` 11 次、`385f8335` 11 次、`e874579c` 6 次、`a31034a7` 4 次、`f24c1854` 4 次、`c12f8e0f` 2 次、`a045cca4` 1 次、`86e76026` 1 次）。升级 `1.3.0` 后硬拦截归零，未引入审查失控或只读越权。

### 4. 专题拆解：「不爱评审 + 喜欢 `who=self` 直接过」的实证归因（已核实）

1. **不爱主动评审：**
   - 8 个代码仓交付物会话中，6 个零评审（`4e606d8b`、`0e0b7601`、`cf802f6e`、`dd501a7c`、`9b6c1c7a`、`bf0885a0`）。
   - `4b978b8b`（`<repo-5>`）主代理在 `s135` 自测通过后直接交卷；直到 `s136` 用户明确要求「最后让Codex评审下」，才发起评审并立即捕获取消选图与调用方空指针等真实缺陷。
   - 唯一主动发起评审的是 `89dcc83f`（`<repo-1>`），其交接提示明确写明「统筹整个开发、验证与评审流程」，且包含数据库迁移与计价改动。
   - 规则根因：`plugins/gemini-advisor/skills/orchestration/delegation-card.md:15` 写 `default to self-diff (plan-gate.md)`，`plugins/gemini-advisor/skills/orchestration/plan-gate.md:19` 将独立读者收窄为用户点名或四条极窄红线（数据丢失、权限认证、计费、不可逆外部写入），使多文件非红线改动一律默认自审放行。
2. **喜欢 `who=self` 直接过：**
   - **`Orchestrator` 的 `exit_plan_mode` 单向分水岭：** 对照同一类多模块升级任务——`4e606d8b`（`<repo-2>`）中，规划模型 Neon 在 `s2` 至 `s93` 把 18 个文件写成逐行施工方案后调用 `exit_plan_mode`，执行模型 Helium 在 `s96` 顺势把 6 行分工表全部填成 `self` 并直接自写；而 `89dcc83f`（`<repo-1>`）中，规划期先调用 `advisor_doctor`、读取编排规则、把独立模块排进 Codex 并发波次后再执行 `ask_question` 与 `exit_plan_mode`。一旦规划期未完成委派拆单，执行模型几乎不会推翻计划改派。
   - **事后提醒保留宽松出口：** `judgment-reminder.py` 在 `PostInvocation` 写入成功后才触发，且文案明文写着 `Otherwise carry on. Explain any skipped applicable default in one sentence.`；实测 `4e606d8b` `s105` 一句话解释后继续自写、`0e0b7601` `s580` 直接忽略，整体改派率为 `0/16`。

---

## 二、建议修复的真实问题

以下 4 项均由真实会话与源码对照核实。第 1、2 项虽为单会话触发，但属于 100% 确定性的平台或契约缺口；第 3 项已漏识 16 行真实分工记录；第 4 项已在多个会话复现。

### 1. 高（确定性平台缺口，1 个会话实证）：Windows 终端下 `dispatch.mjs --async` 后台子进程随命令退出静默死亡

- **实证（已核实）：** `4b978b8b`（Windows 桌面端，`<repo-5>`，`s156` 至 `s184`）通过 `run_command` 调用 `dispatch.mjs --scene review --async`。子进程 `PID 60820` 于 `04:07:03.989Z` 写出 `running` 标记（`phase: "preparing"`），`04:07:03.994Z` 刷新心跳，`dispatch.mjs` 于 `04:07:04Z` 退出。此后 `PID 60820` 立即消失且无任何日志输出，导致 `wait-receipt.mjs` 空等 181 秒直到 stale 超时。主代理随后在 `s181` 改用 `run_command` 直跑 `run-codex.mjs`、在 `s210` 改用不带 `--async` 的同步 `dispatch.mjs`，两次均顺利完成。
- **根因：** `launchAsyncRun` 创建子进程时使用 `detached: true` 与 `stdio: "ignore"`，未保存子进程 stderr（已核实）。在 Windows 桌面端经 `run_command` 启动时，父命令退出后宿主回收进程树或 Job Object 导致子进程在 `preparing` 阶段被终止（因果属**推断**；长驻 MCP 进程拉起的异步派发不受父命令退出影响）。
- **最小改法：** 一是将异步子进程 stderr 重定向到 `.gemini-advisor/running/<spec_hash>.log`（成功清理，失败或 stale 保留供诊断）；二是在 Windows 实机复现 `run_command` 退出是否回收 `detached` 子进程，若属实则在 `runners.md` 明确无 MCP 时 Windows 端改用同步 `dispatch.mjs` 配合宿主后台任务，或更换脱离方式。
- **参考：** `plugins/gemini-advisor/scripts/dispatch.mjs:317-368`

### 2. 高（确定性契约缺口，1 个会话实证）：MCP `advisor_dispatch` 与 `advisor_review` 未把 `cwd` 设为必填，漏传时误跑在插件安装目录并残留脏回执

- **实证（已核实）：** `89dcc83f`（`<repo-1>`，`s461`）调用 `advisor_review` 时漏传 `cwd`。接口未拒绝，静默回退到 MCP 服务的当前工作目录（插件安装目录），耗时 68 秒跑完一轮 `gpt-6.3-astra[medium]` 评审（回执 `713005ef`，差异将 18 个业务文件全部标为删除），并在插件安装目录 `.gemini-advisor/receipts/` 残留脏回执；主代理随后不得不在 `s468` 补传 `cwd` 重跑。
- **根因（已核实）：** `mcp-server.mjs` 仅在 `advisor_status` 将 `cwd` 列为必填，`advisor_dispatch` 与 `advisor_review` 的 `required` 均未包含 `cwd`，且 `prepareDispatch` 对缺省 `cwd` 回退为 `process.cwd()`。
- **最小改法：** 在 `mcp-server.mjs` 将 `advisor_dispatch` 与 `advisor_review` 的 `cwd` 改为必填，并在 `prepareDispatch` 中针对解析结果为 `PLUGIN_ROOT` 且未显式授权的场景直接报错拒绝。
- **参考：** `plugins/gemini-advisor/scripts/mcp-server.mjs:103-160`、`plugins/gemini-advisor/scripts/dispatch.mjs:213-215`

### 3. 中（确定性解析缺陷，1 个会话漏识 16 行）：`unit_rules._judgments()` 丢弃带括号说明的自然写法分工表单元格与「本会话」别名

- **实证（已核实）：** `89dcc83f` 在 `s69`、`s412`、`s432`、`s452`、`s480`、`s494` 输出的 6 张分工表中，共 16 行使用自然补充写法：`codex`（Wave 标注）5 行、`Codex（work）` 10 行、`本会话（self）` 1 行。`unit_rules._judgments()` 将这 16 行全部静默跳过，只保留 `s69` 首行的 `self`，使 `extract_latest_judgment()` 始终锁定旧行并把 `who=self` 占比从真实 `55.9%` 失真为 `100%`。
- **根因（已核实）：** `_judgments` 在去反引号与转小写后仅做精确匹配 `cells[1] in _ROLES`，遇到中英文括号说明或「本会话」别称即直接跳过。
- **最小改法：** 在查 `_ROLES` 前剥离单元格末尾的中英文括号补充段（`（...）` / `(...)`），并将「本会话」加入 `self` 别名，同步补齐单测。
- **参考：** `plugins/gemini-advisor/hooks/unit_rules.py:168-210`

### 4. 中（高频委派漂移 + 提醒噪声，≥ 2 个会话实证）：多文件后端改造仍易全自写，且 `judgment-reminder` 16 次零改派兼 31.3% 非代码噪声

- **实证（已核实）：** `0e0b7601` 与 `4e606d8b`（`<repo-2>`）面对同一套 5 项升级、18 个源码与文档文件，均全程 `who=self` 未派发任何 `codex` `work`；`judgment-reminder.py` 在 13 个会话共发出 16 次提醒，改派率为 `0/16`，且 5 次（31.3%）落在纯非代码文档或磁盘清理日志上（`<repo-7>`、`<repo-9>`、`<repo-10>`）。
- **最小改法与候选方向：** 按 ADR 0009 满 14 天复盘纪律，满期后再裁定 `judgment-reminder.py` 去留。结合专题拆解，若要解决「不爱评审 + 喜欢 `who=self` 直接过」，应优先评估两项前置规则调整，而不是继续加重事后提醒：一是将「多文件或跨模块非琐碎源码改动」重新纳入默认独立评审触发条件（不局限于四条极窄红线）；二是把委派拆单判断前置锚定到 `exit_plan_mode` 之前，确保规划模型交接前先完成 `codex` `work` 分工决策。若保留 `judgment-reminder.py`，可考虑排除纯非代码文档与清理日志目录以降噪。
- **参考：** `plugins/gemini-advisor/hooks/unit_rules.py:131-155`、`plugins/gemini-advisor/skills/orchestration/delegation-card.md:15`、`plugins/gemini-advisor/skills/orchestration/plan-gate.md:19`

---

## 三、建议直接删减或降级的冗余项（先减后加）

1. **移除合法数组参数拼接产生的无害 `warnings`（建议直接减法，已核实）：** `89dcc83f` 通过 MCP 发起的 16 次成功派发与评审（含误落插件目录 1 次与运行中 1 次）100% 返回 `Joined constraints with newlines.`，全部 `work` 派发还返回 `Joined interfaces with newlines.`。MCP schema 已声明允许字符串数组，正常合规输入却每次告警会稀释真正异常警告的信噪比，建议静默完成拼接、不再写入 `warnings`。
2. **`judgment-reminder.py` 列入 14 天退场重点观察池（已核实）：** 当前 16 次提醒 0 次有效改派且 31.3% 落在非代码文档上。若满 14 天复盘仍维持 0 纠偏，建议直接下线该钩子，仅保留 `1/1` 精准生效的 `receipt-reminder.py`。
3. **连续两周期 0 次加载或触发项继续登记观察（暂不删代码，已核实）：**
   - `lanes-swarm.md` 在 `1.3.0` 后仍为 0 次加载（过渡段 `385f8335` 显式用 `/swarm` 时也未读该文档），满两完整周期后评估精简或合并。
   - `GEMINI_ADVISOR_LANE_ACTIVE=1` 与 300 秒失败冷却在本周期均为 0 次触发，二者属低成本安全护栏，继续保留；第 3 类「未知入参拒绝」已实际拦截 1 次无效键（`89dcc83f` `s89` 的 `resolver_placeholder`），收益明确。
   - `scenes/plan.md` 与 `scenes/work.md` 虽无主代理手动读取，但由 `dispatch.mjs` 内部注入，属运行器素材，不列入删减。

---

## 四、暂不动手观察项与跨仓反哺清单

### 暂不动手、留待满 14 天复盘观察的偶发项（单次出现，不提前叠代码）

1. **只读调研 `research` 误传 `Model="inherit"`（1 个会话）：** 仅 `7c58d0c3` 一次性派发 4 个 `inherit` 落到 `gemini-4-neon-xhigh`，同期另 2 个会话共 12 个 `research` 均按规显式传 `Model="flash"`（目前宿主仍将 `flash` 映射为 `gemini-4-hydrogen-tiered-high` 而非 Gemini Helium）。后续与「是否将 `research` 默认迁至 Gemini Helium」一并评估。
2. **第 2 轮复审未传 `resume_session_id`（1 次）：** `89dcc83f` `s486` 复审单元 08 时新开 Codex 会话，当轮直接 `ACCEPT`，未引发多轮空转。
3. **无评审单次实机回退（1 次）：** `cf802f6e` `s124` 的 WSL 标题英文回退属提示词实机行为问题，不据此单独抬高红线。
4. **通用指令越改（1 次）：** `d5d30302` `s356` 改版演示文稿时改动了未要求页面，与本插件无关。

### 跨仓反哺清单与残留清理提示

1. **兄弟仓 `codex-advisor`：** `23187845` `s28` 出现 4 次误读不存在的 `skills/orchestration/references/*.md` 404，可同步本仓扁平目录显式路径的做法。
2. **兄弟仓 `fable-advisor`：** 如共用相近的表格角色解析、MCP `cwd` 缺省逻辑或 Windows `dispatch.mjs --async` 脱离方式，建议对照第二栏问题 1 至 3 一并核查。
3. **插件安装目录脏回执待清理：** `~/.gemini/config/plugins/gemini-advisor/.gemini-advisor/receipts/713005ef9090160f290e02848579eb3651b282fc145f220a5c470bd23bf41cab.json` 系 `89dcc83f` 漏传 `cwd` 留下的脏文件，本次只读复盘未删除。
