# 05：写入关口与计划关口接线

Status: resolved

**前置阻塞：** 02、04

**依据：** [规格](../spec.md)

**建设内容：**
- `edit-gate.py` 与 `plan-gate.py` 通过适配层调用核心模块，实现规格第 3.3、3.4 节，并删除首拒锁。

## 验收标准

- [x] 进程级测试覆盖规格第三节的所有原因码，包括没有有效批准、派出文件、没有自办单元、R3 放行、冲突方案和重复编号。
- [x] 同一调用原样重试不会被放行。
- [x] 不改动 `tests/test_hooks_windows.cjs`，这个文件归工单 06。

## Comments
- **2026-12-15**：codex 车道，`gpt-6.3-astra[medium]`（提交值），会话 `01a279f4-c23e-7042-8e34-d6bcc69de59d`，回执 `37bd67c0ceefe0d8…`，状态 `complete`。车道运行的 6 项检查全部通过。主会话读了两个入口和两份测试，第一层验收通过。
  - 车道报告的缺口已由主会话修复，改的是工单 04 的 `gemini_adapter.py`：
    - Git 不可用且状态文件缺失时，`apply_state_patch` 会再次调用 Git 建基线，钩子崩溃。现在改为警告后跳过保存。
    - 同一场景下，`load_session` 的替代状态标成 `lazy`，创建时间取当前时刻。这个截止点每次调用都往后移，所有批准都被作废。替代状态不落盘，现改为 `unavailable`，不再截止。
    - `tests/test_edit_gate.py` 新增 `without_git`：去掉任一处修复，这个用例都会失败。
  - 建议，不阻断：拒绝原因去掉了旧版的 `gemini-advisor edit gate:` 前缀，用户看不出是哪个钩子拒绝的。
- **2026-12-15**：WSL 与 Windows 实机冒烟通过（见规格“Batch checks”的“真实会话冒烟”），关闭。
