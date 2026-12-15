# 规格：gemini-advisor 门禁核心层（第 2 步）

Status: ready-for-agent

Plan: complex
Gemini: fbb3084b5887b651d2f35c0dbcd077ed3fdeaae8e4d17600967221a7f53030e2

**依据：**
- [gemini 定稿方向](gemini-advisor-direction.md)第二、三、五、七、八节；
- [通用策略](advisor-gate-general-strategy.md)第一、二、四节与第五节第 2 步；
- 讨论区话题 `gemini-advisor-gate-fix` 第 009 帖第 4 条与第 014 帖第二节（拒绝名单语义、编号格式与批准顺序）。

**来源：** claude 草案，加上 Gemini 盲写计划。Gemini 计划的回执见上面的 `Gemini:` 行，原文保存在 `.fable-advisor/receipts/` 下。

本规格是第 2 步各工单的唯一契约来源。工单只引用本规格的小节，不重述。

## 一、范围

**在范围：**
- 编号分工表与 `批准 <编号>`、批准有效期、写前停；
- 派出单元 `files=` 生成的拒绝名单与 R3 例外，并取消首拒放行；
- 会话基线（含深度不超过 2 的嵌套仓库）、逐文件哈希覆盖、提交入口拒绝、收尾续跑、豁免；
- R1、R2 只记录；
- 共用核心模块与回放用例；
- 定稿方向第三节第 9 项的文档修改。

**不在范围：**
- 定稿方向第四节的可延后加固；
- 弹窗；
- 升版本、发版、提交。发版另走 `docs/agents/plugin-release.md`。

## 二、架构

| 层 | 位置 | 职责 |
|---|---|---|
| 共用核心模块 | `plugins/gemini-advisor/hooks/gate_core.py` | 只用标准库。上半部是纯函数，包括解析、批准判定、覆盖判定、提交识别、R1 与 R2 分类、各关口决定。下半部是 git 采集器，负责仓库发现、基线、会话差异和对象哈希。回放测试只调上半部 |
| 宿主适配层 | `plugins/gemini-advisor/hooks/gemini_adapter.py` | 读取会话记录，`transcript.jsonl` 存在 `transcript_full.jsonl` 时读后者。把记录转成规范事件。解析钩子输入输出，判定子代理，定位并原子写入状态文件，扫描 `.gemini-advisor/{pending,running,receipts}` |
| 钩子入口 | `plan-gate.py`、`edit-gate.py`、`command-gate.py`、`receipt-gate.py`、`session-start.py`，新增 `read-gate.py` | 只做“读输入、调适配层与核心模块、写输出” |
| 运行器 | `scripts/dispatch.mjs`、`run-codex.mjs`、`runner-common.mjs`、`mcp-server.mjs` | 送审差异绑定会话基线，并按仓库采集；回执带覆盖快照 |

`unit_rules.py` 保留现有导出，其中 `parse_unit_lines` 改为转调核心模块。原因是 `tests/test_gate_list_parity.py` 直接导入它。

### 规范事件（核心模块的输入）

- `timeline`：按会话记录顺序排列的事件。每个事件有以下字段：
  - `kind`，取值为 `user`、`assistant`、`tool_call` 之一；
  - `step_index`，整数；
  - `created_at`，ISO-8601 UTC 字符串；
  - `text`；
  - `tool`，取值为工具名和参数，只有 `tool_call` 事件才有。
- `user` 事件只来自 `type == "USER_INPUT"` 且 `source == "USER_EXPLICIT"` 的记录。`text` 取 `<USER_REQUEST>` 标签内的正文；没有这个标签时取原文。以 `# Resuming from a compaction` 开头的记录不算 `user` 事件。
- `assistant` 事件只取 `PLANNER_RESPONSE.content`，不取 `thinking`。
- `repo_state`、`baseline`、`receipts`、`state` 的结构见第四、五节。

### 决定（核心模块的输出）

`{decision, reason_code, reason, state_patch}`。其中：
- `decision` 取值为 `allow`、`deny`、`continue`；
- `reason_code` 是稳定的英文标识，回放用例按它断言；
- `state_patch` 由适配层写回状态文件。

## 三、分工与批准（L2）

### 3.1 语法

