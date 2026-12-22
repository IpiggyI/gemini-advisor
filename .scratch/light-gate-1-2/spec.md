# 轻量获批分工表门禁与严格跨厂商审查改造规格书（`1.2.0`）

Status: resolved

- **日期：** `2026-12-19`
- **基线提交：** `8b59911`
- **盲双轨回执：** `2a3b17e7a215b5c5fbe7c1c3be343cc0013bdcc351628009ea625bd3dd296696`（`gpt-6.3-astra[medium]`，`scene=plan`，`complete`）
- **关联 ADR：** [ADR 0007](../../docs/adr/0007-approved-plan-gate-and-cross-vendor-review.md)（`approved for implementation`，验收通过后转 `accepted`）
- **性质：** 已于 `2026-12-19` 获椰椰批准 `Plan-ID: P1` 与标准三列表格展示规范，并移交新会话实施（交接文档见 [handover.md](handover.md)）；本文件定稿阶段未改动任何交付物。
- **脱敏口径：** 不包含本机绝对路径、用户名与客户源码文件名；会话编号仅保留前 8 位。

---

## 一、背景、定夺依据与前置探针结论

### 1.1 实测问题依据（`.scratch/review-2026-12-19/report.md`）
- 本周期 4 个写盘会话的工作区根全部是非 Git 目录或不含 `.git` 的父目录（`0/4` 根为 Git 仓），ADR 0006 的全盘 Git 逐文件指纹验收覆盖实际生效 `0/4`。
- 多子仓大脏目录触发 5 秒 Git 超时雪崩（`868f53d4` 仅读文件墙钟区间并集 **24.3 分钟 / 1,457 秒**、逐次累加 **44.3 分钟 / 2,659 秒**，并导致 `plan-gate` 超时失效开放），`<repo-6>` 会话状态文件膨胀至 **2.32 MB** 且 Stop 钩子静默未拦（无上限拼接 12,601 条路径产生约 2.14 MB stdout 为高可疑原因）。
- 非 Git 工作区 `<repo-1>` 上 `scene=work` 5/5 返回 `git_status_failed` 假失败并遗留待办契约；多子仓 `<repo-6>` 子仓回执与父工作区基线双向断链。
- `21d09ff4` 因 MCP 未校验未知键及 2 轮上限仅绑定 `resume_session_id`，失控跑了 11 轮 `FRESH` 审查；`read-gate.py` 0 次拦截但 7 个非雪崩会话仍耗费 534 秒墙钟并集 / 988 秒累加；`run-hook.sh` 与 `run-hook.cmd` 存在双重 Python 探测且 Windows 端缺少命令快筛。
- 跨插件运行标记触发 1 次 Stop 误拦事件并覆盖外部 `[车道]` 最终报告；`4/4` 写盘会话出现 7 次 `references/` 文档 404；`wait-receipt.mjs` 的 64 位 `spec_hash` 在 `3/3` 调用会话中抄错 4 次；`lanes-swarm.md:17` 仍要求脏树汇总审查传 `no_diff: true`；规则对并行只有禁止条款且插件自加 Git 隔离限制，导致 `swarm` 零触发与跨厂商审查单向。

