# 新 ADR 前置探针与核查记录（2026-12-19）

- **日期：** `2026-12-19`
- **环境基线：** `agy` / `agy.exe` `1.6.1`；工作区无改动，临时探针均在系统临时目录下执行并已彻底删除。
- **脱敏口径：** 不包含本机绝对路径、用户名与客户源码文件名；会话编号仅保留前 8 位。

---

## 一、探针 A：子代理 `logAbsoluteUri` 钩子实时读盘时机

在临时工作区挂载独立探针插件（`PreToolUse` 匹配 `read_file|view_file|invoke_subagent`，加上 `Stop`），父会话派发 `research`（`Model="flash"`）要求子代理立刻 `send_message` 回传 `Verdict: ACCEPT` 与 `Blocking: 0`，父会话收到回报后调用 `read_file` 再结束。

### 1. WSL CLI 实测（父会话 `31055a20` → 子代理 `35d1816d`，退出码 `0`）

| 触发事件 | 角色 | `sub_exists` | `sub_bytes` / `lines` | `send_message` | `Verdict: ACCEPT` & `Blocking: 0` | `parent_sys_msg` | `parse_ms` |
|---|---|---|---|---|---|---|---|
| `PreToolUse(invoke_subagent)` | 父 | —（尚未写入） | — | — | — | — | `0.10` |
| `Stop`（等待子代理期间） | 父 | `true` | `590` / `1` | `false` | `false` | `false` | `0.36` |
| `Stop`（子代理自身结束） | 子 | —（跳过） | — | — | — | — | `0.06` |
| `PreToolUse(read_file)`（收到回报后首调工具） | 父 | `true` | `1,605` / `4` | `true`（`s1`，`17:02:42Z`） | **`true` / `true`** | `true`（`s4`，`17:02:46Z`） | `0.28` |
| `Stop`（父会话终结） | 父 | `true` | `1,605` / `4` | `true`（`s1`，`17:02:42Z`） | **`true` / `true`** | `true`（`s4`，`17:02:46Z`） | `0.31` |

### 2. Windows CLI 实测（父会话 `0f0e195a` → 子代理 `78d49f2b`，退出码 `0`）

| 触发事件 | 角色 | `sub_exists` | `sub_bytes` / `lines` | `send_message` | `Verdict: ACCEPT` & `Blocking: 0` | `parent_sys_msg` | `parse_ms` |
|---|---|---|---|---|---|---|---|
| `PreToolUse(invoke_subagent)` | 父 | —（尚未写入） | — | — | — | — | `0.30` |
| `Stop`（等待子代理期间） | 父 | `true` | `560` / `1` | `false` | `false` | `false` | `0.77` |
| `Stop`（子代理自身结束） | 子 | —（跳过） | — | — | — | — | `0.07` |
| `PreToolUse(read_file)`（收到回报后首调工具） | 父 | `true` | `1,685` / `4` | `true`（`s1`，`17:03:52Z`） | **`true` / `true`** | `true`（`s4`，`17:03:58Z`） | `0.76` |
| `Stop`（父会话终结） | 父 | `true` | `1,685` / `4` | `true`（`s1`，`17:03:52Z`） | **`true` / `true`** | `true`（`s4`，`17:03:58Z`） | `0.68` |

### 3. Windows 桌面端边界说明与旁证

- **已核实旁证：** 既有 Windows 桌面端会话 `868f53d4` 中 3 个 `research` 子代理的 `send_message` 落盘时刻均早于父会话收到 `SYSTEM_MESSAGE` 时刻（`dd1a3e92`：`02:08:26Z` < `02:09:34Z`；`37b3c01d`：`02:09:54Z` < `02:10:32Z`；`80809108`：`02:12:49Z` < `02:13:49Z`）。
- **未直接实测边界：** 本轮受限于 CLI 自动化环境，未在 Windows 桌面端 GUI 窗口内实时挂载临时探针钩子触发；该桌面端与 Windows CLI 共用相同的 `file:///` URI 转换与日志格式。

### 4. 探针 A 关键结论