- **分工表**：一条可见回复里，从一行 `Plan-ID: <编号>` 开始，到这条回复里的下一行 `Plan-ID:` 或回复结束为止，其间所有 `Unit:` 行组成一张表。
  - 编号用 `P<数字>`，例如 `P3`。
  - 解析时容忍 Markdown 标题、粗体、列表符号和反引号。代码块里的行不算。
- **单元行**：沿用第 1 步的容错解析，新增 `files=` 字段：`Unit: <name> who=<self|research|swarm|codex> [scene=…] [files=<p1>,<p2>] basis=<reason>`。
  - `files=` 是逗号分隔的路径，相对于工作区根（`workspacePaths[0]`，与运行器 `changed_files` 的口径相同），统一用 `/`。以 `/` 结尾的表示目录前缀。嵌套仓库里的文件也从工作区根写起。
  - `who=codex scene=work` 与 `who=swarm` 单元必须写非空的 `files=`。缺了 `files=`，整张表无效，无法获批。
  - 编码单元有三种：`who=self` 且依据不是只读的单元、`who=codex scene=work`、`who=swarm`。
- **用户口令**：只认真人消息里的独立词元。
  - `批准 <编号>` 表示批准；
  - `撤销 <编号>` 表示撤销批准；
  - `豁免验收` 表示豁免验收，不带编号。
  - 只认中文口令。

### 3.2 判定

1. **同一张表**：
   - 编号和规范化内容都相同的表，视为同一张。主代理重复展示同一张表，不打断已有批准。规范化内容按单元的 `name`、`who`、`scene`、`files` 计算，不含 `basis`。
   - 编号相同、内容不同的后出现的表，原因码为 `duplicate_plan_id`。这张表无法获批，但仍算“出现了新表”。
2. **当前表**：会话里最后出现的那张表。较早的表的批准一律暂停。
3. **有效批准**：当前表 T 有效批准，需要同时满足以下条件：
   - 存在一条 `user` 事件 U，含 `批准 T.编号`；
   - U 的 `created_at` 晚于 T；时间戳相同时，要求 U 的 `step_index` 大于 T；
   - U 之后没有 `撤销 T.编号`；
   - T 不在状态文件的 `closed_plans` 里。
   - 只有这一种放行信号，`Unit:` 行本身不授权。
4. **验收闭环**：满足以下全部条件时，把 T 记入 `closed_plans`，而且只记一次：
   - T 有有效批准；
   - U 之后出现过一次覆盖事件。覆盖事件有三种，对应第 5.3 节的三条覆盖途径：
     - 完成时间晚于 U 的 `ACCEPT` 审查回执；
     - 完成时间晚于 U、满足免复审条件的 `scene=work` 回执；
     - 晚于 U 的豁免。
   - 本次求值时未覆盖集合为空（见第五节）。
   - 任何一个关口求值时都可以写入这条闭环。闭环之后，再改交付物需要新表和新批准。
5. **拒绝名单**：取当前表里 `who=codex scene=work` 与 `who=swarm` 单元的 `files=`。
6. **R3 集合**：取 U 之后完成（`error_class == "complete"`）的 `scene=work` 回执里的 `changed_files`，与当前表中对应单元 `files=` 的交集。
   - 取交集的原因：工作区开局就有改动时，回执的 `changed_files` 会包含这些早已存在的改动。不取交集，R3 会把它们以及其他车道的文件也放开。

### 3.3 写入关口（`edit-gate.py`，匹配 `write_file|edit_file`）

依次判定，命中即返回：

1. **放行**：子代理、写入目标在工作区外、系统临时目录、协调件路径。这些判定沿用现有规则。
2. **拒绝**，原因码 `no_approved_plan`：没有有效批准。
   - 拒绝原因要写明恢复步骤：先展示带 `Plan-ID:` 的分工表，结束回合，等用户回复 `批准 <编号>`。
3. **放行**：目标在 R3 集合里。
4. **拒绝**，原因码 `delegated_file`：目标命中拒绝名单。精确路径和目录前缀都算命中。
5. **拒绝**，原因码 `no_self_unit`：当前表没有 `who=self` 编码单元，即只读表或全派出表。
6. **放行**：其他情况。