### 1.2 椰椰信任边界与 5 项定夺（`.scratch/review-2026-12-19/direction.md`）
- **信任边界：** 放行保护定位为防惯性偷懒（例如单行 `who=self` 跳过拍板）与压缩遗忘，不再按敌对偷改假设构建全盘 Git 逐文件指纹锁链。`70115ac0` 改用 Python/PowerShell 写盘的直接动机是保护 GBK（CP936）编码而非逃避门禁；零审查提交源自 `1.1.0` 多项设计缺陷叠加，但事后补审确有 6 项真实阻断，因此「获批编程表必须经对面厂商验收或 `豁免验收` 才闭环」必须保留。
- **核心定夺：**
  1. **门禁与 Git 解耦：** 保留 `Plan-ID: P<n>` + `批准 P<n>` + 持续拒绝（无首拒锁），移除 `SessionStart` 全盘 Git 基线、全盘 blob 快照、`state/sessions/*.json`、`current-baseline.json` 与 `豁免验收` 快照。
  2. **1A + 冻结落点选丙：** 保留「审查范围内文件的 sha256，闭环时比一次、不调 Git」；仅对 Codex `advisor_review` 回执冻结范围内文件 sha256（保护 `who=self` GBK 命令写盘），原生 Gemini 子代理评审 `who=codex` 单元时按派发时刻晚于工作回执与最后写工具时间判定（不挂 `PreToolUse(invoke_subagent)`）。
  3. **2A 细化 + 严格对面厂商 + `@verifier` 定位：** 放弃在 `agy` 内套娃无头跑 `run-agy`；`who=codex`（GPT 写）由原生只读 Gemini `invoke_subagent` 评审并由钩子按 `logAbsoluteUri` 直读子代理日志末条 `send_message` 裁决，`who=self` 与 `who=swarm`（Gemini 写）由 Codex `advisor_review`（GPT）评审；`@verifier` 仅保留为蜂群内部开发期质量手段，不作门禁闭环信号。
  4. **3B：** 取消单个 `who=codex scene=work` 单元免审直闭环特例，所有含编程单元的表均须对面厂商审查或 `豁免验收`。
  5. **并行默认与非 Git `swarm`：** 将同回合并发 `research` 与并发异步 `scene=work` 写成规则默认动作（压减常驻文档腾预算）；`swarm` 保持窄入口时允许非 Git 目录无共享锁写作者使用 `workspace: "inherit"`（对齐宿主 `native_swarm_coordination/SKILL.md:244-254`），其 `files=` 并入最终审查范围。
  6. **标准三列 Markdown 分工表与 12 位短哈希：** 展示与解析统一采用标准三列 Markdown 分工表（`单元 | 执行方 | 依据`，同步兼容英文表头 `Unit | Who | Basis` 及可选第 4 列 `范围`/`Files`），开头保留简短 `Plan-ID: P<n>` 标记（复杂方案附 12 位短哈希 `Codex: <12-hex>`，解析兼容 12–64 位十六进制唯一前缀）；单行 `Unit:` 仅保留为内部兼容解析，随包文档不再要求输出。`执行方` 列识别自然写法：`主会话`/`self`、`Codex 执行`/`codex/work`/`work`、`蜂群`/`swarm`、`调研`/`research`、`交叉审查`/`Codex 审查`/`Gemini 审查`/`codex/review`/`review`、`Codex 规划`/`plan`、`Codex 核查`/`check`。分工表不再强制列 `files=`：`主会话` 审查范围由批准后写工具记录自动收集（纯命令写盘 GBK 改动在派 `advisor_review` 时填入非空 `Files` 并冻结 sha256），`Codex 执行` 审查范围由 `work` 回执 `spec_files` 自动收集；混合表内不再在派发前靠表内 `files=` 锁路径，改为在 `Codex 执行` 派发后按在途 `pending`/`running` 契约的 `spec_files`（外加可选第 4 列或兼容单行声明的委派路径）防止主会话误改，完工后自动释放进入 R3 修补。

### 1.3 前置实机探针与附带核查（`.scratch/review-2026-12-19/probes.md`）
- **探针 A（子代理 `logAbsoluteUri` 实时读盘时机，通过）：** `agy` / `agy.exe` `1.6.1` 下，WSL CLI（`31055a20` → `35d1816d`，`parse_ms` `0.28–0.31` ms）与 Windows CLI（`0f0e195a` → `78d49f2b`，`parse_ms` `0.68–0.76` ms）均在收到子代理回报后的 `PreToolUse(read_file)` 与 `Stop` 钩子实时读到已落盘的 `send_message`（`Verdict: ACCEPT`、`Blocking: 0`）。Windows 桌面端既有会话 `868f53d4` 3 个子代理时间戳旁证一致（桌面端 GUI 实时挂载钩子未直接实测，待验收阶段由椰椰协助核验）。**重要设计约束：** 父会话等待子代理唤醒时会触发一次 `Stop`（此时尚无 `send_message`），`receipt-gate` 必须允许在审查子代理或异步运行器在途时挂起结束。
- **探针 B（并发异步 `scene=work`，通过）：** 两条不相交车道启动差 `86 ms`，真实并行重叠约 `22.8 s`，均返回 `complete` 且单测退出码 `0`，`wait-receipt.mjs` 双方 exit `0`，`pending/` 清空，合并单测 `4 tests OK`；`dispatch.mjs:116-124` 的 `makeSlug` 已含时间戳 + 4 字节随机 hex，同名标题不碰撞；实测证实旧 `changed_files` 与 `work_snapshot` 确实相互混入对方文件和 `__pycache__`，必须改为运行前后仅对 `spec.files` 计算内容摘要。
- **附带核查：** `9a008a13` 粗筛命中的 7 条含写入动词命令全部仅用于探针或写入会话 `scratch/`，交付物命令写入为 `0` 次；`tests/test_shipped_wording.py:71` 明确禁止在 `plugins/gemini-advisor/**` 与 `docs/zh/**` 出现外部插件目录字面量。