1. **实时读取成立：** 父会话收到子代理回报后的下一个 `PreToolUse` 与 `Stop` 钩子运行瞬间，按父轨迹 `logAbsoluteUri`（`urllib.request.url2pathname`）读取子代理 `transcript.jsonl`，均能完整读到已落盘的最后一次 `send_message`（WSL 与 Windows 解析耗时均 `< 1 ms`）。
2. **等待期间正常现象：** 父会话在派出子代理并结束回合等待唤醒时，会触发一次 `Stop`（此时子代理尚无 `send_message`）。新门禁设计必须注意这一点——在存在未完成 `review` 期望或子代理仍在运行时的处理策略，不能无条件死循环阻断等待回合（可结合 `transcript` 状态或明确提醒一次后允许挂起等待，或在 `direction.md` 基础上细化）。
3. **副发现：** 派发 `PreToolUse(invoke_subagent)` 触发时，父轨迹里尚无 `Created the following subagent` 行（符合预期）。

---

## 二、探针 B：同回合并发两张异步 `scene=work` 实机验证

在隔离临时 Git 仓库中连续异步派发两张文件不相交的 `scene=work`（车道 A 改 `mod_a.py` + `test_a.py`，车道 B 改 `mod_b.py` + `test_b.py`），并行启动两个 `wait-receipt.mjs` 等待终态。

| 指标 | 车道 A（`9de06b4e…`） | 车道 B（`8a884cc5…`） |
|---|---|---|
| `model` / `effort` | `gpt-6.3-astra` / `medium` | `gpt-6.3-astra` / `medium` |
| `started_at` | `2026-12-19T17:02:49.921Z` | `2026-12-19T17:02:50.007Z` |
| `lane_finished_at` | `2026-12-19T17:03:13.861Z` | `2026-12-19T17:03:12.850Z` |
| `finished_at` | `2026-12-19T17:03:13.900Z` | `2026-12-19T17:03:12.888Z` |
| `error_class` | `complete` | `complete` |
| `verification` 退出码 | `0`（2 tests OK） | `0`（2 tests OK） |
| `spec_files` | `['mod_a.py', 'test_a.py']` | `['mod_b.py', 'test_b.py']` |
| `changed_files` 交叉混入 | **是**（含 `mod_b.py`、`test_b.py`、`__pycache__` 及派发临时文件） | **是**（含 `mod_a.py`、`test_a.py`、`__pycache__` 及派发临时文件） |
| `work_snapshot` 交叉混入 | **是**（快照整树包含对方文件和临时文件） | **是**（快照整树包含对方文件和临时文件） |

- **并发重叠核实：** 两条车道启动间隔 `86 ms`，并行重叠运行约 `22.8 s`（车道 B 先于车道 A `1.01 s` 完成），`wait-receipt.mjs` 双方均返回退出码 `0`，`.gemini-advisor/pending/` 残留为 `[]`，合并后全量单测 `4 tests OK`。
- **`makeSlug` 防碰撞核实（`dispatch.mjs:116-124`）：** 实现已包含 `${Date.now()}-${scene}-${base}-${randomBytes(4).toString("hex")}`；同名标题同毫秒连续调用实测生成不同 slug（后缀 `30d9491f` 与 `096e64dd`），不会碰撞覆盖。
- **关键实测证实：** 现有 `changed_files` 与 `work_snapshot` 确实会互相混入兄弟车道的改动和 `__pycache__` 等副产物；正式方案去掉全盘 `work_snapshot`、改用运行前后仅对 `spec.files` 计算内容摘要判定 `no_diff`，能够从根源消除该串味。

---

## 三、两项附带核查

1. **`9a008a13` 粗筛命中的带写入动词命令（已核实）：** 逐条核查 `s94`、`s143`、`s145`、`s172`、`s174`、`s180`、`s184` 共 7 条含写入/打开关键词的 `run_command`，全部只用于探针检查或向会话 `scratch/` 目录写入验证脚本/测试 HTML，**交付物命令行写入为 `0` 次**。
2. **`.fable-advisor` 遗留词约束发现（已核实）：** `tests/test_shipped_wording.py:71` 明确禁止在 `plugins/gemini-advisor/**` 与 `docs/zh/**` 中出现 `.fable-advisor` 字面量。因此修复跨插件标记互免（问题 2）时不能直接把 `.fable-advisor` 硬编码进随包源码或文档——新方案需要确认是改为按 `test_shipped_wording.py` 兼容的通用规则、更新测试白名单（需走决策确认），还是交由两仓约定处理。

---

## 四、清理验证

- WSL 临时探针目录已删除并确认不存在（`WSL_EXISTS=no`）。
- Windows 临时探针目录已删除并确认不存在（`WIN_EXISTS=no`）。
- 进程检查无残留探针进程。
- `git status --short` 仍保持原有 4 条未提交项（本文件位于已有未跟踪协调目录内）。