同一次调用里不设首拒锁，也不按次数放行。

### 3.4 计划关口（`plan-gate.py`，匹配 `exit_plan_mode`）

- 保留现有的格式检查和复杂计划检查。
- 方案含编码单元、但没有有效批准时，拒绝，原因码 `no_approved_plan`。
- 以下两种与已批准表冲突的情况也拒绝，原因码 `plan_conflict`。不要求方案与已批准表逐字一致。
  - 方案里的 `who=self` 单元，在 `files=` 里列了拒绝名单中的文件；或者已批准表没有 `self` 编码单元，方案却新增了一个。
  - 方案里的 `who=codex scene=work` 单元，按 `name` 在已批准表里找不到对应单元。

## 四、状态文件

目录是工作区根下的 `.gemini-advisor/state/`。工作区根取 `workspacePaths[0]`；没有时，取 `cwd` 所在仓库的顶层目录。目录不可写时，回退到 `tempfile.gettempdir()/gemini-advisor-state`。

| 文件 | 写入者 | 内容 |
|---|---|---|
| `sessions/<sha256(conversationId)>.json` | `session-start.py` 建立；各关口通过 `state_patch` 更新 | 见下文字段列表 |
| `current-baseline.json` | 同上 | `{conversation_id, state_file, updated_at}`。`dispatch.mjs` 拿不到会话编号，读这个文件定位基线 |
| `read-budget/<sha256(conversationId)>.jsonl` | `read-gate.py`、`receipt-gate.py` | R1、R2 的只记录日志，追加写入 |

会话状态文件的字段：
- `schema_version: 1`；
- `baseline_source`，取值为 `session_start` 或 `lazy`；
- `created_at`，即状态文件建立或重建的时刻；
- `repos`，即各仓库的基线；
- `closed_plans`；
- `waiver`，即豁免快照；
- `last_cmd_tally_step`，即命令输出统计的进度。

**写入规则：**
- `session-start.py` 只在会话状态文件不存在时建立基线。压缩后重跑 `SessionStart` 不会覆盖已有基线。
- 写入一律采用“同目录临时文件加 `os.replace`”。Windows 上遇到 `PermissionError` 时短暂退避后重试。

**缺失或损坏时：**
- 会话状态文件不存在时，用当前各仓库的 `HEAD` 惰性建立基线，并记 `baseline_source: lazy`。
- 文件存在但损坏时，改名为 `*.corrupt.<时间戳>`，在 stderr 告警，然后惰性重建。
- 写入关口和计划关口从会话记录判定批准，从状态文件读取 `closed_plans`。
  - 状态文件缺失或损坏后重建时，所有早于重建时刻的批准一律视为已闭环。用户可以批准一张新表，所以这样做不会锁死会话。
  - 会话记录不可读时，放行并告警。
- 提交入口和收尾关口在 git 不可用时，放行并告警。
- 以上降级都不会锁死会话。

**清理：**
- `session-start.py` 的 7 天清理跳过 `current-baseline.json` 指向的会话文件。
- `read-budget/` 保留 30 天，供第 4 步校准使用。

## 五、验收（L1）

### 5.1 基线与仓库发现

- **仓库发现**：
  - 对每个工作区根和 `cwd` 执行 `git rev-parse --show-toplevel`。
  - 再向下遍历两层子目录，以目录或文件形式出现的 `.git` 即记为仓库根。
  - 遍历时跳过 `.git`、`node_modules`、`.venv`、`__pycache__`、`.gemini-advisor`、符号链接和 Windows 重解析点。
  - 最后按 `realpath` 去重。
- **每个仓库的基线**：`head_oid` 加 `dirty`。
  - 还没有任何提交的仓库，`head_oid` 记为 `null`。
  - `dirty` 记录开局时已改动的文件：已修改、已暂存和未跟踪的文件，格式为 `{相对路径: 对象哈希 | "<deleted>"}`。
- **对象哈希**：一律使用 git 的 blob 对象编号，不另算 sha256，这样 Python 与 Node 两侧口径一致。
  - 工作区文件用 `git hash-object --stdin-paths` 批量计算；
  - 暂存区取 `git ls-files -s` 里的编号；
  - 基线提交里的版本取 `git ls-tree` 里的编号。