---

## 二、盲双轨合并记录（`Codex: 2a3b17e7a215b5c5fbe7c1c3be343cc0013bdcc351628009ea625bd3dd296696`）

### 一致结论（Agreed conclusions）
1. 保持 `gate_core.py`（纯标准库判定）、`gemini_adapter.py`（宿主适配）、零依赖 Node 运行器与随包规则的四层职责边界；彻底移除 Git 全盘基线、全盘 blob 覆盖/工作快照、`state/sessions/*.json`、`current-baseline.json`、`read-gate.py` 与 `read-budget`。
2. 保留 `Plan-ID: P<n>`、用户独立中文口令（`批准 P<n>`、`撤销 P<n>`、`豁免验收`，不落快照）与 `edit-gate` 持续拒绝（无首拒锁）；放行信号重述为用户原话、运行器回执、宿主记录的子会话裁决（移出 Git 状态）。
3. 严格执行对面厂商验收矩阵与 6 项轻量审查约束；取消单个 `work` 单元免审直闭环；`@verifier` 不作门禁闭环信号；`Stop` 在审查子代理或异步运行器在途时允许挂起等待。
4. 运行器改用逐文件收集审查差异（向上找最近 Git 仓取单文件 diff，未跟踪/非 Git/仓外文件附全文）及运行前后 `spec.files` 内容摘要判 `no_diff`；R3 主代理修补权限按单元 `files=` 路径判定。
5. 同批完成 MCP 未知键白名单校验、`advisor_status` 必填 `cwd`、8–12 位唯一 `spec_hash` 前缀匹配、`run-hook.sh`/`run-hook.cmd` 移除双重 Python 探测与 Windows 命令快筛、并行 `research`/异步 `work` 正向默认、`swarm` 无共享锁 `inherit` 准入、消除 `references/` 404 及中文孪生同步。
6. 先补 `tests/replay/` 回放契约再改 `gate_core.py`；暂缓同级外部仓移植 `gate_core.py`，待轻核心落地后同步。

### 采纳增量（Adopted additions）
1. `gate_core.py` 拆分为 `prepare(session)` → `evaluate(session)` 两阶段纯函数：仅对有机会闭环的 Codex `ACCEPT` 回执计算范围内文件 sha256，普通读取/计划/等待路径零文件 I/O。
2. 保留所有未闭环批准周期集合（标识 `plan_id + approval_step_index`），展示新表不静默抹除上一张未验收表的闭环义务；同表单元名必须唯一。
3. 待办契约在计算 `spec_hash` 前写入唯一 `dispatch_id`，防止重复派发相同审查覆盖首轮 `REJECT` 回执；`emitReceipt()` 写盘失败时显式报错并保留 `pending/`。
4. 按实际派发目录发现回执（工作区根、`cwd` 及父轨迹中 MCP/CLI 派发记录可解析的 `cwd`，不递归扫描目录），按完整 `spec_hash` 去重并统一换算工作区坐标，根治多子仓回执断链。
5. 子代理派审契约采用 `Review: P<n> unit=<u1[,u2]>` + JSON 数组 `Files: [...]` + 只读声明，回报前两行 `Verdict: ACCEPT|REJECT` 与 `Blocking: <n>`；严格区分运行中（无回报且子代理日志近期活跃或未终止）、已结束但格式错误、日志不可读与失联。
6. GBK 文件按原始字节冻结摘要（UTF-8 解码失败时不破坏字符，改输出路径与编码诊断）；已跟踪删除文件使用 `<deleted>` 标记，不允许 `no_diff: true` 跳过删除证据；目录声明用于授权范围，实际审查展开为具体文件清单。
7. `edit_gate` 在 `failed_reviews >= 2` 时同步停止继续修补；所有拒绝与续跑提示对路径数加截断上限（附总计数），防止超长响应。
8. 写工具记录中的外部插件运行标记仅采用结构受限通用正则 `^\.[a-z0-9-]+-advisor/running/[0-9a-f]{64}\.json$`（不写入受 `tests/test_shipped_wording.py:71` 禁止的字面量，也不宽泛豁免 `.*-advisor/**`）。
9. `routing-profile.md` 在 `## Codex scenes` 表格外新增独立 Gemini 评审拨盘条目 `gemini-4-hydrogen[high*, xhigh]`（常规 `Model="flash"`、深度 `Model="pro"`），保持 `routing-profile.mjs` 四场景解析不变；同步检查并更新 `README.md`、`CONTEXT.md` 与仓库根 `AGENTS.md` 中的过时描述。

