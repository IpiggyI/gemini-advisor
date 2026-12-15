# 06：提交入口、收尾关口与读取记录

Status: resolved

**前置阻塞：** 02、04、05

**依据：** [规格](../spec.md)

**建设内容：**
- 实现规格第 5.4 节与第六节，涉及 `command-gate.py`、`receipt-gate.py`、新增的 `read-gate.py`、`run-hook.sh`、`run-hook.cmd`、`hooks.json`。
- `tests/test_hooks_windows.cjs` 要同步更新：其中写入关口的首拒用例改为持续拒绝，并新增提交拒绝与读取记录的用例。

## 验收标准

- [x] 定稿方向第七节第 1、6、7 项能通过进程级测试复现，并得到期望结果。
- [x] 快速筛选：普通命令不启动 Python；含 `commit` 或 `push` 的命令会进入 Python。
- [x] `read-gate` 一律放行，并追加记录两种口径。
- [x] `agy plugin validate plugins/gemini-advisor --strict --json` 通过。

## Comments
- **2026-12-15**：codex 车道，`gpt-6.3-astra[medium]`（提交值），复用工单 05 的会话 `01a279f4-c23e-7042-8e34-d6bcc69de59d`，回执 `94bdaf0937384cb4…`，状态 `complete`。车道运行的 11 项检查全部通过，其中 Windows 原生测试 8 项。第一次派发因标题含顿号被运行器以 `spec_invalid` 拒收，改标题后重派。主会话读了三个入口、两个启动脚本、`hooks.json` 和适配层新增函数，第一层验收通过。
  - 主会话修了两处：
    - 子代理收尾时也做验收覆盖检查。蜂群子代理写过文件，收尾就会被强制续跑一次，要它取得它无权取得的审查。现在子代理收尾只检查待办契约，与写入关口豁免子代理一致；主会话的收尾和提交入口照样能看到这些改动。`tests/test_receipt_gate.py` 新增对应用例，修复前失败。
    - 车道把 `run-hook.cmd` 的工作区换行改成了 LF。按 `.gitattributes` 的 `eol=crlf` 恢复为 CRLF，Windows 原生测试重跑 8 项通过。
  - 建议，不阻断：
    - Windows 上仓库键整串小写，读取记录的“已有会话改动”比较用的是原大小写路径，这类文件不会被标为豁免。只影响只记录数据。
    - `ByteOffset` 显式为 `null` 时估算会抛异常，这次读取不记录，只告警。
- **2026-12-15**：WSL 与 Windows 实机冒烟通过（见规格“Batch checks”的“真实会话冒烟”），关闭。