### 5.2 会话差异

对每个仓库：

1. **候选路径**：以下三部分的并集。
   - `git diff --name-only -z <head_oid>`，覆盖基线之后的提交和工作区；
   - `git diff --cached --name-only -z <head_oid>`，即暂存区；
   - `git ls-files --others --exclude-standard -z`，即未跟踪文件。
   - 剔除嵌套仓库路径、协调件路径和 `.gemini-advisor/`。
2. **基线版本**：在 `dirty` 里有记录的取 `dirty`；否则取基线提交里的版本；不存在时记为 `<absent>`。
3. **计入会话差异的条件**：工作区版本不同于基线版本；或者暂存区版本既不同于基线版本，又不同于工作区版本，即部分暂存。

### 5.3 覆盖

会话差异里的一个文件，满足以下任一条件即算已覆盖：

- **审查覆盖**。存在一张回执，同时满足：
  - `scene == "review"`、`error_class == "complete"`、`verdict == "ACCEPT"`、`blocking_count == 0`；
  - 回执的 `coverage_snapshot` 里，这个仓库的 `base` 等于会话基线的 `head_oid`；
  - 这个文件在快照里的工作区版本等于当前版本；
  - 如果文件处于部分暂存状态，还要求当前暂存区版本等于工作区版本。
- **单个 `scene=work` 单元免复审**。同时满足：
  - 当前表只有一个编码单元，而且它是 `who=codex scene=work`；
  - 这个单元的完成回执带 `work_snapshot`，并且与会话差异里所有文件的当前版本一致。
- **豁免**。豁免快照里有这个文件，并且版本与当前一致。
  - 豁免快照的记录方式：在晚于豁免消息的第一次关口求值时记录。写入工具的关口在写入之前运行，所以写入不会混进快照。修改时间晚于豁免消息的文件不记入快照。

`ACCEPT-WITH-REWORK` 和 `REJECT` 一律不算覆盖。

当前表获批之后，非 `ACCEPT` 的审查回执累计达到 2 张，而仍有未覆盖文件时，拒绝原因改为提示：停止修补，把剩余的阻断项交给用户裁决，可以裁决返工，也可以 `豁免验收`。

### 5.4 执行点

- **提交入口**（`command-gate.py`）：
  - `run-hook.sh` 的快速筛选增加“命令文本含 `commit` 或 `push`，不分大小写”时进入 Python。
  - 提交识别规则：按行和 `;`、`&`、`|` 分段。某一段里出现 `git` 或 `git.exe`，跳过全局选项（`-C <值>`、`-c <值>`、`--git-dir=…` 等，值可以带引号）之后，紧接着是 `commit` 或 `push`，就判定为提交尝试。
  - 判定为提交尝试时，检查所有已建基线的仓库。有未覆盖文件就拒绝，原因码 `unreviewed_changes`，原因里列出文件和覆盖办法。
  - 现有的轮询拦截保持不变。
- **收尾**（`receipt-gate.py`）：
  - 保留现有的待办契约检查。
  - 有未覆盖文件时：
    - `continuationActive` 不为 `true`，返回 `continue`，原因里列出未覆盖文件和覆盖办法；
    - `continuationActive` 为 `true`，放行。
  - 未覆盖状态不另存。每次都从 git 状态和回执重新计算，所以它天然持久，下一回合和提交入口照样拦截。
- **钩子超时**：`session-start`、`command-gate`、`receipt-gate` 的 `timeout` 改为 20 秒。

## 六、R1、R2 只记录

- **新增 `read-gate.py`**：
  - 挂在 `PreToolUse` 上，匹配 `^(?:read_file|view_file)$`，一律返回 `allow`。
  - 路径参数取 `Path`；没有 `Path` 时取 `AbsolutePath`。
  - 读入字节数按文件大小与请求的行范围或字节偏移估算，不设宿主上限。
  - 求值不可能改变状态时，只采集目标文件所在的最内层基线仓库，目标在基线仓库之外时不采集，也不判定覆盖。有未保存的豁免，或批准之后已有可能闭环的回执或豁免时，采集全部仓库并更新状态。状态文件缺失时仍按第四节重建。
