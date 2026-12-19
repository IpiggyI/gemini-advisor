# gemini-advisor 定期复盘报告（2026-12-15 至 2026-12-19）

- **时间窗：** `2026-12-15 08:16`（最近一次门禁核心层更新）至 `2026-12-19 05:56`
- **基线提交：** `8b59911`（WSL 与 Windows 已安装副本均与 `8b59911` 一致）
- **数据来源：** WSL CLI、Windows CLI、Windows 桌面端的原始会话日志（`transcript*.jsonl`、`conversation_summaries.db`）与各工作区 `.gemini-advisor/` 状态文件及回执
- **脱敏口径：** 客户仓库与本地工作区路径统一脱敏为 `<repo-1>` 至 `<repo-7>` 与 `<lane-repo-3>`；会话编号仅保留前 8 位
- **性质：** 只读复盘留档，已结合 2026-12-19 两轮交叉复核意见、椰椰补充的三条方向性问题与 U2 并行补丁修订；本轮未修改任何源码或随包文档

**核心结论（已核实）：**
1. **本周期验收覆盖一次也未真正生效。** 4 个写盘会话的工作区根全部是非 Git 目录或不含 `.git` 的父目录（`0/4` 根为 Git 仓）；非 Git 工作区 `<repo-1>`、`<repo-5>` 的状态文件 `repos` 为空且全部 `ACCEPT` 回执均无 `coverage_snapshot`；多子仓 `<repo-4>` 建基线反复超时未落盘；多子仓 `<repo-6>` 因惰性重建清空 `dirty`、子仓回执双向断链且 Stop 钩子静默未拦。
2. 新门禁核心层在大体量多子仓、非 Git 目录和跨插件并存三种场景下暴露出严重缺陷，其中以「未跟踪大目录 5 秒 Git 超时触发反复重建雪崩（`868f53d4` 仅读文件墙钟区间并集 **24.3 分钟 / 1,457 秒**、逐次调用累加 **44.3 分钟 / 2,659 秒**，并导致 `plan-gate` 超时失效开放）」与「跨插件标记文件触发 1 次 Stop 误拦事件并覆盖外部 `[车道]` 报告」影响最大。
3. **方向性结构失衡（U1–U3，已核实事实 + 推断因果）：** 已核实事实包括：插件在 `swarm` 写作者规则里强绑 Git 隔离（`share`/`branch` 与 `wt-1`/`wt-2` 固定工作树槽位，源于插件自身规则而非宿主限制），规则对并行仅写禁止条款，宿主 `swarm` 内置技能设 `disable-model-invocation: true` 且工具声明严禁自启，文档未把并发 `research` 与并发异步 `work` 写成默认动作；同时路由与门禁把 `work`/`review` 全部落在 `gpt-6.3-astra`、缺少 GPT 产出由 Gemini 评审的反向路径，且本周期 `swarm` 零触发（Gemini 独立审查可走并发只读子代理而不依赖 `swarm`，受 `swarm` 零触发直接影响的是委派型 Gemini 并行写入）。上述因素共同压低本周期并行度、使 `swarm` 零触发，并导致 Gemini 利用率偏低与跨厂商审查单向，因本周期无对照样本，该因果归因属**推断**。

---

## 一、关键指标总览表

**样本口径（已核实）：** 遍历 WSL CLI、Windows CLI 与 Windows 桌面端共 35 个会话；排除本复盘会话（1）、修改本插件自身会话（1，`ff3a8f67`）、定时探活会话（12）、纯问候与纯环境变量测试探针（3：`085b7d6d`、`c8b6e61a`、`8f0c284c`）、`fable-advisor` 无头 `[车道]` 会话（4，单独审计跨插件干扰）及子代理会话（6，单独统计模型分布）后，**有效交互顶层会话共 8 个**（分布于 `<repo-1>` 至 `<repo-2>`、`<repo-4>` 至 `<repo-7>`），其中 3 个编辑了交付物、1 个仅编辑 `.scratch/` 协调件、4 个为纯只读排查或分析。`8f0c284c` 与 `1e4d40ac` 被同一外部标记文件拦下，合并为 1 次跨插件 Stop 干扰事件单列审计。

| 排查方向 | 核心指标（8 个有效交互会话口径） | 核实状态 | 关键异常摘录 |
|---|---|---|---|
| 1. 利用率与委派漂移 | 交付物编辑会话 `3/8`；触发 `advisor_review` `3/3`（100%）；触发 `scene=work` `1/3`（`60b9e861` 5 次且全部返回 `git_status_failed`） | 已核实 | `21d09ff4` 在 `<repo-5>` 改 12 个后端/测试文件（81 次编辑）全程 `who=self`，0 次 `work` 与 `plan`；根为 Git 仓的写盘会话 `0/4` |
| 2. 技能与上下文空转 | `SKILL.md` 加载 5 次、`plan-gate.md` 6 次、`delegation-card.md` 5 次（空载率 0%）；`lanes-swarm.md`、`scenes/work.md`、`scenes/check.md` 均 0 次 | 已核实 | `4/4` 写盘会话共 7 次错读不存在的 `skills/orchestration/references/` 路径，其中 3 次紧跟 `plan-gate` 格式拒绝 |
| 3. 子代理与模型选型 | Codex 27 张交互回执 100% 为 `gpt-6.3-astra[medium]`；6 个原生子代理中 4 个显式 `flash`（落 `gemini-4-hydrogen-tiered-high`），2 个深度审计 `pro`（落 `gemini-4-hydrogen-tiered-xhigh`） | 已核实 | 未出现子代理默认继承主会话 `gemini-4-neon[xhigh]` 或 Codex 无故升档 |
| 4. 审查质量与收敛度 | 21 张交互 `review` 回执共报阻断 45、建议 14、罕见 6；阻断段内 3 条 `rare` 均属凭据泄露或数据丢失类无条件阻断 | 已核实 | `21d09ff4` 失控跑了 11 轮 `FRESH` 审查；`7b11eba4` 放行项后续未引发返修（`bc4dea14` 核实系现场未替换旧包） |
| 5. 工作区与并发隔离 | `swarm` 与 `git worktree` 新建数均为 0 | 已核实 | `lanes-swarm.md` 仍要求脏树汇总审查传 `no_diff: true`，与新覆盖快照冲突（`ff3a8f67` 回执 `50557585` 已复现） |
| 6. 门禁与防御性价比 | 8 会话内仅 `plan-gate` 拦截 9 次、`receipt-gate` 拦截 1 次（`60b9e861` `s170`，非 Git 仓假失败遗留待办）；另 1 次跨插件 Stop 误拦事件波及被排除的 `8f0c284c` 与 `[车道]` `1e4d40ac`；`edit-gate` 与 `command-gate` 为 0 | 已核实 | `read-gate` 0 拦截，8 会话 591 次读取耗时 3,647 秒逐次累加 / 1,991 秒墙钟并集（排除 `868f53d4` 其余 7 会话 430 次读取为 988 秒累加 / 534 秒并集） |
| 7. 隐性摩擦与越权 | 4 个只读会话均 0 次写盘（无越权）；`wait-receipt.mjs` 哈希抄错在 `3/3` 有效交互会话中复现 4 次（另在被排除自研会话 `ff3a8f67` 复现 1 次）；`21d09ff4` 的 `async: false` 11/11 次卡满 50 秒转后台 | 已核实 | `async: false` 实际代价为每次多 1 个往返回合；1 例外部 `[车道]` 会话（`1e4d40ac`）被 Stop 钩子覆盖最终报告 |