### 代码核验排除项（Excluded after code check）
1. **不新增运行器写「不可变闭环回执」（Codex §3.1 方案一）：** 会额外引入手工闭环步骤，违背 ADR 0004 减阻力原则。改为纯无状态判定：已被更晚批准周期覆盖的旧表只要在下一轮批准前已获有效 `ACCEPT` 即保持闭环；当前活跃表在闭环判定时只对范围内文件（通常 1–10 个）重算一次 sha256（`< 1 ms`，零 Git、零可变状态文件），防止 `P2` 改同一文件把已闭环的 `P1` 翻开。
2. **不做 Node 运行器调用 Python 读父轨迹的跨语言桥（Codex §3.2 方案一）：** ADR 0005 已移除 `_injected_conv_id` 注入链且运行器缺乏跨宿主统一轨迹入口。改为复用已有 `command-gate.py` 挂载轻量 `PreToolUse(call_mcp_tool)`（仅拦截 `gemini-advisor_codex` 的 `advisor_review`），在 `failed_reviews >= 2` 时直接硬拒第 3 次 `advisor_review`，并配合 `edit_gate`/`plan_gate`/`command_gate`/`stop_gate` 硬停；第 3 次原生子代理派审依靠上述四个硬停加规则约束（不挂 `PreToolUse(invoke_subagent)`）。
3. **不在 Windows `run-hook.cmd` 引入 `node.exe` 做命令快筛（Codex §2.8 建议）：** 启动 `node.exe` 与启动 Python 同属冷启动开销。改为在 `run-hook.cmd` 将 stdin 写入临时文件并用原生 Win32 `findstr /i` 检测关键字（不把不可信 JSON 展开进批处理变量；异常或无法判定时回退进入 Python），并在 `tests/test_hooks_windows.cjs` 覆盖长 UTF-8、换行与批处理特殊字符。
4. **不强制所有 `who=self` 单元必填 `files=`（Codex §3.4）：** 保留小改 `who=self` 省略 `files=` 的流畅体验（由写工具调用自动补齐范围），仅在文档要求 GBK/命令写盘的 `who=self` 单元主动填写 `files=`。
5. **不允许规划模型直接执行 `git commit`（Codex §3.5 备选）：** 维持规划阶段只读；在 `plan_gate` 中当分工表已闭环且方案仅含只读/提交交接单元（`basis=` 命中只读或仅提交，且不声明编程编辑）时放行 `exit_plan_mode` 交执行模型提交，同时 `edit_gate` 仍持续拒绝交付物编辑，消除 `SKILL.md:17` 与旧 `gate_core.py:401` 冲突。

### 待拍板分歧（Open disagreements）
- 无阻塞架构分歧。椰椰已于 `2026-12-19` 确认标准三列 Markdown 分工表（`单元 | 执行方 | 依据`）与 12 位 `Codex:` 短哈希，接受上述预置默认值并回复 `批准 P1`，移交新会话实施。

---

## 三、核心模块接口与文件级改动清单

### 3.1 `Unit: replay-and-gate-core`
- **文件：** `tests/replay/`、`tests/test_gate_core_replay.py`、`plugins/gemini-advisor/hooks/gate_core.py`、`plugins/gemini-advisor/hooks/unit_rules.py`
- **两阶段纯函数：**
  - `prepare(session)` → 返回 `{plan, approval, open_approvals, required_paths, candidate_codex_reviews, scope_files_to_hash, ...}`（不读写磁盘、不调 Git）。
  - `evaluate(session)` → 返回 `{plan, approval, open_approvals, status, coding_units, delegated, self_units, r3, required_paths, missing_reviews, failed_reviews, review_in_flight, in_flight_reason, ...}`（无 `state_patch`、`uncovered`、`baseline`、`changes`）。
- **核心数据结构：**
  - `session = {timeline, receipts, subreviews, pending, in_flight, scope_versions, evidence_errors, cwd}`。
  - `receipt` 字段：`spec_hash, dispatch_id, scene, producer, error_class, verdict, blocking_count, finished_at, review_frozen_at, review_files, review_sha256, spec_files, changed_files, plan_id, unit_names, cwd`。
  - `subreview` 字段：`subagent_id, created_at, finished, active, plan_id, unit_names, files, verdict, blocking_count, parse_error`。