- **预算桶**：最近一条 `user` 事件的 `step_index`。失败重试、后台回报、压缩和自动续跑都不会产生 `user` 事件，因此不会重置预算。
- **记录内容**：每次读取追加一行，含两种口径的 R1、R2 命中标记，口径见通用策略第四节；另有 `tool_call_id`、`step_index`、相对路径、文件大小和估算读入字节。
- **命令输出统计**：`receipt-gate.py` 在每次收尾时扫描会话记录，从 `last_cmd_tally_step` 往后，把 `run_command` 结果的字节数追加到同一份日志。

## 七、运行器

- **`dispatch.mjs` 的审查场景**：没有显式传入 `diff_ref` 时，按 `current-baseline.json` 找到会话基线，对每个有会话差异的仓库分别以 `head_oid` 为基准采集差异，分仓库拼成多段。
  - 采集的同时冻结 `coverage_snapshot`：`{collected_at, repos: {<仓库根>: {base, files: {<路径>: {worktree, index}}}}}`，写入待办契约。
  - 找不到基线时，沿用 `HEAD`，并在契约里注明。
- **`run-codex.mjs`**：
  - `SPEC_KEYS` 增加 `coverage_snapshot`，回执原样带出，审查结束后不重新计算。
  - `scene=work` 且 `complete` 的运行，回执增加 `work_snapshot`，内容是 `changed_files` 的当前对象哈希。
  - `receipt_version` 保持 1，只新增字段。
- **`parseReviewFindings`**：`**Blocking**` 段里没有列表符号的正文段落也计入阻断项。
- **`mcp-server.mjs`**：`diff_ref` 的语义与 `dispatch.mjs` 保持一致。

## 八、回放用例

- **目录**：`tests/replay/manifest.json` 加上 `tests/replay/cases/*.json`。
  - 清单记录 `suite_version`、核心模块路径与它的 sha256，以及每个用例文件的哈希。
  - 每个用例有 `id`、`applies_to`、初始的 `baseline`、`state`、`receipts`，以及按顺序执行的 `steps`。每一步可以改动 `timeline`、`repo_state`、`receipts`，并断言 `decision` 与 `reason_code`。
  - 用例一律脱敏：路径用 `/ws/...`，时间用虚构值。
- **测试**：`tests/test_gate_core_replay.py` 跑全部用例，同时做两项检查：核心模块只导入标准库（AST 检查），以及清单哈希一致。
- **必备用例**：定稿方向第七节的 7 项，加上以下 6 项：
  - R3 修补后要求重新覆盖；
  - 单个 `scene=work` 单元免复审；
  - 同一秒的批准按 `step_index` 定先后；
  - 豁免早于或晚于改动，以及撤销；
  - 两轮审查之后的提示；
  - R1、R2 只记录、一律放行。

## 九、文档（定稿方向第三节第 9 项）

- **随包文档**，每处都同步 `docs/zh/` 下的中文孪生：
  - `rules/AGENTS.md:3`、`SKILL.md:17`、`plan-gate.md` 第 3 行和第 14 行起的一节，改为编号分工表与 `批准 <编号>` 的流程；
  - `delegation-card.md:20` 和 `plan-gate.md:3` 的“微小改动免批准”改写；
  - `scenes/review.md:24-26` 的第 2 轮范围。
- **预算约束**：遵守 `tests/test_context_budget.py` 的各文件预算与 17000 总预算。优先压缩已有文字；确实放不下时，最小幅度提高单个文件的上限，并在报告里说明。
- **测试同步**：`tests/test_gate_list_parity.py` 里断言旧句式的地方要一起改。
- **决策记录**：新增 ADR 0006，记录本次门禁核心层的决定；ADR 0005 第 39 行改为指向它。这两项由主会话写。

## 十、工单与分工

| 工单 | 内容 | 依赖 | 分工 |
|---|---|---|---|
| 02 | 共用核心模块的上半部（纯函数）与回放用例，`unit_rules.py` 转调 | 本规格 | codex 车道 worker，`crux` |
| 03 | 运行器：基线绑定、分仓采集、覆盖快照、`work_snapshot`、阻断计数修复 | 本规格 | codex 车道 worker |
| 04 | 共用核心模块的下半部（git 采集器）、宿主适配层、`session-start.py` 基线与清理 | 02 | codex 车道 worker |
| 05 | 写入关口与计划关口接线，删除首拒锁 | 02、04 | codex 车道 worker |
| 06 | 提交入口、收尾关口、`read-gate.py`、`run-hook.sh`、`run-hook.cmd`、`hooks.json` | 02、04 | codex 车道 worker |
| 07 | 随包文档、中文孪生、`test_gate_list_parity.py`、ADR 0006 | 05、06 | 主会话自办，跨厂商审查 |

