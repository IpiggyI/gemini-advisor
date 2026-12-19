# `P1`（`1.2.0` 轻量门禁与严格跨厂商审查）实施交接文档

- **交接日期：** `2026-12-19`
- **分支与基线：** 分支 `gate-core`，基线提交 `8b59911`
- **批准状态：** 椰椰已于 `2026-12-19` 批准 `Plan-ID: P1`、总规格与标准三列 Markdown 分工表规范，并移交新会话实施。
- **规划回执：** `2a3b17e7a215b5c5fbe7c1c3be343cc0013bdcc351628009ea625bd3dd296696`（`gpt-6.3-astra[medium]`，`scene=plan`，`complete`）
- **脱敏口径：** 本文件不包含本机绝对路径、用户名与客户源码文件名。

---

## 一、交接概览与当前仓库状态

### 1.1 严禁改动或还原的既有未提交文件
以下 3 个文件在本次任务启动前已处于脏状态，实施过程中必须保持原样：
- `docs/agents/plugin-release.md`
- `docs/manuals/1.1.0.html`
- `docs/manuals/1.2.0.html`

### 1.2 必须保留的协调件与规划回执
- `.scratch/review-2026-12-19/report.md`
- `.scratch/review-2026-12-19/direction.md`
- `.scratch/review-2026-12-19/probes.md`
- `.scratch/light-gate-1-2/spec.md`
- `.scratch/light-gate-1-2/handover.md`
- `docs/adr/0007-approved-plan-gate-and-cross-vendor-review.md`
- `.gemini-advisor/receipts/2a3b17e7a215b5c5fbe7c1c3be343cc0013bdcc351628009ea625bd3dd296696.json`

### 1.3 授权边界
- 未经椰椰在新会话当前请求中明确授权，严禁执行 `git commit`、`git push`、修改 `plugins/gemini-advisor/plugin.json` 的 `version` 字段或重装插件。

---

## 二、必读文档顺序

1. `.scratch/light-gate-1-2/spec.md`（总规格书，含三列表格规范、接口契约、迁移顺序与 18 条验证项）
2. `docs/adr/0007-approved-plan-gate-and-cross-vendor-review.md`（决策依据与验收后状态流转）
3. `.scratch/review-2026-12-19/direction.md`（椰椰的信任边界与 5 项定夺）
4. `.scratch/review-2026-12-19/probes.md`（前置探针 A、B 的实测结论）
5. `.gemini-advisor/receipts/2a3b17e7a215b5c5fbe7c1c3be343cc0013bdcc351628009ea625bd3dd296696.json`（仅在核对细节时按需抽读，勿重跑 `scene=plan`）

---

## 三、关键自举步骤（新会话开工前必做）

当前本机已安装运行的仍是 `8b59911` 旧版钩子。该钩子只会在**当前活跃会话自身的日志**里查找 `Plan-ID: P1` 与用户的 `批准 P1` 回复，无法读取上一会话的批准记录。同时 `8b59911` 旧版钩子只认单行 `Unit:` 与完整 64 位 `Codex:` 哈希，且在 `exit_plan_mode` 里连代码块内的复杂方案标记也会被扫描到。

因此，新会话读完交接文档与总规格书后，**第一步**必须执行以下操作：
1. 向椰椰确认已接收交接。
2. 原样输出下方自举 `Plan-ID: P1` 分工块（直接复用已落盘的 `2a3b17e7a215b5c5fbe7c1c3be343cc0013bdcc351628009ea625bd3dd296696` 规划回执，不要重跑 `scene=plan`）。
3. 请椰椰在新会话回复一次 `批准 P1` 解锁旧版 `8b59911` 门禁。收到后再启动第一批实施。

```text
Plan-ID: P1
Plan: complex
Codex: 2a3b17e7a215b5c5fbe7c1c3be343cc0013bdcc351628009ea625bd3dd296696

Unit: replay-and-gate-core who=codex scene=work files=tests/replay/,tests/test_gate_core_replay.py,plugins/gemini-advisor/hooks/gate_core.py,plugins/gemini-advisor/hooks/unit_rules.py basis=先更新回放契约并重构纯标准库无Git核心门禁
Unit: scoped-runners-and-mcp who=codex scene=work files=plugins/gemini-advisor/scripts/runner-common.mjs,plugins/gemini-advisor/scripts/run-codex.mjs,plugins/gemini-advisor/scripts/dispatch.mjs,plugins/gemini-advisor/scripts/mcp-server.mjs,plugins/gemini-advisor/scripts/wait-receipt.mjs,tests/test_dispatch.py,tests/test_mcp_server.py,tests/test_runner_contract.py,tests/test_runner_lifecycle.py,tests/test_runner_lifecycle_windows.cjs basis=与核心并行实现逐文件差异冻结摘要、非Git工作摘要、MCP白名单校验与短哈希匹配
Unit: hooks-adapter-and-launchers who=codex scene=work files=plugins/gemini-advisor/hooks.json,plugins/gemini-advisor/hooks/gemini_adapter.py,plugins/gemini-advisor/hooks/edit-gate.py,plugins/gemini-advisor/hooks/plan-gate.py,plugins/gemini-advisor/hooks/command-gate.py,plugins/gemini-advisor/hooks/receipt-gate.py,plugins/gemini-advisor/hooks/session-start.py,plugins/gemini-advisor/hooks/read-gate.py,plugins/gemini-advisor/hooks/run-hook.sh,plugins/gemini-advisor/hooks/run-hook.cmd,tests/test_gemini_adapter.py,tests/test_plan_gate.py,tests/test_edit_gate.py,tests/test_command_gate.py,tests/test_receipt_gate.py,tests/test_session_start.py,tests/test_read_gate.py,tests/test_hooks_windows.cjs basis=接入子代理裁决读取、按派发目录收齐回执、下线读取关口并消除启动器双重探测
Unit: docs-and-guidance-sync who=self files=plugins/gemini-advisor/rules/AGENTS.md,plugins/gemini-advisor/skills/orchestration/,docs/zh/,README.md,CONTEXT.md,AGENTS.md,docs/adr/0007-approved-plan-gate-and-cross-vendor-review.md,tests/test_context_budget.py,tests/test_shipped_wording.py,tests/test_gate_list_parity.py,tests/test_zh_mirror.py basis=主控立源更新随包规则、路由档案、中文镜像、权威文档与ADR状态并守住17000字符预算
Unit: final-cross-review who=codex scene=review files=plugins/gemini-advisor/,tests/,docs/zh/,README.md basis=集成后完成跨厂商终审并配合原生Gemini子代理复核Codex工作产出
```

