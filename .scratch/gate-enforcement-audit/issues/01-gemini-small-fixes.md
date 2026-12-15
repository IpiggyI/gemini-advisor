# 01：gemini-advisor 三项先行小修

Status: resolved

**前置阻塞：** 无

**依据：** [gemini 定稿方向](../gemini-advisor-direction.md)第三节第 8 项；[通用策略](../advisor-gate-general-strategy.md)第五节第 1 步。椰椰于 2026-12-15 批准计划，验收含一次跨厂商审查。

**建设内容：**
- 三处 `spawn` 补 `windowsHide: true`（`run-codex.mjs`、`runner-common.mjs` 两处），写法与 Windows 已装副本一致。
- `Unit:` 行容错：接受列表符号 `-`、`*`、`+` 与编号 `1.`、`1)`，接受整行反引号包裹（缺少结尾反引号也接受），`who=`、`scene=`、`basis=` 顺序任意。每个字段以第一次出现为准，后面重复出现的字段名当作所在字段的文字。`who` 与 `scene` 取等号后的第一个词。
- `_has_approved_plan`：计划里至少有一条 `who=self` 且依据不属于只读的单元，`exit_plan_mode` 才授权主线程写入。

**不在范围：** 首拒放行锁、“Plan mode is off”判定、文档修改、升版本、发版、提交。`plugins/gemini-advisor/rules/AGENTS.md:3` 的“或取得 `exit_plan_mode` 批准”在第 2 步整句重写；如果本单独立发版，发版前先改这一行。

## 验收标准

- [x] `tests/test_plan_gate.py` 新增的容错用例逐条单独判断，与拒绝用例一起，在旧代码上失败，在新代码上通过。
- [x] `tests/test_edit_gate.py` 新增三例：只含 `who=codex` 的计划、只读 `self` 计划被拒，反引号包裹的可见 `Unit:` 行被放行。三例在旧代码上失败，在新代码上通过。
- [x] `Unit: who-check who=self basis=补全 who=self 检查` 仍判为合法（旧解析器也判为合法，作为防回退用例）。
- [x] 两个运行器脚本去掉换行符差异后，与 `%USERPROFILE%\.gemini\config\plugins\gemini-advisor\scripts\` 下的已装副本逐字一致。
- [x] 跨厂商审查回执无阻断问题（回执 `d1f2dd19bf8439c0725bea3a8e9fd14b3591559a054a62625615cfad52587ac3`）。

## 已知限制

- `basis` 文字里如果出现尚未出现过的字段名，例如 `who=self basis=不加 scene=work 参数`，这个字段名会被当成字段，这一行判为格式错误。旧解析器把它判为合法。

## Batch checks

本单覆盖全部改动，执行者为主会话，时间为 2026-12-15。

- `agy plugin validate plugins/gemini-advisor --strict --json`：通过，`findings` 为空。
- `docs/agents/plugin-release.md` 列出的 13 个 Python 测试：全部通过（退出码 0）。
- `tests/test_runner_lifecycle_windows.cjs`、`tests/test_hooks_windows.cjs`：在 WSL 的 Node 下只输出跳过；改用 Windows 端 `node.exe` 运行，全部通过。
- 采纳审查建议、拆分容错用例之后，重跑 `python3 tests/test_plan_gate.py`：通过。这次只改了测试文件，其余检查的证据仍然有效。

## Comments

- **2026-12-15**：实现与验收完成，尚未提交；椰椰授权提交后改为 `resolved`。
  - 偏离已批准计划一处：计划写的是“同一字段出现两次判为格式错误”。实现改为“以第一次出现为准”，因为前者会把旧解析器接受的 `Unit: who-check who=self basis=补全 who=self 检查` 判为错误。
  - 跨厂商审查：codex 通道，`gpt-6.3-astra[medium]`（提交值），只读模式，会话 `01a279d0-61d3-7053-be99-a2fa9d7632d9`，结论为接受，没有阻断问题。审查方用新旧两版代码复核了 108 种格式组合。
  - 建议一：容错用例合在一个计划里判断，其中一条回退时测试仍会通过。已改为逐条断言。
  - 建议二：缺少结尾反引号的行也被接受。这是有意的容错，已写入建设内容，并加了对应用例。
- **2026-12-15**：椰椰授权后，在分支 `gate-core` 上提交为 `e113774`，未推送。