### ADR 0006 四项复盘条件核对（已核实）

1. **R1/R2 只记录数据（8 交互会话 `read-budget` 记录 565 条读取日志、368 条命令输出；与 591 次 `read_file` 工具调用的差额含 404/未落盘读取）：** `r1_gemini` 命中 20 次（16 次会话草稿、4 次宿主输出），`r1_gpt` 命中 3 次（全为宿主输出）；`r2_gemini` 命中 94 次（含图片、技能文档与会话草稿噪声）；`r2_gpt` 命中 275 次，因未检查豁免标记，其中 **162 次（58.9%）是主代理正在编辑的自有文件或协调件**。命令输出最大 10,318 字节，0 次超 32 KB。**未达到 80% 有效率与净节省门槛，不能升格拦截。**
2. **判定错误误拒 ≥ 1 次：** **已触发。** 含 `plan-gate` 误拒（见问题 7）、非 Git 仓 `60b9e861` `s170` Stop 误拦（1 次），以及跨插件 `.fable-advisor/` 误拦事件（1 次事件波及 2 个会话）。
3. **`豁免验收` 与审查覆盖次数对比：** **字面已触发（1 次豁免 > 0 次 Git 仓有效审查覆盖）。** `<repo-1>` 与 `<repo-5>` 为非 Git 目录，`<repo-6>` 的子仓 `ACCEPT` 回执未被适配层读取，因此有效覆盖计数为 0；须注明 `7b11eba4` `s336` 那 1 次 `豁免验收` 是椰椰在第 2 轮审查后主动接受 1 项畸形入参低频阻断（见 `s334`、`s335`），并非被未覆盖文件拦截逼迫。
4. **收尾续跑后仍未覆盖结束 ≥ 3 次：** **无法判定。** `<repo-6>` 3 个会话共 13 个回合的 Stop 钩子均静默未拦（见问题 1），非 Git 工作区无会话改动可判定（跨插件波及的 `8f0c284c` 已归为探针排除）。

---

## 二、建议修复的真实问题

以下 11 项问题（含 9 项缺陷与 2 项方向性问题）均由真实会话与源码对照核实。涉及修改 ADR 0001 / ADR 0004 / ADR 0006 已定决策的改法已标注 **需走决策门**；修改 `gate_core.py` 的改动按 ADR 0006 复盘条件 2 须先补 `tests/replay/` 回放用例。

### 1. 严重：多子仓大脏目录触发 5 秒 Git 超时雪崩、`<repo-6>` 收尾静默失效与钩子超时失效开放

- **实证：**
  - `868f53d4`（`<repo-4>`，含 4 个嵌套子仓，其中 1 个子仓有 8,882 个未跟踪 `.svg`/`.zip`/`.rar` 文件，已核实）：`SessionStart` 建基线失败且未生成 `state/sessions/*.json`。此后 161 次 `read_file` 与 8 次 `exit_plan_mode` 每次都在 `load_state` 重试全盘基线采集，每次触发 5 秒超时后丢弃结果且不落盘。该会话 161 次 `read_file` 的**墙钟区间并集耗时为 1,457 秒（24.3 分钟）**，逐次调用时长累加为 **2,659 秒（44.3 分钟）**，单次中位数 15 秒、峰值 62 秒；步骤 `s265` 的 `exit_plan_mode` 耗时 11 秒超过 10 秒钩子上限，直接失效开放放行了一份不含任何 `Unit:` 行的方案。
  - `7b11eba4`、`a27cefb2`、`bc4dea14`（`<repo-6>`，含 13 个嵌套子仓与 12,601 个原有脏/未跟踪文件，已核实）：3 个会话的 `SessionStart` 全部超时失败（开场卡顿 9–12 秒），随后首次 `read_file` 以 `baseline_source="lazy"` 重建并按逻辑清空 `dirty`。12,601 个原有脏文件全部被当成本会话改动，导致 `7b11eba4` 每次 `exit_plan_mode` 耗时 9–11 秒、`edit_file` 最长 15 秒；其中 291 个原有脏文件进入子仓审查快照亦归因于此（见问题 4）。此外 `7b11eba4` 步骤 `s338` 在 `s336` 豁免闭环之后仍重列 `P2` 并在耗时 11 秒后被放行（而 `s356` 按已闭环拒绝），极可能是第二次超时失效开放（**推断**）。用户回复 `豁免验收` 后，全部 12,601 条路径被写入会话状态文件使其膨胀至 **2.32 MB**。
  - **`<repo-6>` 收尾关口静默失效（已核实现象 + 推断根因）：** 上述 3 个会话共 13 条用户消息，`Stop hook blocked termination` 与 `Uncovered files` 均为 **0 次**。**已核实反证**表明并非“采集超时或 Git 报错导致 `load_session` 返回空而放行”：`plugins/gemini-advisor/hooks/receipt-gate.py:80-89` 仅在 `load_session` 返回非空且 `stop_gate(evaluate(session))` 执行完毕后才调用 `tally_commands` 与 `apply_state_patch`；实查 3 个会话状态文件与 `read-budget` 日志均证实收尾钩子完整跑完——`7b11eba4` 的 `last_cmd_tally_step=361`（共 363 步）且 7 个回合 `bucket` 全部在 `read` 之后交错写入了 `command_output`（且 `s348` 至 `s355` 之间无 `read_file`/`edit_file`，正是 `s348` 结束时的 `receipt-gate.py` 落盘了 2.32 MB `waiver` 与 `closed_plans: ["P2"]`）；`a27cefb2` 为 `last_cmd_tally_step=182`（共 184 步，状态文件 mtime 晚于末轮回复 10 秒）；`bc4dea14` 为 `last_cmd_tally_step=72`（共 74 步，mtime 晚于末轮回复 13 秒）。桌面端 `language_server.log` 与 `main.log` 未记录钩子日志，无法取得 stderr。按 `7b11eba4` 豁免快照实测，`gate_core.py:495` 无上限拼接 12,601 条未覆盖路径产生的 stdout JSON 高达 **2,186,780 字节（约 2.14 MB）**，而同一桌面端在 `60b9e861` `s170` 对约 400 字节的 Stop 响应正常拦截，因此高可疑原因为超长 stdout 被宿主截断或丢弃（**推断**）。此外尚有两种未排除解释：钩子在写完状态后、输出 stdout 前触达 20 秒超时，或宿主传入的 `terminationReason` 非 `NO_TOOL_CALL`，可在复现探针中一并区分（**推断**）。