以下三列 Markdown 表格为人工阅读对照，也是 `1.2.0` 上线后的最终展示目标：

| 单元 | 执行方 | 依据 |
|---|---|---|
| 回放契约与无 Git 核心门禁 | Codex 执行 | 独立 Python 核心与测试 |
| 逐文件运行器与 MCP 校验 | Codex 执行 | 独立 Node 模块，与核心并行 |
| 钩子适配、子代理裁决与启动器 | Codex 执行 | 依赖新核心的宿主适配层 |
| 随包规则、中文镜像与 ADR 0007 | 主会话 | 契约立源与文档预算同步 |
| 集成跨厂商终审 | 交叉审查 | 全部单元完成后双厂商复核 |

---

## 四、三批并发执行顺序与文件所有权

1. **第一批（同回合异步并发 `advisor_dispatch(scene="work", async=true)`）：**
   - 并发派发 `replay-and-gate-core` 与 `scoped-runners-and-mcp`，两单元文件集合零重叠。
   - 双方完成后通过后台 `wait-receipt.mjs` 唤醒，不要轮询状态。
2. **第二批（依赖第一批完成）：**
   - 派发 Codex `work` 执行 `hooks-adapter-and-launchers`。
   - 同时主会话执行 `docs-and-guidance-sync`（`who=self`），同步 `plugins/gemini-advisor/**` 随包文档、`docs/zh/**` 中文孪生、`README.md`、`CONTEXT.md` 与仓库根 `AGENTS.md`，并确保随包文档全部切换到标准三列 Markdown 分工表规范。
3. **第三批（全量验证与双向交叉终审）：**
   - 依次运行 `.scratch/light-gate-1-2/spec.md` 第六节全部验证命令（核心与钩子、运行器与 MCP、预算/措辞/门禁清单/中文孪生、`agy plugin validate plugins/gemini-advisor --strict --json`、WSL 互操作 `node.exe` Windows 测试）及端到端场景核验。
   - 并发派发严格对面厂商终审：用原生只读 Gemini `invoke_subagent`（`Model="pro"`）审查 3 个 Codex `work` 单元产出；用 `advisor_review`（Codex GPT）终审 `docs-and-guidance-sync` 与整体集成改动。
   - 处理已确认的阻断项。按新定夺，同一批准周期跨载体累计 2 次非 `ACCEPT` 须停手交椰椰拍板。
   - 全量验收通过后，将 `docs/adr/0007-approved-plan-gate-and-cross-vendor-review.md` 的 `Status` 更新为 `accepted`，在 `discuss` 话题 `p1-light-gate-handover` 按 `scene-task.md` 第二节回帖（`--kind result`），并向椰椰汇报结果（明确标注 Windows 桌面端 GUI 实时钩子读取子代理日志需椰椰人工验证；等待椰椰授权后再处理提交、发版与重装）。

---

## 五、关键避坑与硬约束

- `tests/test_shipped_wording.py:71` 严禁在 `plugins/gemini-advisor/**` 与 `docs/zh/**` 出现外部插件目录字面量，仅允许通用正则 `^\.[a-z0-9-]+-advisor/running/[0-9a-f]{64}\.json$`；随包文本不得写历史原因或已退役旧名。
- `tests/test_context_budget.py` 严守总计 `≤ 17,000` 字符及单文件上限；`tests/test_gate_list_parity.py` 校验 `delegation-card.md` 的 5 项决策门；`tests/test_zh_mirror.py` 校验一对一中文孪生存在。
- `tests/test_gate_core_replay.py` 校验 `tests/replay/manifest.json` 的 sha256，须先改用例再改核心，稳定后刷新 manifest。
- `routing-profile.md` 的 `## Codex scenes` 表格保持四行格式不变，独立 Gemini 评审拨盘 `gemini-4-hydrogen[high*, xhigh]` 放在该表之外，声明日期更新为 `2026-12-19` 并同步 `docs/zh/skills/orchestration/routing-profile.md`。
- 实施期间本机仍在运行旧版 `8b59911` 钩子：调用 `exit_plan_mode` 时避免出现未围栏的无关 `Unit:` 示例行或顶格复杂方案标记（因旧版 `_COMPLEX` 扫描原始全文）；纯协调件计划须在 `basis=` 包含 `不改动` 以满足旧版 `READONLY_BASIS_RE`；第一批与第二批 Codex `work` 单元文件在回执完成前由旧版 `edit-gate` 锁定，不得由主会话直接写盘。