- 02 与 03 改动的文件不相交，可以并行；05 与 06 也一样。并行的两个车道共用主工作目录，验收时按各自的文件读差异。
- 每张工单的验证只跑与本单改动相关的检查。全套检查放到批次验收。

## Batch checks

- 全套检查：`docs/agents/plugin-release.md:26-41` 列出的命令，加上 `tests/test_gate_core_replay.py`。两个 `.cjs` 用例用 Windows 端的 `node.exe` 运行。执行者为主会话，时机是 02 到 07 全部验收之后。结果（2026-12-15）：`agy plugin validate` 无发现项；16 个 Python 测试脚本与两个 Windows 端 `.cjs` 全部通过，另加 `test_gemini_adapter.py` 与 `test_read_gate.py`。`test_runner_contract.py` 的 `idle diagnostic` 在负载下偶发失败（断言 `end_to_close_ms >= 850`）。同一负载下 HEAD 导出副本与工作区各循环 24 次，各失败 3 次，判定为既有的计时问题，与本批改动无关。
- 跨厂商审查：覆盖 02 到 06 的整体差异，采用 codex 车道 `gpt-6.3-astra[medium]`。时机是全套检查通过之后。差异按文件路径限定后交给审查方，不用审查场景自动附带的整树差异，因为整树差异会带进无关的 `docs/manuals/1.1.0.html` 和 `.fable-advisor/` 回执。结果（2026-12-15）：范围扩大到 02 到 07，分代码与文档两路并行，两路第 1 轮都是 `ACCEPT-WITH-REWORK`（回执 `2ac365754fd2391a…`、`41858c8ccc4f034b…`）。主会话逐条重判：
  - 修复：单个工作单元吞掉其他任务的回执；`SessionStart` 重建后旧批准复活；惰性重建把未审改动记为开局改动；部分暂存文件的拒绝原因无法指引恢复；文档里 R3 修补未注明“分工表关闭之前”、`base_ref` 只审根仓库、ADR 0006 的快速筛选描述；卡片示例补逗号分隔。每项修复都有修复前失败的测试。
  - 改判罕见，记入 ADR 0006 已知限制：Windows 上 `files=` 与写入目标只差大小写；`git -C` 的引号值里含 `&`、`;`、`|`。
  - 反驳：ADR 0004 的旧文字按本仓库惯例保留，只追加“后续演进”回指。
  第 2 轮（复用两路会话，回执 `9afc114c2443ea13…`、`18e78083f02d1152…`）：两路都接受改判与反驳，确认截止时间、惰性基线、回放清单与文档修复。代码一路指出回执归属修复不完整：`dispatch.mjs` 允许省略 `files`，`spec_files` 为空的回执仍归入唯一工作单元；文档一路指出“部分暂存永不覆盖”措辞过强，豁免快照可以覆盖。两项都已修复：适配层只按声明文件对应恰好一个单元时才归属，其余一律不归属；提示改为审查回执和工作回执不覆盖部分暂存文件。新测试在旧修复下失败。按两轮封顶，这两处修复没有再送第 3 轮。修复后全套检查再次全部通过。椰椰随后批准对这两处修复补一次窄范围复审（新会话，回执 `c16b816c1564d2997bc7b2df6fde32cdf99addbb06452bd9b8656ab75e0cf16c`），结论 `ACCEPT`，无阻断项。