- **根因（已核实）：** `_git` 硬编码 5 秒超时且 `collect_baseline` 对所有未跟踪文件全量调用 `git hash-object`；`SessionStart` 捕获 `SubprocessError` 后不写入降级状态文件引发反复失败重建；`load_state` 的 `lazy` 分支先全量哈希再清空 `dirty`；`_uncovered` 无上限拼接全部路径（代码事实已核实，其导致 `<repo-6>` 收尾静默失效的因果仍属**推断**）。
- **修复排序风险（已核实）：** 若只修性能超时和 stdout 路径截断，而不调整 `lazy` 清空 `dirty` 语义，钩子恢复正常拦截后 `<repo-6>` 每个回合都会被 12,601 条原有脏文件误报拦住。
- **改法与门禁：**
  1. 保留 Git blob OID 作为快照对齐键（`gate_core.py:296-311`、`runner-common.mjs:335-363`），仅把 `mtime + size` 用作预筛，与基线一致的文件跳过 `git hash-object`；`gemini_adapter.py:230-233` 的 `lazy` 分支改为只采集 `head_oid`，不再先全量哈希再丢弃结果。
  2. 建基线超时或失败时将失败状态持久化记入 `state/sessions/*.json` 防止死循环；`_uncovered`（`gate_core.py:495`）对输出路径数量加截断上限（附总计数）。不采纳“仅采集本会话写工具动过的仓库”，因为命令行写盘触碰哪个子仓无法事先判定，会重新放开 ADR 0006 背景第 4 条要堵的“命令行写盘再跨子仓提交”路径。
  3. 调整 `lazy` 清空 `dirty` 或建基线失败后的未覆盖判定语义 **需走决策门（改动 ADR 0006 决策 2、5）**，并在改 `gate_core.py` 前先补 `tests/replay/` 回放用例（待拍板项见第四栏）。
- **参考：** `plugins/gemini-advisor/hooks/gate_core.py:296-311`、`plugins/gemini-advisor/hooks/gate_core.py:494-505`、`plugins/gemini-advisor/hooks/gate_core.py:591-594`、`plugins/gemini-advisor/hooks/gate_core.py:645-746`、`plugins/gemini-advisor/hooks/gemini_adapter.py:218-241`、`plugins/gemini-advisor/hooks/session-start.py:122-128`、`plugins/gemini-advisor/hooks/receipt-gate.py:80-89`、`plugins/gemini-advisor/scripts/runner-common.mjs:335-363`、`plugins/gemini-advisor/hooks.json:11-75`

### 2. 严重：跨插件标记文件触发 Stop 钩子误拦并覆盖外部 `[车道]` 最终报告（已核实）

- **实证（1 次事件、波及 2 个会话）：**
  - `8f0c284c`（`<repo-3>`，已归为纯环境变量探针排除出有效样本）步骤 `s5`（`02:46:53Z`）与 `1e4d40ac`（`<lane-repo-3>`，`fable-advisor` 启动的只读无头 `[车道]` 会话）步骤 `s57`（`02:48:40Z`，间隔 107 秒）被**同一个**外部标记文件（`.fable-advisor/running/` 下哈希前 8 位 `f89a5cab`）拦下。
  - `1e4d40ac` 步骤 `s56` 已产出完整架构方案，Stop 钩子强制续跑一轮后，步骤 `s58` 输出的 2 行“请批准 `豁免验收`”覆盖了无头车道的最终消息。
- **根因：** `EXEMPT_DIR_PREFIXES` 与 `runner-common.mjs` 仅排除 `.gemini-advisor/` 而未排除 `.fable-advisor/`。另经核查，`fable-advisor` 的 `plugin/scripts/run-agy.mjs:113` 实际设置的是 `FABLE_LANE_ACTIVE=1`，在 `fable-advisor` 源码仓库与 Windows 已安装插件中搜索 `GEMINI_ADVISOR_SKIP_CARD` 均为 0 处；且 `1e4d40ac` 步骤 `s1` 仍收到了 `SessionStart` 注入的判断卡。
- **改法与门禁：**
  1. 在 `EXEMPT_DIR_PREFIXES`（`gate_core.py:67-69`）与 `runner-common.mjs:402` 的协调件正则中补充 `.fable-advisor/`。仅此一项即可消除本次事件。
  2. 若为外部无头车道增加环境变量跳过全部钩子（如统一对齐 `FABLE_LANE_ACTIVE=1`），**前置条件是先实测环境变量能否从 `agy` 进程透传至钩子子进程**；该改动 **需走决策门（改动 ADR 0006 决策 10）**。
  3. 不采纳“仅采集本会话触碰子仓”改法（理由同问题 1，避免漏判命令行跨子仓写盘）；若对非 Git 父目录增加扫仓深度/数量上限，**需走决策门（改动 ADR 0006 决策 5）**。
- **参考：** `plugins/gemini-advisor/hooks/gate_core.py:67-69`、`plugins/gemini-advisor/hooks/gate_core.py:626-633`、`plugins/gemini-advisor/hooks/session-start.py:130-132`、`plugins/gemini-advisor/hooks/receipt-gate.py:69-93`、`plugins/gemini-advisor/scripts/runner-common.mjs:401-403`、`fable-advisor` 仓 `plugin/scripts/run-agy.mjs:113`

### 3. 严重：非 Git 工作区导致 `scene=work` 100% 假失败并触发收尾误拦

