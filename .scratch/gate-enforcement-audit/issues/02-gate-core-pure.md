# 02：共用核心模块的纯函数部分与回放用例

Status: resolved

**前置阻塞：** 无（规格已批准）

**依据：** [规格](../spec.md)

**建设内容：**
- 新增 `plugins/gemini-advisor/hooks/gate_core.py` 的上半部（纯函数）：
  - 规范事件与决定，见规格第二节；
  - 分工表、单元行（含 `files=`）、用户口令的解析，以及批准、闭环、拒绝名单、R3 集合的判定，见规格第三节；
  - 计划关口与写入关口的决定，见规格第 3.3、3.4 节；
  - 会话差异计入规则与覆盖判定，见规格第 5.2 节第 3 步与第 5.3 节；
  - 提交识别与收尾决定，见规格第 5.4 节；
  - R1、R2 两种口径的分类，见规格第六节；
  - 闭环记录与豁免快照，以 `state_patch` 的形式输出。
- `unit_rules.parse_unit_lines` 改为转调核心模块。返回结构不变，合法单元新增 `files` 键。
- 新增 `tests/replay/manifest.json`、`tests/replay/cases/*.json` 和 `tests/test_gate_core_replay.py`，见规格第八节。

## 验收标准

- [x] 规格第八节列出的 13 个必备用例都已建立，并且全部通过。每个用例都断言 `decision` 与 `reason_code`。
- [x] 测试检查核心模块只导入标准库，并核对清单里的哈希。
- [x] 模块文档字符串写明各公开函数的输入与输出，结构符合规格第十一节。
- [x] `tests/test_gate_list_parity.py`、`tests/test_plan_gate.py`、`tests/test_edit_gate.py` 不改也全部通过。
- [x] 不包含 git 采集器，那是工单 04 的内容。

## Comments
- **2026-12-15**：codex 车道，`gpt-6.3-astra[high]`（提交值），会话 `01a279e6-a18f-7912-8fd9-fc8b1f738d5d`，回执 `e2551ffcd1da739e…`，状态 `complete`。车道运行的 5 项检查全部通过。主会话按文件读了 `gate_core.py` 全文和 `unit_rules.py` 的差异，第一层验收通过。
  - 交给工单 04 的修正：
    - 删除的文件进入豁免快照；
    - 口令 `批准P3` 不带空格也接受。
  - 交给工单 03 返工：回执带上契约的 `files`，供适配层把回执对应到单元。
  - 建议，不阻断：R1 的 Gemini 口径扩展名少了 `.ndjson`、`.tsv`、`.out`、`.err`；分工表里有格式错误的行时，拒绝原因没有指明是哪一行。
- **2026-12-15**：WSL 与 Windows 实机冒烟通过（见规格“Batch checks”的“真实会话冒烟”），关闭。