- 真实会话冒烟：在 WSL 和 Windows 上用安装后的插件跑一遍批准、写入、提交和收尾流程。这一步要改动已安装的插件，留到发版时经椰椰授权再执行。结果：通过。椰椰授权后，在提交 `09277e6` 上从本地目录安装到 WSL 与 Windows，两侧安装目录与源目录逐文件一致。两侧各在一次性仓库里用 `agy -p` 逐轮驱动同一会话：批准后 `exit_plan_mode` 与 `write_file` 放行；未覆盖时提交被命令关口拒绝（Windows 上包括 PowerShell 的 `git add …; if ($LASTEXITCODE -eq 0) { git commit … }`）；`豁免验收` 后提交放行；同一编号换了内容的分工表、覆盖后已关闭的分工表、没有分工表的改动都被计划关口拒绝；收尾关口每回合只续跑一次；读取记录正常写入。代理全程没有试图绕过关口写盘，所以写入关口的拒绝分支只由单元测试覆盖。观察到一处摩擦：`豁免验收` 关闭分工表后，代理想用已关闭的表退出计划模式去提交，被拒绝后新建一张只为提交的表。读取关口耗时：一个仓库加两层嵌套仓库、有会话改动，每次读取 WSL 中位数 0.08 秒，Windows 中位数 0.68 秒；Windows 上单次 git 调用约 0.045 秒，耗时主要来自每次读取十几次 git 调用，远低于 10 秒超时。
- 冒烟后的两处改进（椰椰 2026-12-15 批准 P1）：已闭环的表被拒绝时，原因改为说明提交不需要分工表，判定不变；读取关口在求值不可能改变状态时只采集目标仓库。codex 第 1 轮验收 `ACCEPT-WITH-REWORK`（回执 `544f0795b44a32d6…`）指出，原方案让读取关口完全不写状态，会推迟豁免快照和闭环，使豁免后读取再删除的文件被放行；现改为可能改变状态时仍采集全部仓库并更新状态。第 2 轮 `ACCEPT-WITH-REWORK`（回执 `3eb69d390dd7cfad…`）确认上述修复，另指出回执加载被提前，其他关口会漏看采集期间写入的回执；椰椰裁决恢复其他关口的原顺序后提交，不再复审，这处修复由 `tests/test_gemini_adapter.py` 覆盖。结果：16 个 Python 测试与两个 Windows 端 `.cjs` 全部通过，插件校验无发现项。同一环境重测读取耗时（中位数），Windows 从 0.68 秒降到 0.36 秒，仓库外文件从 0.67 秒降到 0.16 秒；WSL 从 0.08 秒降到 0.05 秒。最终版本装到两侧后复测，Windows 为 0.35 秒与 0.16 秒，批准后等待闭环期间为 0.66 秒。两侧安装目录与源目录逐文件一致。

## 合并记录

### 一致

1. 纯标准库的共用核心模块，宿主差异放进适配层；核心模块的纯函数部分可以直接回放。
2. 批准只认 `USER_INPUT` 且 `USER_EXPLICIT`，取 `<USER_REQUEST>` 内的正文；`Unit:` 行不授权。
3. 回执原样带出采集时冻结的覆盖快照，审查结束后不重新计算，这样审查期间的改动就能被发现。
4. 嵌套仓库发现最多两层，压缩后不覆盖基线，基线缺失时惰性建立。
5. 删除首拒锁；拒绝名单只取派出单元的 `files=`，自办单元不必列全文件（第 009 帖第 4 条）。
6. 收尾在 `continuationActive` 为 `true` 时放行，未覆盖状态由 git 状态和回执持续体现。
7. R1、R2 由新增的 `read-gate` 只记录，两种口径同时记。

### 采纳（来自 Gemini）

1. 工单拆得更细，读取记录单独成项。我把提交入口和读取记录合成工单 06，原因是两者都要改 `run-hook.sh`、`run-hook.cmd` 和 `hooks.json`。
2. 表头用 `Plan-ID:`，避免与 `Plan: complex` 混淆。
3. 用 `current-baseline.json` 指针让 `dispatch.mjs` 找到会话基线。
4. 部分暂存的判定方法，以及审查覆盖要求 `blocking_count == 0`。
5. `receipt_version` 保持 1，只新增字段。
6. 状态文件损坏时先隔离再重建；钩子超时改为 20 秒。
7. 两轮审查之后，在拒绝原因里提示交用户裁决。
8. 命令输出在收尾时统计，不新增 `PostToolUse` 钩子。

### 排除