- **证据说明（已核实，1 个会话直接证据 + 代码确定性缺陷）：** `60b9e861`（`<repo-1>`，非 Git 目录）5 次 `scene=work` 派发（回执 `fb81d763`、`5b7d2238`、`f11f12ee`、`604c9a71`、`6d3e09e0`）在 Codex 成功改完代码且全部测试返回 0 后，均被标记为 `error_class: "git_status_failed"` 并跳过清理 `.gemini-advisor/pending/`，导致步骤 `s170` 被 `receipt-gate` 阻断，主代理被迫手动 `Remove-Item` 删除待办契约。另 `21d09ff4`（`<repo-5>`，非 Git 目录）未派发过 `work`，全部 11 次 `advisor_review` 被迫传 `no_diff: true`；其“间接丧失 `work` 车道可用性”属 **推断**。
- **根因（已核实）：** `discoverRepos` 在非 Git 目录回退返回 `[root]`，`collectWorkSnapshot` 与 `collectReviewDiff` 随后对其执行 `git status` 或 `git rev-parse` 必然报错，触发 `run-codex.mjs` 的 `git_status_failed` 分支并保留待办文件。
- **最小改法：** `collectWorkSnapshot` 先检查是否为 Git 仓；无 Git 仓时不在 `work_snapshot` 里写入没有消费方的 `sha256`（非 Git 仓钩子无会话改动可覆盖），改为在运行前后对 `spec.files` 做内容摘要比较以计算 `changed_files` 并维持 `run-codex.mjs:902-904` 的 `no_diff` 判定，验证通过即落 `complete` 并清理 `pending`。`collectReviewDiff` 在非 Git 仓自动跳过自动 diff 并在契约中注明无 Git 仓。
- **全插件 Git 绑定清单与宿主能力核对（已核实）：**
  1. **会话基线与验收覆盖：** 非 Git 工作区根使 `repos` 为空，无法追踪本会话改动与审查覆盖（本周期写盘会话 `0/4` 根为 Git 仓，`gate_core.py:645-746`、`gemini_adapter.py:218-241`）。
  2. **运行器工作快照与自动 diff：** `collectWorkSnapshot` 与 `collectReviewDiff` 对非 Git 目录执行 `git status` / `git rev-parse` 直接失败（本项缺陷，`runner-common.mjs:311-327`、`runner-common.mjs:365-379`、`runner-common.mjs:447-462`、`run-codex.mjs:876-932`）。
  3. **第 2 层验收命令：** `SKILL.md:35` 与 `runners.md:24` 写死 `git diff HEAD -- <Files>` 与 `git status --porcelain -- <Files>`。
  4. **`swarm` 写作者工作区隔离（插件自身限制，非宿主上限）：** 插件规则强制写作者用 `share` 或 `branch`、`inherit` 仅限只读者（`rules/AGENTS.md:5`、`delegation-card.md:15`、`lanes-swarm.md:11`，源自 ADR 0001 第 36 行与 ADR 0004 决策 2）。但宿主内置技能 `native_swarm_coordination/SKILL.md:244-254`（WSL 与 Windows 副本一致）明确写明：文件不相交且无共享构建或版本库锁的并行写作者默认使用 `workspace: "inherit"`，仅在构建/版本库锁重叠或改动耦合时使用 `share`，且 `share` 失败或不支持时立即退回 `inherit`。因此“非 Git 目录无法并行派发 `swarm`”是插件规则所致，并非宿主限制（此前另一会话 `80b19837` `s63` 曾将该插件规则误述为宿主无法建立隔离工作区）。非 Git 或非 Git 父目录在本周期写盘工作区中占 `4/4`，属主要工作形态而非边角情形；放宽 `swarm` 写作者 `inherit` 准入 **需走决策门（改动 ADR 0001 第 36 行、ADR 0004 决策 2）**。
  5. **固定并发工作树槽位 `wt-1`、`wt-2`：** `lanes-swarm.md:13` 把并发写入导向 Git 工作树固定槽位 `wt-1`、`wt-2`，并以 `git reset --hard <baseline>` 与 `git clean -fd` 清理复用，直接绑定 Git 工作树机制。
- **参考：** `plugins/gemini-advisor/scripts/runner-common.mjs:311-327`、`plugins/gemini-advisor/scripts/runner-common.mjs:365-379`、`plugins/gemini-advisor/scripts/runner-common.mjs:447-462`、`plugins/gemini-advisor/scripts/run-codex.mjs:876-932`、`plugins/gemini-advisor/hooks/gate_core.py:645-746`、`plugins/gemini-advisor/hooks/gemini_adapter.py:218-241`、`plugins/gemini-advisor/rules/AGENTS.md:5`、`plugins/gemini-advisor/skills/orchestration/delegation-card.md:15`、`plugins/gemini-advisor/skills/orchestration/lanes-swarm.md:11,13`、`plugins/gemini-advisor/skills/orchestration/SKILL.md:35`、`plugins/gemini-advisor/skills/orchestration/runners.md:24`、`native_swarm_coordination/SKILL.md:244-254`、`docs/adr/0001-agy-swarm-and-codex-dual-lane-fork.md:36`、`docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md:55`

### 4. 严重：多子仓工作区下，子仓回执与父工作区会话基线双向断链

- **证据说明（已核实，1 个会话直接证据 + 代码确定性缺陷）：** `7b11eba4`（`<repo-6>`）工作区根无 `.git`，主代理以两个子仓各自为 `cwd` 调用 `advisor_review`（4 张回执：`a901262e`、`84b14ab8`、`97f2012f`、`e0b7bee7`），回执分别写入各子仓 `.gemini-advisor/receipts/`。
- **根因（已核实）：** ① `gemini_adapter._session_receipts` 只扫描 `cwd` 与 `workspace_root`（父目录），**不扫描 `state["repos"]` 里的子仓回执目录**，因此 `84b14ab8` 的 `ACCEPT` 回执对门禁不可见；② `runner-common.sessionRepos` 只查 `cwd` 与 `root` 下的 `current-baseline.json`，**不向上查找父工作区基线**，使子仓送审退化为对比 `HEAD`。注：本会话 291 个原有脏文件进入快照的直接原因是问题 1 的 `lazy` 清空 `dirty`（即使找到父基线，对比基准仍是 `HEAD`），而非单纯断链。
- **最小改法与实施顺序依赖：** `_session_receipts` 遍历 `state["repos"]` 中每个基线仓库加载回执（按 `spec_hash` 去重）；`sessionRepos` 在当前目录未命中时向上最多 2 层父目录查找包含当前仓库键的 `current-baseline.json`。**实施依赖：运行器向上查父基线必须在问题 1 修复之后实施**，否则 `runner-common.mjs:450` 会把单子仓审查范围从 1 个子仓放大到父基线全部 13 个仓库的 12,601 个文件。
- **参考：** `plugins/gemini-advisor/hooks/gemini_adapter.py:264-271`、`plugins/gemini-advisor/scripts/runner-common.mjs:287-307`、`plugins/gemini-advisor/scripts/runner-common.mjs:450`

### 5. 高：MCP 未校验未知参数且审查 2 轮上限仅绑定 `resume_session_id`，造成 11 轮审查空转

- **证据说明（已核实，1 个会话直接证据 + 代码确定性缺陷）：** `21d09ff4`（`<repo-5>`）连续启动 **11 轮** `advisor_review`，全部落盘为 `FRESH` 新会话：其中 **8 轮**未传续用 ID（`s471`、`s534`、`s679`、`s736`、`s785`、`s826`、`s998`、`s1087`），**3 轮**误传键名 `session_id`（`s1049`、`s1124`、`s1149`）；另有 `s1047` 1 次误传调用因同时带 `verification` 被拒、未启动。上述 11 轮全部传 `async: false` 并卡满 50 秒转后台，实际代价是每次多出 1 个往返回合（审查期间在后台继续运行，并非净浪费 9 分钟）。另 `60b9e861` `s132` 缺失 `cwd` 调 `advisor_status` 时回退到插件安装目录并返回误导性 `not_found`。
- **根因（已核实）：** `mcp-server.mjs` 在 `inputSchema` 声明了 `additionalProperties: false`，但在 `tools/call` 分发时只拦截了 `advisor_review` 的 `verification`，未校验其他未知键；`dispatch.mjs` 仅在 `resume_session_id` 非空时才调用 `countCompletedReviewRounds`。
- **改法与门禁：**
  1. `mcp-server.mjs` 对每个工具按 `inputSchema.properties` 做白名单校验，遇未知键报错并提示相近合法键（如 `session_id` 提示改为 `resume_session_id`）；`advisor_status` 缺失 `cwd` 直接报错。
  2. 跨新会话审查 2 轮上限需按 ADR 0006 决策 1 绑定用户信号重置；候选口径为“最近一条用户消息之后已完成的非 `ACCEPT` 审查数”（`21d09ff4` 的 11 轮全部位于用户消息 `s310` 之后）。因运行器读不到会话记录，计数落点需专门设计，且 **需走决策门（改动 ADR 0006 决策 7）**。