- **回放契约（先写用例再改核心）：**
  - 六项约束反例：`review-verdict`、`review-freshness`、`review-scope`、`review-no-diff`、`review-sha256`、`review-cap`。
  - 三个已知缺口预期放行用例：`gap-pure-cmd-no-plan`、`gap-post-close-cmd-edit`、`gap-post-subagent-cmd-edit`。
  - 补充用例：单 `work` 必审、混合表、错误厂商、重复裁决、等待挂起、压缩恢复、同秒顺序、旧表重列、撤销重批、R3 修补（含目录边界 `src/api/` vs `src/api-old/`）、围栏提示、进度引用误判修复、已闭环提交交接、外部运行标记。
  - 表格解析与范围锁补充用例：三列中英文 Markdown 表格解析、`Plan-ID: P1` 带行内括号说明 `（复杂方案 · Codex: 12-hex）` 时的精确 ID 提取、12 位 `Codex:` 短哈希匹配与歧义拒绝、围栏内复杂方案标记被忽略、纯协调件 `who=self` 单元无需批准即放行、省略 `files=` 时在途 `pending` `spec_files` 主动锁定并于完工后释放进入 R3、纯 `who=self` GBK 命令写盘配合 `advisor_review` 非空 `Files`、旧单行 `Unit:` 向后兼容。
  - 移除 `read-budget` 回放与旧 `read_context`/`state_patch` 断言；保留仅标准库、输入不可变、幂等及 manifest sha256 锁定。
- **清理与解析改进：**
  - 移除 `gate_core.py` 中全部 Git 采集、`collect_baseline`、`collect_repo_state`、`classify_read`、`read_gate` 与 `may_change_state`。
  - `Plan-ID:` 使用正则 `^Plan-ID:\s*(P[0-9]+)\b` 解析（支持普通与加粗 `**Plan-ID: P<n>**`，不把行尾括号说明如 `（复杂方案 · Codex: 2a3b17e7a215）` 吞入 ID）；可选复杂方案标记（多行或行内 `复杂方案`）与 `Codex: <12..64 hex>` 对完整 `scene=plan` 回执做唯一前缀匹配；所有复杂标记、`Codex:` 哈希与分工表扫描均须基于 `_visible_lines`（跳过代码块围栏）。
  - `_parse()` 与 `unit_rules.py` 支持解析标准三列 Markdown 表格（`| 单元 | 执行方 | 依据 |` 与 `| Unit | Who | Basis |`，以及可选第 4 列 `范围`/`Files`，支持精确路径、`dir/` 与简单通配符）并映射自然 `执行方` 写法，保留旧单行 `Unit:` 作为兼容回退（编程单元 `files=` 可选）；仅对含 `who=` 的行与 `Plan-ID:` 表声明区内的行做严格校验，正文进度引用不再误判；同表单元名强制唯一。
  - 非编程单元判定：显式 `files` 全部为协调件相对路径（`.scratch/**`、`docs/adr/**` 等）或 `basis` 表明只读、仅提交交接、不改动交付物的 `who=self` 单元归类为非编程单元。
  - 混合表主动锁语义：当前 `delegated` 主动锁路径集合 = `表内声明的委派路径（如有） ∪ 在途 pending/running work 契约的 spec_files`；`work` 回执完成后对应 `spec_files` 自动转入 `r3` 可修补集合。
  - `Review: P<n> unit=<u1[,u2]|all>` 支持精确匹配表内单元名（含中文与空格），或使用 `all` 别名覆盖 `P<n>` 下全部 `Codex 执行` 编程单元。
  - `_plan_error()` 拒绝信息内联标准三列 Markdown 分工表示例（`Plan-ID: P1` 加 `| 单元 | 执行方 | 依据 |`）与 `skills/orchestration/plan-gate.md` 提示；围栏跳过时补充勿用代码块包裹提示。
  - 拒绝/续跑提示最多列出 20 条路径并附总计数；`is_commit_attempt` 保持现有 `git commit`/`push` 识别。
  - 外部运行标记通用正则仅在 `is_coordination_relpath` 外单独用于忽略非交付物状态文件路径，不扩大隐藏目录豁免。