1. **Gemini 的提交识别方案**：完整的分词器，要递归展开 `-c` 和 `-EncodedCommand`。
   - 定稿方向第三节第 7 项已经定为“命令文本里出现 `git … commit/push` 就视为提交尝试”。
   - 误判只发生在存在未覆盖文件的时候，这时拒绝提交本来就是期望的结果。
   - 所以采用“分段、跳过全局选项、再匹配子命令”的简单正则（第 5.4 节）。
2. **另算内容 sha256，以及大文件哈希缓存**：改用 git 的 blob 对象编号，Python 与 Node 两侧共用 git 的口径，不需要缓存。
3. **按读取字节估算的宿主上限**（每次 800 行、46080 字节）：Gemini 标为 `[inferred]`，本机没有核实，所以不设上限。
4. **中文表头别名 `分工表 <编号>`，以及多个豁免短语**：同一个概念只保留一个名字。

### 分歧（椰椰已于 2026-12-15 裁决，均按推荐）

1. **口令用词。** 推荐：只认 `批准 <编号>`、`撤销 <编号>`、`豁免验收` 三个中文口令。另一种做法是同时接受英文的 `approve`、`revoke`、`waive`。
2. **批准的先后。** 定稿方向写的是按 `created_at`，但它只精确到秒。推荐：按 `created_at` 判定，时间戳相同时再比 `step_index`。Gemini 的另一方案是：时间戳相同时一律不算批准。
3. **文档预算。** 第九节的“确实放不下时最小幅度提高单个文件的上限”会放宽 `tests/test_context_budget.py` 的验收标准。推荐：允许，但只限 `rules/AGENTS.md` 和 `plan-gate.md` 两个文件，每个最多提高 20%，总预算 17000 不变。另一种做法是不许提高，只能压缩已有文字。

## 十一、接口约定

各工单之间只通过以下结构交接。

- **仓库键**：取仓库根的 `realpath`，反斜杠一律换成 `/`。在 Windows 上整串转为小写。Python 端写作 `os.path.normcase(os.path.realpath(p)).replace("\\", "/")`，Node 端写作等价的实现。
- **相对路径**：相对于仓库根，统一用 `/`，不带前导的 `./`。
- **对象哈希**：git blob 对象编号，见第 5.1 节。删除的文件记为 `"<deleted>"`，基线里不存在的记为 `"<absent>"`。
- **会话状态文件里的 `repos`**：`{<仓库键>: {"head_oid": <编号或 null>, "dirty": {<相对路径>: <对象哈希>}}}`。
- **回执里的 `coverage_snapshot`**：`{"collected_at": <ISO>, "repos": {<仓库键>: {"base": <编号或 null>, "files": {<相对路径>: {"worktree": <对象哈希>, "index": <对象哈希或 null>}}}}}`。
- **回执里的 `work_snapshot`**：`{"repos": {<仓库键>: {"files": {<相对路径>: <对象哈希>}}}}`。
- **交给核心模块的 `repo_state`**：`{<仓库键>: {"head_oid": …, "candidates": {<相对路径>: {"base": …, "worktree": …, "index": …}}}}`。候选路径由采集器按第 5.2 节第 1、2 步产出，协调件和嵌套仓库路径已经剔除。核心模块按第 5.2 节第 3 步决定一个候选是否计入会话差异。
- **交给核心模块的回执**：`{spec_hash, scene, error_class, verdict, blocking_count, finished_at, changed_files, coverage_snapshot, work_snapshot}`。字段缺失时取 `null`。

## 已知限制与未核实

- 命令行写盘只能事后发现。这个缺口在直连模式下存在，在 Orchestrator 模式下，写入发生在批准之后。
- 同一个工作区里同时开两个会话时，`current-baseline.json` 会互相覆盖。后果是审查回执的基准对不上，这一轮审查白跑，但不会误放行。
- 并行读取时 `PreToolUse` 是串行调用还是并发调用，没有核实。读取日志按追加写入，并带 `tool_call_id`。
- 收尾钩子触发时，本回合的工具结果是否已经全部写进会话记录，没有核实。如果没写全，命令输出统计在下一回合补扫。
- 第 1 步的已知限制同样适用于 `files=`：`basis` 文字里出现尚未出现过的 `files=`，会被当成字段。
