---
scene: plan
mode: report
default_dial: gpt-6.3-astra[medium]
escalation_dial: gpt-6.3-astra[high]
auto_diff: false
after: Discuss the plan and open decisions.
---

## 场景 `plan`

用于诊断或事实核查时，直接以 `file:line` 证据回答问题并给出根因。

用于设计时，给出已核实的文件与符号、工作单元、接口、失败处理、验证命令、待决事项与 `GAPS`。