### 3.2 `Unit: scoped-runners-and-mcp`
- **文件：** `plugins/gemini-advisor/scripts/runner-common.mjs`、`plugins/gemini-advisor/scripts/run-codex.mjs`、`plugins/gemini-advisor/scripts/dispatch.mjs`、`plugins/gemini-advisor/scripts/mcp-server.mjs`、`plugins/gemini-advisor/scripts/wait-receipt.mjs` 及对应 `tests/test_dispatch.py`、`tests/test_mcp_server.py`、`tests/test_runner_contract.py`、`tests/test_runner_lifecycle.py`、`tests/test_runner_lifecycle_windows.cjs`
- **逐文件摘要与差异（无全树扫描）：**
  - 新增 `digestFiles(cwd, files)`、`compareFileDigests(before, after)`、`resolveSpecHash(cwd, input)`、`expandScopedFiles(cwd, entries)`（仅展开契约显式列出的文件或目录，不扫工作区其他目录）。
  - `scene=work`：运行前 `digestFiles(cwd, specFiles)` → 执行与验证 → 运行后 `digestFiles(cwd, specFiles)` → `changed_files = compareFileDigests(before, after)`；非 Git 目录正常返回 `complete` 并清理 `pending/`；文件读取失败返回显式错误并保留待办；报告模式 `unexpected_diff` 改为范围内前后摘要比较；彻底删除 `collectChangedFiles()` 与 `collectWorkSnapshot()` 调用。
  - `advisor_review`：按每个文件从所在目录向上查找最近 `.git`（兼容目录与工作树文件），已跟踪文件执行 `git diff HEAD -- <file>`（支持显式 `base_ref`；多仓显式 `base_ref` 不存在则显式失败），未跟踪/无 `HEAD`/非 Git/仓外文件附全文；删除文件记录 `<deleted>` 标记且不允许 `no_diff: true` 跳过；GBK/非 UTF-8 原始字节冻结摘要，解码失败时输出路径与编码诊断；保留 `> 60 KB` 临时 `.diff` 文件机制。
  - `receipt_version: 1` 增补字段：`dispatch_id`（入待办前写入并参与 `spec_hash`）、`review_frozen_at`、`review_files`、`review_sha256`、`plan_id`、`unit_names`；不再写入 `work_snapshot` 与 `coverage_snapshot`；`emitReceipt()` 写盘失败时返回非零退出码并保留 `pending/`。
- **MCP 校验与短哈希：**
  - `dispatchRequest()` 统一调用 `validateToolArguments(toolDefinition, args)`，按 `inputSchema.properties` 拒绝未知键（`session_id` 提示改为 `resume_session_id`）；`advisor_status` 必填非空 `cwd`；继续拦截 `advisor_review` 的 `verification`；新增可选 `plan_id`、`unit_names` 字段供回执绑定；所有校验发生在创建待办或启动运行器之前。
  - `resolveSpecHash(cwd, input)` 支持完整 64 位精确匹配与 8–12 位十六进制唯一前缀匹配（并集 `receipts` 与 `running` 去重）；多候选列候选哈希报错；`waitForReceipt()` 支持宽限期内等待首次唯一匹配并锁定完整哈希；`buildAwaitCommand()` 输出 12 位短前缀。
  - 保留 `async: false` 50 秒后台切换兜底，MCP 描述推荐 `async: true`；`run-codex.mjs:518,542` 的 `nextAction` 文案清理对 `git_status_failed` 删除待办的误导指引。
  - 删除 `dispatch.mjs` 中仅绑定 `resume_session_id` 的旧 `countCompletedReviewRounds` 硬上限（保留 `=== Round 2 ===` 续审前缀逻辑及按 `plan_id` 语义对齐）。