- **参考：** `plugins/gemini-advisor/scripts/mcp-server.mjs:138-165`、`plugins/gemini-advisor/scripts/mcp-server.mjs:317-318`、`plugins/gemini-advisor/scripts/mcp-server.mjs:620-648`、`plugins/gemini-advisor/scripts/dispatch.mjs:280-288`

### 6. 高：上下文压缩后遗忘 `Unit:` 语法，且拒绝提示无样例引发连环拒绝与 404 翻找（已核实，原观察项升级）

- **实证（2 个会话，5 次格式拒绝中 4 次发生在压缩后）：**
  - `868f53d4` 压缩点在 `s200`、`s427`、`s672`；第 1 次压缩后的 3 份方案均无合法 `Unit:` 行：`s265`（0 行，11 秒超时被失效开放放行）、`s316`（0 行，拒）、`s318`（2 行无字段 `Unit:` 文字，拒），继而在 `s320`、`s322` 连续读错不存在的 `skills/orchestration/references/plan-gate.md`。
  - `21d09ff4` 压缩点在 `s411`、`s839`；第 2 次压缩后的 `s964`（0 行，拒）、`s966`（竖线分隔畸形行，拒），继而在 `s968` 读错不存在的 `skills/orchestration/references/plan-gate.md`。
- **根因：** `gate_core.py:439` 仅返回 `Declare at least one Unit: line.`，不含语法样例，也不提示含编程单元需 `Plan-ID` 与批准；代理在上下文压缩丢失语法细节后盲目试错并猜错文档路径。
- **最小改法：** 在 `gate_core.py:437-439` 的拒绝原因中内联完整的 `Unit:` 语法样例，并注明编程单元需要 `Plan-ID: P<n>` 与用户 `批准 P<n>`。改动前先补 `tests/replay/` 回放用例（ADR 0006 复盘条件 2）。
- **参考：** `plugins/gemini-advisor/hooks/gate_core.py:434-439`

### 7. 高：`plan-gate` 拒绝分类与规则边界冲突（已核实）

