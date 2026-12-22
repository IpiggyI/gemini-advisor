# 03 — 实现写入后一次性判断行提醒（`judgment-reminder.py`）

Status: resolved

Dependencies: 02

Files:
- `plugins/gemini-advisor/hooks/judgment-reminder.py`（新建）
- `tests/test_judgment_reminder.py`（新建）

## Objective

基于 Antigravity `PostInvocation` 协议实现写入后一次性提醒钩子：在主会话成功写入交付物后，若最近一条判断行为 `who=self`（或中文主会话）或本会话尚无判断行，通过 `injectSteps` 送达一句简明提醒，绝不拦截写入或要求补写判断行。

## Requirements

1. 豁免范围：子代理（`is_subagent(data)`）、缺失/无效 `conversationId` 或 `transcriptPath`、读取异常、不可解析轨迹，一律静默输出 `{}` 并以退出码 `0` 结束。
2. 写入识别与结果关联：
   - 按 `initialNumSteps` 筛选本次模型调用新增的 `PLANNER_RESPONSE` 行（`step_index >= initialNumSteps`）。
   - 提取其中的 `write_file` / `edit_file` 工具调用，并按顺序关联其后紧跟的 `GENERIC` 工具结果行；跳过失败、报错、被拒或缺失对应结果的调用。
   - 调用 `unit_rules.write_target(..., skip_temp=True)` 过滤协调件、临时路径、工作区外路径与通用外部运行标记；若本次调用无有效交付物成功写入，直接返回 `{}`。
3. 判断行提取与去重键：
   - 仅从本次触发写入所在位置及之前的 `PLANNER_RESPONSE` 正文提取最新一条有效判断行（忽略代码块围栏、引用块、用户输入及注入消息；后写声明不得解释前次写入）。
   - 若最近判断行的执行方不是 `self`（如 `work`/`codex`/`swarm`/`research`/`review`/`plan`），返回 `{}` 不提醒。
   - 若为 `who=self`，去重对象含 `(step_index, raw_line)`，使两个正文相同的独立工作单元各自只提醒一次；若尚无判断行，去重对象为 `"missing"`，整个会话仅提醒一次。
   - 一次调用包含多次交付物写入时，只生成一条提醒。
4. 标记与输出格式：
   - 先调用 `claim_reminder_marker(session_id, "judgment", subject)` 独占创建标记，仅成功创建时返回提醒；已存在或写失败均返回 `{}`。
   - 返回严格符合 `PostInvocationHookResult` 模式的 JSON：`{"injectSteps": [{"systemMessage": {"systemMessage": "<text>"}}], "terminationBehavior": ""}`。
   - 提醒文案以 `gemini-advisor judgment reminder:` 开头，简明英文，陈述事实与可选动作（若委派默认或用户声明将该单元交给其他角色则改派，否则继续；跳过适用默认时用一句话说明理由；无需为此补写判断行；若用户已明确免审或要求自己做则照做）。
5. 异常路径永远输出 `{}`、退出码 `0`，绝不输出 `decision` 或 `permissionDecision`。
6. `tests/test_judgment_reminder.py`（隔离 `HOME`/`USERPROFILE`）覆盖：不输出拒绝、成功写入触发 `self` 提醒与 `missing` 提醒、二次重复静默、不同步骤同文案单元各提醒一次、一次调用多写入合并为一条、纯读取不重复提醒、失败/报错写入跳过、先写后声明不追溯、协调件/临时路径/工作区外/通用外部标记/子代理豁免、代码块内示例忽略、表格与 `Unit:` 行双格式识别、标记不可写降级与并发双进程仅提醒一次。

## Verification

- `python3 tests/test_judgment_reminder.py`

## Comments

- 2026-12-22：随 `.scratch/1.3.0-reminders/spec.md` 创建，等待批准。
- 2026-12-22：已由 Codex `work` 回执 `956e40f3c897` 完成，`python3 tests/test_judgment_reminder.py` 8 项通过。