### 3.3 `Unit: hooks-adapter-and-launchers`
- **文件：** `plugins/gemini-advisor/hooks.json`、`plugins/gemini-advisor/hooks/gemini_adapter.py`、`plugins/gemini-advisor/hooks/edit-gate.py`、`plugins/gemini-advisor/hooks/plan-gate.py`、`plugins/gemini-advisor/hooks/command-gate.py`、`plugins/gemini-advisor/hooks/receipt-gate.py`、`plugins/gemini-advisor/hooks/session-start.py`、`plugins/gemini-advisor/hooks/read-gate.py`（删除）、`plugins/gemini-advisor/hooks/run-hook.sh`、`plugins/gemini-advisor/hooks/run-hook.cmd` 及对应 `tests/test_gemini_adapter.py`、`tests/test_plan_gate.py`、`tests/test_edit_gate.py`、`tests/test_command_gate.py`、`tests/test_receipt_gate.py`、`tests/test_session_start.py`、`tests/test_read_gate.py`（删除并把无注册断言并入钩子配置测试）、`tests/test_hooks_windows.cjs`
- **适配层与钩子：**
  - 移除 `read-gate` 注册与 `read-gate.py`、`read-budget`、基线读写、`state/sessions/*.json`、`current-baseline.json`、`apply_state_patch` 与 `tally_commands`。
  - `load_session(data)` 解析父轨迹事件（`user`、`assistant`、`write`、`dispatch`、`subagent_created`、`subagent_finished`）及按 `logAbsoluteUri`（`urllib.parse` + `urllib.request.url2pathname`）读取的 `subreviews`；严格解析派审首行 `Review: P<n> unit=<u1[,u2]>` 与 JSON 数组 `Files: [...]`，以及子代理日志最后一次 `send_message` 前两行 `Verdict: ACCEPT|REJECT` 与 `Blocking: <n>`。
  - 按实际派发目录（工作区根、`cwd` 及父轨迹中 MCP/CLI `cwd`）读取 `.gemini-advisor/{receipts,pending,running}`，按 `spec_hash` 去重并统一换算工作区路径（Windows 大小写规范化、WSL 保留大小写）。
  - 先调用 `gate_core.prepare(session)`，仅对 `scope_files_to_hash` 计算原始字节 sha256（无 Git 调用），再调用 `gate_core.evaluate(session)`。
  - `receipt-gate.py`：若存在本表仍在运行的审查子代理或新鲜运行标记的异步任务，输出 `{"decision": "allow"}` 允许挂起等待；否则在存在失联待办或未验收表时返回 `continue`（保留 `continuationActive` 与非 `NO_TOOL_CALL` 一次续跑保护）。
  - `command-gate.py`：新增 `PreToolUse(call_mcp_tool)`（在 `hooks.json` 注册），仅匹配 `gemini-advisor_codex` 的 `advisor_review`，当 `failed_reviews >= 2` 时在派发前硬拒第 3 次审查；保留轮询检查与 `git commit`/`push` 检查（待验收、挂起中、达上限均拒）。
  - `session-start.py`：仅负责注入 `delegation-card.md`（保留 `GEMINI_ADVISOR_SKIP_CARD=1`）及按 mtime 清理过期 `running/` 与非活跃 `receipts/`（不删当前会话可能用到的近期回执），不再创建基线或会话状态文件。
- **启动器优化：**
  - `run-hook.sh`：移除 `read-gate` 与 `find_python()` 的 `python -c` 前置探测，命令快筛保留并扩展匹配 `call_mcp_tool`（或 `hooks.json` 拆独立 matcher）；直接尝试 `python3` / `python`，仅在命令不存在（exit 127）时回退，业务脚本异常不重跑。
  - `run-hook.cmd`：移除 `read-gate` 与三次 `python -c` 前置探测；为 `command-gate` 增加 Win32 `findstr /i` 临时缓冲快筛（不展开不可信 JSON 为批处理变量，异常回退 Python，避免 `node.exe` 启动开销）。

### 3.4 `Unit: docs-and-guidance-sync`（`who=self`）
- **随包文档与预算（严格 ≤ 17,000 字符，每份不超各自上限，同步 `docs/zh/**` 孪生）：**
  - `rules/AGENTS.md`（≤580）：统一采用标准三列 Markdown 分工表（`| 单元 | 执行方 | 依据 |` + 12 位 `Codex:` 短哈希）与编号批准、对面厂商审查、同回合并发默认、去掉固定 `share`、写明 `skills/orchestration/` 文档路径消除 `references/` 404。
  - `skills/orchestration/delegation-card.md`（≤1950）：保留 5 项决策门（过 `test_gate_list_parity.py`），加入同回合并发 `research` 与异步 `work` 正向默认、对面厂商审查规则、允许无共享锁 `swarm` `inherit`。
  - `skills/orchestration/SKILL.md`（≤3760）：更新为三列 Markdown 分工表驱动闭环（不再要求单行 `Unit:`）、对面厂商矩阵、并发合并审查、已闭环提交交接与跨载体 2 轮停手。
  - `skills/orchestration/plan-gate.md`（≤1608）：移除单 `work` 免审与单行 `Unit:` 输出要求，写明三列 Markdown 表格（`| 单元 | 执行方 | 依据 |` + 12 位 `Codex:` 短哈希）、无状态闭环、非空范围、围栏限制、已闭环提交交接与子代理派审契约（同步 `docs/zh/**` 孪生）。
  - `skills/orchestration/lanes-swarm.md`（≤1420）：对齐宿主 `native_swarm_coordination/SKILL.md:244-254`，无共享锁独立写作者允许 `inherit`；删掉第 17 行 `with no_diff: true`；`wt-1`/`wt-2` 仅限 Git 工作树隔离；写明 `@verifier` 仅作内部质量手段。
  - `skills/orchestration/runners.md`（≤2170）：说明逐文件差异、12 位短哈希、`async: true` 默认、并发异步 `work` 与 `spec.files` 校验。
  - `skills/orchestration/routing-profile.md`（≤1190）：`## Codex scenes` 表格保持不变，在表格外增加 Gemini 评审拨盘 `gemini-4-hydrogen[high*, xhigh]`（`flash` 常规、`pro` 深度），声明日期更新为 `2026-12-19`（同步 `docs/zh/` 孪生并通过 `test_shipped_wording.py`）。
  - `skills/orchestration/scenes/review.md`（≤1450）：保留 `Blocking` / `Suggestion` / `Rare` / `=== Round 2 ===` 四标题，适配共用审查口径（压缩腾字数）。
