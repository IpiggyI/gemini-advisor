# 07：随包文档、中文孪生与决策记录

Status: resolved

**前置阻塞：** 05、06

**依据：** [规格](../spec.md)

**建设内容：**
- 实现规格第九节。随包文档由主会话自写，完成后做跨厂商审查。
- 新增 ADR 0006，并修订 ADR 0005 第 39 行。

## 验收标准

- [x] `tests/test_zh_mirror.py`、`tests/test_shipped_wording.py`、`tests/test_context_budget.py`、`tests/test_gate_list_parity.py` 全部通过。
- [x] 预算只按椰椰的裁决调整：限 `rules/AGENTS.md` 与 `plan-gate.md`，每个最多提高 20%，总预算不变。
- [x] 跨厂商审查没有阻断问题。（两轮后剩余两处阻断项由主会话修复；椰椰批准补一次窄范围复审，结论 `ACCEPT`。）

## Comments
- **2026-12-15**：主会话自写。
  - 随包文档：`rules/AGENTS.md`、`delegation-card.md`、`SKILL.md`、`plan-gate.md`、`scenes/review.md`、`runners.md` 及中文孪生，改为编号分工表与 `批准 P<n>`，新增验收覆盖说明和第 2 轮异议复核。
  - 预算：`rules/AGENTS.md` 530 提到 580（+9.4%），`plan-gate.md` 1340 提到 1608（+20.0%），总预算 17000 不变。卡片、`SKILL.md`、`review.md`、`runners.md` 靠压缩原文放下。
  - 测试：`test_gate_list_parity.py` 的微小改动断言要求同时写明仍需已获批的分工表；`test_context_budget.py` 按上面两项调整。
  - 规格第九节没有列出 `README.md`，但它的第 12、13、42 行仍描述旧流程，按文档一致性一并改写，并补上 `read-gate` 与提交、收尾的新行为。
  - 决策记录：新增 ADR 0006；ADR 0005 第 39 行改为指向 0006，并按 ADR 0004 的惯例在 0004、0005 末尾追加“后续演进”回指。
  - 待处理：`docs/agents/plugin-release.md` 的检查清单缺少 `test_gate_core_replay.py`、`test_gemini_adapter.py`、`test_read_gate.py`。该文件有椰椰未提交的其他改动，本轮未动，留待提交前确认。
- **2026-12-15**：批量跨厂商审查两轮结束。第 2 轮两路仍各有一处阻断项，主会话已修复，未再送审，详见规格“Batch checks”。
- **2026-12-15**：两处修复的窄范围复审：codex 车道，`gpt-6.3-astra[medium]`，新会话 `01a27a22-4ac1-7640-8516-9b52e7a55fd5`，回执 `c16b816c1564d2997bc7b2df6fde32cdf99addbb06452bd9b8656ab75e0cf16c`，结论 `ACCEPT`，无阻断项。回执标为 `verification_failed`，原因是合同把说明文字写进了 `verification`，运行器把它们当命令执行；评审本身运行的三个测试退出码均为 0。
- **2026-12-15**：椰椰同意后，`docs/agents/plugin-release.md` 的检查清单已加入 `test_read_gate.py`、`test_gemini_adapter.py`、`test_gate_core_replay.py`。该文件另有椰椰自己的未提交改动，所以没有进第 2 步的提交。
- **2026-12-15**：WSL 与 Windows 实机冒烟通过（见规格“Batch checks”的“真实会话冒烟”），关闭。