- **9 次拒绝精确分类（8 交互会话口径）：**
  1. **方案无合法 `Unit:` 行（格式拒绝，5 次）：** `868f53d4` `s316`（0 行）、`s318`（畸形行）；`21d09ff4` `s24`（0 行）、`s964`（0 行）、`s966`（畸形行）。注：`21d09ff4` 的 `/mem` 任务不在拒绝内（代理在 `s271`、`s278` 主动出表，`s289` 放行）。
  2. **无获批表（2 次）：** `868f53d4` `s328`（含 2 个 `who=self` 单元但均未写 `files=`）；`7b11eba4` `s155`（`Plan-ID: P1` 写在 ```` ```text ```` 代码块内被跳过）。
  3. **进度引用行误判畸形（1 次）：** `7b11eba4` `s203`（方案进度段写 ``- `Unit: fix-check-jdknife`：...已就位`` 被当成畸形声明）。
  4. **表已闭环（1 次）：** `7b11eba4` `s356`（用户要求 `提交本次改动`，编排者重列 `P2` 的 3 个 `who=self` 编程单元与 1 个审查单元交执行模型提交）。
- **改法、冲突与门禁（修改 `gate_core.py` 均须先补 `tests/replay/` 用例）：**
  1. **纯协调路径免批：** 原“按 `files=` 全协调放行”对本周期 9 次拒绝的覆盖数为 **0**（格式校验 `gate_core.py:468-471` 先于批准校验运行，且 `s328` 未写 `files=`）。如需支持纯协调免批，须补齐 `files=` 必填与格式前置条件，并 **需走决策门（改动 ADR 0006 决策 4）**。
  2. **已闭环表提交（规则冲突，需二选一）：** `gate_core.py:401-402` 拒绝原因要求直接运行 `git commit`，而 `skills/orchestration/SKILL.md:17` 规定规划阶段只允许只读动作；对已闭环表放行 `exit_plan_mode` 又列在 ADR 0006 的“未采纳”里。**需二选一并走决策门（改动 ADR 0006 决策 2、4 与“未采纳”，或修订 `SKILL.md:17` 允许提交交接）。**
  3. **代码块包裹 `Plan-ID:`：** 放开无标签围栏有副作用——粘贴的文件内容和工具输出常用无标签围栏，其中的 `Plan-ID:` 会被误当成当前表。若放宽围栏策略，**需走决策门（改动 ADR 0006 决策 2）**；否则维持跳过围栏并在拒绝原因提示勿用代码块包裹。
  4. **进度引用行：** `_parse` 仅把含 `who=` 或紧跟在 `Plan-ID:` 表下的 `Unit:` 行纳入严格语法校验，避免正文状态引用触发误拒（先补 `tests/replay/` 用例）。
- **参考：** `plugins/gemini-advisor/hooks/gate_core.py:81-96`、`plugins/gemini-advisor/hooks/gate_core.py:153-180`、`plugins/gemini-advisor/hooks/gate_core.py:400-403`、`plugins/gemini-advisor/hooks/gate_core.py:453-478`、`plugins/gemini-advisor/skills/orchestration/SKILL.md:17`、`plugins/gemini-advisor/hooks/edit-gate.py:16-17`

### 8. 中：64 位 `spec_hash` 在 `wait-receipt.mjs` 中 100% 复现抄写错位（已核实）

- **实证：** 8 个有效交互会话中所有 3 个调用 `wait-receipt.mjs` 的会话均至少抄错 1 次，共 **4 次**（`60b9e861` `s127` 漏 7 位、`s334` 中段乱码；`21d09ff4` `s827` 串拼上一次哈希后缀；`7b11eba4` `s264` 漏 4 位）。另在被排除的自研会话 `ff3a8f67` `s227` 复现 1 次（漏 15 位）作为旁证。
- **根因：** 64 位十六进制哈希超出模型稳定逐字抄录长度，`wait-receipt.mjs` 仅接受完整文件名精确匹配。
- **最小改法：** `wait-receipt.mjs` 与 `advisor_status` 支持 8–12 位唯一前缀匹配，`buildAwaitCommand` 直接输出 12 位短前缀；遇多文件前缀碰撞时明确列出候选哈希。
- **参考：** `plugins/gemini-advisor/scripts/wait-receipt.mjs:79-90`、`plugins/gemini-advisor/scripts/dispatch.mjs:64-69`

### 9. 中：参考文档路径反复 404，且 `lanes-swarm.md` 与覆盖快照规则冲突（已核实）

- **实证：**
  - `4/4` 写盘会话（`60b9e861`、`868f53d4`、`21d09ff4`、`7b11eba4`）共 7 次尝试读取不存在的 `skills/orchestration/references/plan-gate.md`（5 次）与 `skills/orchestration/references/delegation-card.md`（2 次），全部误猜成 `references/` 子目录，其中 **3 次紧跟在 `plan-gate` 格式拒绝之后**（`868f53d4` `s320`、`s322` 与 `21d09ff4` `s968`）。
  - `lanes-swarm.md:17` 仍指示脏工作树汇总审查传 `no_diff: true`，但 `dispatch.mjs` 在 `no_diff: true` 时不写 `coverage_snapshot`，导致审查 `ACCEPT` 也无法覆盖改动（已在自研回执 `50557585` 中实证）。
- **最小改法（含预算约束）：**
  1. `rules/AGENTS.md`（位于 `rules/` 下，不能写 `./plan-gate.md`）当前已用 **575/580 字符**，`delegation-card.md` 已用 **1,944/1,950 字符**（上限见 `tests/test_context_budget.py:11-12`），因此补充明确路径前必须先压缩腾出字符预算；可优先在 `SKILL.md`（3,742/3,760）与拒绝原因中消除对 `references/` 子目录的联想。
  2. 删除 `lanes-swarm.md:17` 的 `with no_diff: true`，改为依赖会话基线自动差异。
- **参考：** `plugins/gemini-advisor/rules/AGENTS.md:3-5`、`plugins/gemini-advisor/skills/orchestration/SKILL.md:13-36`、`plugins/gemini-advisor/skills/orchestration/lanes-swarm.md:15-17`、`tests/test_context_budget.py:11-12`

### 10. 方向：跨厂商审查单向、Gemini 利用率低（已核实，需走决策门）

> Gemini自己的模型用得太少了，比如GPT执行就可以用Gemini来评审，Gemini执行就用GPT评审，交叉着来

- **实证（已核实）：**
  - `docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md:93` 将第 3 层写为「跨厂商审查」，但 `plugins/gemini-advisor/skills/orchestration/routing-profile.md:9-14` 将 `plan`、`check`、`work`、`review` 四个场景全部配置为 `gpt-6.3-astra[medium]`（升级 `gpt-6.3-astra[high*, xhigh]`）；Gemini 改码可由 GPT 审，GPT 改码缺少由 Gemini 审的通道。
  - `plugins/gemini-advisor/hooks/gate_core.py:338-339` 规定仅当分工表唯一编程单元为 `who=codex scene=work` 时凭 `work_snapshot` 直接覆盖、不经任何审查；多单元则退回 `advisor_review`，仍是 GPT 审 GPT（如 `60b9e861` 的 5 次 `scene=work` 与 6 次 `advisor_review` 全部使用 `gpt-6.3-astra[medium]`）。
  - 本周期 8 个有效交互会话累计产生 27 张 Codex 回执（100% `gpt-6.3-astra[medium]`），而 Gemini 侧除主会话及 `Orchestrator` 执行模型 `who=self` 外仅派发 6 个原生子代理（`868f53d4` `s104` 3 个 `research`、`db6ec7ea` `s24` 2 个 `research`、`21d09ff4` `s193` 1 个 `browser`），委派型写入通道 `swarm` 为 0 次。
- **根因与约束（已核实）：**
  - 路由档案未提供 Gemini 审查通道，单 `work` 单元由回执直接覆盖。
  - ADR 0006 决策 1 规定门禁放行信号只认用户原话、Codex 回执与 git 状态，因此由主代理转述的 Gemini 审查结论不能作为硬放行信号；若要做成硬门禁，必须由主代理写不出来的载体承载（如无头运行器落盘回执，或钩子直接读取子代理独立会话记录）。
  - **实施排序约束：** `21d09ff4` 已发生 11 轮 `FRESH` 审查空转，交叉评审须排在问题 5 的跨新会话停手线修好之后，否则只会新增一条空转路径。
- **候选方向与门禁（不预设结论，需走决策门）：**
  - 方向 A（规则层轻方案）：先在判断卡与流程文档增加“GPT `work` 产出由独立 Gemini 评审者复核”的指引，不改动门禁放行信号（**需走决策门：改动 ADR 0004 决策 2、4**）。
  - 方向 B（硬门禁双向覆盖）：补齐防伪载体（无头运行器回执或钩子直读子代理记录），让 Gemini 审查结论具备与 Codex 同等的验收覆盖效力（**需走决策门：改动 ADR 0004 决策 2、4、5 与 ADR 0006 决策 1、5、7**）。
- **参考：** `docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md:52-55`、`docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md:69-82`、`docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md:93`、`docs/adr/0006-gate-core-numbered-approval-and-session-coverage.md:26`、`docs/adr/0006-gate-core-numbered-approval-and-session-coverage.md:37-46`、`docs/adr/0001-agy-swarm-and-codex-dual-lane-fork.md:37`、`plugins/gemini-advisor/skills/orchestration/routing-profile.md:9-14`、`plugins/gemini-advisor/hooks/gate_core.py:338-339`

### 11. 方向：并行利用率低、规则只有禁止条款（已核实，需走决策门）

> swarm的使用偏少，我认为多个改动或者调研等任务只要不是相互依赖或者冲突的话就可以并行不是么？

- **实证（已核实）：**
  - 本周期 3 个交付物编辑会话均存在文件不相交的单元未并行派发（须区分真实依赖与惯性串行）：
    - `60b9e861`：首轮 `s124` 与 `s162` 虽文件集合不相交，但 `s162` 依赖 `s124` 新增函数并联合跑单测；真正无代码依赖的不相交返工对 **`s252`（`02:20:27Z`，修阻断 1 所在的主脚本与单测）与 `s267`（`02:23:13Z`，修阻断 2 所在的钩子脚本与单测）** 仍被串行派出。
    - `7b11eba4`：`s160`（`Plan-ID: P2`）两个互不依赖的 `who=self` 单元分别修改两个独立子仓里各一个 Java 源文件，却在 `s163`（`07:55:36Z`）与 `s168`（`07:56:23Z`）串行执行。
    - `21d09ff4`：`s314`（`Plan-ID: P3`）把 12 个后端与测试文件打包为单个 `who=self` 单元串行推进；后续 `s975` 虽拆出 3 个 `files=` 不相交的 `who=self` 单元（测试单元依赖前两个实现单元）并在 `s978` 单回合并发调用 3 次 `edit_file`，仍全程停留在单一执行流内、未派发并行工作者。
  - 调研同样偏串行：8 个有效交互会话中仅 2 个会话派发过 `research` 子代理（`868f53d4` `s104` 并发 3 个 `flash`、`db6ec7ea` `s24` 并发 2 个 `pro`；`21d09ff4` `s193` 为 `browser` 而非 `research`），其余 6 个会话 `research` 为 0 次（含 `21d09ff4` 独自读文件 161 次），8 个主会话累计自读文件 591 次；`swarm` 与 `git worktree` 均为 0 次。
- **根因与约束（已核实）：**
  1. **规则只有禁止/限制条款叠加宿主自启限制（两层原因）：** 插件侧 `rules/AGENTS.md:5`、`delegation-card.md:15`、`lanes-swarm.md:3-7` 全部采用禁止或限制性措辞，且把 `swarm` 写作者与并发写入绑死在 Git `share`/`branch` 隔离及 `wt-1`/`wt-2` 槽位（见问题 3 清单）；宿主侧 3 份内置 `swarm` 技能（`native_swarm`、`native_swarm_coordination`、`native_swarm_sizing`）均标有 `disable-model-invocation: true` 与 `(Preview & Quota Heavy)` 阻止模型自加载，且宿主 `swarm` 工具声明原文限定 `ONLY call this tool when the user explicitly invoked /swarm, a skill you read explicitly instructs you to call it, or this conversation already has an active swarm. NEVER start or inspect a swarm on your own`（未加载技能时宿主是否做运行时硬拦截本周期**未实测**）。另 `gate_core.py:338-339` 仅在分工表只有 1 个 `who=codex scene=work` 编程单元时凭回执直覆，拆成多单元反而须补一轮审查，构成反向激励。
  2. **文档未把两种同回合并发写成默认动作（含字符预算约束）：** `delegation-card.md:14` 与 `SKILL.md:11` 只写 `research` 调用方式，未把“多个独立读取同回合并发”写成默认；`runners.md:10` 仅把 `async: true` 写为参数默认值，未把“多张文件不相交的异步 `work` 同回合发出”写成默认。三份常驻文档字符预算已近上限（`rules/AGENTS.md` 575/580、`delegation-card.md` 1,944/1,950、`SKILL.md` 3,742/3,760，见 `tests/test_context_budget.py`），加正向默认条款必须先删等量文字。
- **候选方向与门禁（三层分层，不预设结论，需走决策门）：**
  1. **并发 `invoke_subagent`（调研、只读核对、独立审查，已核实）：** 同一回合并发多个只读子代理（本周期 `868f53d4` `s104` 并发 3 个 `research`、`db6ec7ea` `s24` 并发 2 个 `research` 已实证），无消息板与监控者开销，无需合并分支，且完全不依赖 Git（注：用于规则层独立审查可行；若作硬门禁放行仍受 ADR 0006 决策 1 约束，见问题 10）。
  2. **并发异步 `advisor_dispatch(scene="work", async=true)`（独立后端实现，推断）：** 运行器仅按契约 `spec_hash` 锁定运行标记（`dispatch.mjs:337-343`），`unexpected_diff` 仅在 `report` 模式生效、`implement` 模式不因兄弟车道改文件报错（`run-codex.mjs:887-889`）；因本周期 `60b9e861` 的 5 次 `work` 全部串行、无实际并发日志样本，该路径能力标为**「推断」**，且受三条已核实限定约束：① 非 Git 工作区当前每张 `work` 回执均报 `git_status_failed`（问题 3），须等问题 3 修好后才在非 Git 项目可用；② 2 个及以上单元无法靠 `work_snapshot` 直接覆盖（`gate_core.py:338-339`），且 `collectWorkSnapshot`（`runner-common.mjs:365-379`）在每张回执结束时快照整个工作树、会包含另一条车道写到一半的文件，并发后必须补一轮合并审查；③ 随包规则当前把并发写入导向 `wt-1`、`wt-2` Git 工作树固定槽位（`lanes-swarm.md:13`，见问题 3 清单）。（另 `dispatch.mjs:333-334` 以 `slug` 命名待办契约文件，并发派发需避免同名 `title` 碰撞。）
  3. **原生 `swarm` 保持窄入口（部分核实）：** 仅留给工作者之间需直接协作接力或需多个 Gemini 工作者长时间并行修改独立模块等重场景。已核实：宿主内置 `swarm` 技能设 `disable-model-invocation: true`、工具声明禁止无授权自启，技能列表含 `swarm_monitor` 时需同回合拉起监控者（`native_swarm_coordination/SKILL.md:103`），且 Phase 0 探针 1c（`3b997601`）已实测子工作者屏蔽 MCP 与工作区插件钩子；对齐 `native_swarm_coordination/SKILL.md:244-254` 允许无共享锁写作者用 `workspace: "inherit"` 可兼容非 Git 目录（未加载技能时是否运行时硬拦截**未实测**）。
  4. **门禁：** 调整并行默认、放宽 `swarm` 写作者 `inherit` 准入与复核单 `work` 直覆特例 **均需走决策门（改动 ADR 0001 第 36 行、ADR 0004 决策 2、ADR 0006 决策 5）**。
- **参考：** `plugins/gemini-advisor/rules/AGENTS.md:5`、`plugins/gemini-advisor/skills/orchestration/delegation-card.md:13-15`、`plugins/gemini-advisor/skills/orchestration/lanes-swarm.md:3-13`、`plugins/gemini-advisor/skills/orchestration/runners.md:10`、`plugins/gemini-advisor/skills/orchestration/SKILL.md:11`、`plugins/gemini-advisor/scripts/dispatch.mjs:333-343`、`plugins/gemini-advisor/scripts/run-codex.mjs:887-889`、`plugins/gemini-advisor/scripts/runner-common.mjs:365-379`、`plugins/gemini-advisor/hooks/gate_core.py:338-339`、`native_swarm_coordination/SKILL.md:103`、`native_swarm_coordination/SKILL.md:244-254`、`tests/test_context_budget.py:10-17`、`.scratch/swimlane-1-0/issues/01-agy-hooks-and-mcp-probes.md:28-33`、`docs/adr/0001-agy-swarm-and-codex-dual-lane-fork.md:36`、`docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md:52-55`

---

## 三、建议直接删减或降级的冗余项（先减后加）

1. **直接删减 `r2_gpt` 统计逻辑，并下线或彻底轻量化 `read-gate.py`（已核实）：**
   - `r2_gpt` 未排除主代理自编文件，58.9% 命中为纯噪声，已证伪可直接删除。
   - `read-gate.py` 本周期 0 次拦截；排除受 Git 超时雪崩影响的 `868f53d4` 后，其余 7 个交互会话 430 次读取仍耗费 **534 秒墙钟并集 / 988 秒逐次累加**（均值 1.24 秒并集 / 2.30 秒累加），且非 Git 仓 `60b9e861` 亦达中位数 2.0 秒、87 秒并集 / 193 秒累加，证实这部分是钩子启动器本身开销而非 Git 采集。**下线 `read-gate` 需走决策门（改动 ADR 0006 决策 8）。**
2. **删减 `run-hook.sh` 与 `run-hook.cmd` 的双重 Python 探测，补齐 Windows 命令快筛（已核实）：**
   - **`run-hook.sh:23-32` 与 `run-hook.cmd:43-70` 均存在**每次触发先跑 `python -c "import sys..."` 探测再启动目标脚本的双重开销；且 Windows 端 `run-hook.cmd` 的 `command-gate` 缺少 `run-hook.sh:34-59` 的关键字快筛，使数百次常规 `run_command` 全部启动双次 Python 解释器。建议两端均直接尝试目标解释器失败再回退，并为 Windows `command-gate` 补齐快筛。
   - **参考：** `plugins/gemini-advisor/hooks/run-hook.cmd:43-70`、`plugins/gemini-advisor/hooks/run-hook.sh:23-59`
3. **收敛 `mcp-server.mjs` 的 50 秒 `async: false` 同步等待分支（已核实）：**
   - 真实审查任务通常超过 50 秒，`21d09ff4` 中 11/11 次 `async: false` 全部卡满 50 秒后退回 `wait-receipt.mjs`，每次多出 1 个往返回合（审查期间在后台继续运行）。建议文档与 schema 中推荐仅用 `async: true`，或评估下调/移除同步等待上限。
   - **参考：** `plugins/gemini-advisor/scripts/mcp-server.mjs:26-27`、`plugins/gemini-advisor/skills/orchestration/runners.md:10`
4. **0 触发门禁与文档登记入退场观察池（满两个复盘周期零触发再删，已核实）：**
   - 本周期仅运行 4 天，按定期复盘纪律先登记不直接删代码：
     - 0 次加载文档：`scenes/work.md`、`scenes/check.md`。注：`lanes-swarm.md` 本周期同样 0 次加载，但零触发源于插件规则与宿主两层原因——插件自身准入规则过严且强绑 Git 隔离（`share`/`branch` 与 `wt-1`/`wt-2` 槽位），同时宿主 3 份内置 `swarm` 技能标有 `disable-model-invocation: true` 且 `swarm` 工具声明严禁无授权自启（见问题 3、问题 11），不能当作缺乏价值的证据，故移出退场观察池。
     - 0 次触发分支：`edit-gate` 全部拒绝分支、`command-gate` 的轮询检查与未覆盖提交拦截、`plan-gate` 的 `plan_conflict` 与 `Plan: complex` 缺节拦截、`撤销 P<n>` 口令。
   - 若为消除 12 次定时探活会话的无效状态文件而推迟 `SessionStart` 写盘，**需走决策门（改动 ADR 0006 决策 2、5）**。

---

## 四、暂不动手观察项、待椰椰拍板事项与跨仓反哺清单

### 暂不动手、留待下周期观察的偶发项（仅 1 例，不提前叠代码）

1. **用户回复 `批准` 未带编号（1 例）：** `60b9e861` 步骤 `s379` 椰椰回复 `批准，还可以适当加入些emoji...`，因缺少 `P2` 需补发一次 `批准 P2`。先观察下周期是否复现 ≥ 2 次。
2. **非 Git 仓多文件自写漂移（1 例）：** `21d09ff4` 全程 `who=self` 写 12 个文件，可能部分受制于非 Git 仓 `scene=work` 不可用（**推断**）；待问题 3 修复后再观察 `scene=work` 利用率。
3. **`60b9e861` `s174` 错读 `hooks/receipt-gate.mjs`（1 例）：** 系排障过程中的单次路径猜测，无需修改任何文档。

### 待椰椰拍板事项（不预设答案）

1. **非 Git 工作区的验收覆盖：** 正式记为不支持，还是要补齐对应覆盖机制？（仅记录椰椰本轮原话作为倾向，不预设结论：）
   > 对git的绑定是不是太多了？前面提到swarm派发少的一个原因是“且多数不满足并行 Git 隔离条件”，然鹅我的很多项目不是git的（或者说根目录不是git）
2. **`SessionStart` 建基线失败后的语义：** 是否仍按 ADR 0006 决策 2 把全部既有脏文件算作会话改动？
3. **Gemini 交叉评审落地层级（见问题 10）：** 先在规则与判断卡做轻方案（GPT 产出由 Gemini 复核，不改门禁放行信号），还是做成硬门禁（补齐无头运行器回执或钩子直读子代理记录，使 Gemini 审查具备同等覆盖效力）？（须排在问题 5 停手线修好之后。）
4. **是否把同回合并发 `research` 和并发异步 `work` 写成默认动作（见问题 11）：** 是否将这两种轻量同回合并发写入常驻规则默认动作（须先腾出常驻文档字符预算，且并发异步 `work` 能力目前属源码推断并受三条限定约束）？（仅记录椰椰本轮补丁原话作为倾向，不预设结论：）
   > 我再打一点补丁：不需要将并行全押在swarm模式上，
5. **`swarm` 保持窄入口时的非 Git 写作者准入（见问题 3、问题 11）：** 当 `swarm` 仅留给工作者直接接力或多 Gemini 长时并行写入时，非 Git 目录里无共享锁的 `swarm` 写作者是否允许对齐宿主规则使用 `workspace: "inherit"`？

### 跨仓反哺清单

1. **`fable-advisor`（高优先级，移植门禁核心前必须先对齐）：**
   - `31f86b62` 已在规划将 `gate_core.py` 移植到 `fable-advisor`。**问题 1（大脏子仓超时、`lazy` 清空 `dirty` 与 Stop 路径截断）、问题 2（互免 `.fable-advisor/` 与 `.gemini-advisor/`）、问题 3（非 Git 仓回执）与问题 4（多子仓回执/基线断链）** 应先在 `gemini-advisor` 正本修妥再同步。
   - `fable-advisor` 的 `plugin/scripts/run-agy.mjs:113` 目前设置的是 `FABLE_LANE_ACTIVE=1`（并未设置 `GEMINI_ADVISOR_SKIP_CARD`）。两仓若要统一用环境变量跳过无头车道全部钩子，应先实测环境变量能否从 `agy` 进程透传至钩子子进程，再按 ADR 0006 决策门落地。
2. **`cc-usage`：**
   - 本周期无须改造 `cc-usage`；本次复盘仅靠宿主 `transcript*.jsonl` 的 `Created At` / `Completed At` 与 `.gemini-advisor/` 磁盘文件即可定位大部分耗时与误拦（桌面端宿主日志缺失 Stop stdout 丢弃记录属于宿主侧盲区），无需新增独立遥测台账。