- **权威文档与状态同步：** `README.md`、`CONTEXT.md`、仓库根 `AGENTS.md`（移除固定 `share` 路由描述）、`docs/adr/0007-approved-plan-gate-and-cross-vendor-review.md`（全部验收通过后将 Status 更新为 `accepted`）。

### 3.5 `Unit: final-cross-review`
- 按新定夺执行双向交叉终审：对 `replay-and-gate-core`、`scoped-runners-and-mcp`、`hooks-adapter-and-launchers` 三个 Codex `work` 单元的改动派原生 Gemini 只读子代理（`Model="pro"`）审查；对 `docs-and-guidance-sync` 文档与全仓库集成改动调 `advisor_review`（Codex GPT）终审。

---

## 四、已知缺口与重开触发条件

严格对齐 `.scratch/review-2026-12-19/direction.md` 第三节第 4 条，以下 3 类暂不造防御机制：
1. 非编排 / 单模型模式下，0 次写工具、0 张分工表、纯命令行写盘（缺口宽度取决于运行模式，GBK 小改是正常形态）。
2. `ACCEPT` 闭环后不调写工具也不开新表，纯命令行偷改再提交。
3. Gemini 子代理创建后至闭环前，主会话纯命令行修补 `work` 返回的文件。
- **重开触发条件：** 任一被审计会话出现上述对应漏网事实。

---

## 五、迁移顺序与并发编排

1. **第一批（同回合异步并发，文件零重叠）：** `replay-and-gate-core` 与 `scoped-runners-and-mcp`（各自完成后通过 `wait-receipt.mjs` 唤醒，不轮询）。
2. **第二批（依赖第一批完成）：** `hooks-adapter-and-launchers` 派发 Codex `work`，同时主控执行 `docs-and-guidance-sync`（`who=self`）。
3. **第三批（跨厂商集成验收）：** 全量自动化测试 + `agy plugin validate` + Windows `.cjs` 实测 → 并发派发 Gemini 子代理评审 Codex 产出与 Codex `advisor_review` 终审整体集成 → 修复所有确认阻断项。

---

## 六、验证计划

1. **核心与钩子：**
   - `python3 tests/test_gate_core_replay.py`
   - `python3 tests/test_gemini_adapter.py`
   - `python3 tests/test_plan_gate.py`
   - `python3 tests/test_edit_gate.py`
   - `python3 tests/test_command_gate.py`
   - `python3 tests/test_receipt_gate.py`
   - `python3 tests/test_session_start.py`
2. **运行器与 MCP：**
   - `python3 tests/test_dispatch.py`
   - `python3 tests/test_mcp_server.py`
   - `python3 tests/test_runner_contract.py`
   - `python3 tests/test_runner_lifecycle.py`
3. **文档、规则、措辞与插件清单：**
   - `python3 tests/test_context_budget.py`
   - `python3 tests/test_shipped_wording.py`
   - `python3 tests/test_gate_list_parity.py`
   - `python3 tests/test_zh_mirror.py`
   - `agy plugin validate plugins/gemini-advisor --strict --json`
4. **Windows 原生测试（WSL 互操作执行）：**
   - `node.exe tests/test_hooks_windows.cjs`
   - `node.exe tests/test_runner_lifecycle_windows.cjs`
5. **端到端实机验收（部署前）：** 非 Git `scene=work` → Gemini 评审闭环；`who=self` GBK 改盘 → Codex 审查冻结后篡改拒闭环；并发异步 `work` → 合并审查；等待审查子代理期间 `Stop` 正常挂起；跨载体 2 次非 `ACCEPT` 后硬停；Windows 桌面端 GUI 实时钩子效果须标注为待椰椰人工核验。
