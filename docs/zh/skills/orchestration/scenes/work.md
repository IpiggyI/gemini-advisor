---
scene: work
mode: implement
default_dial: gpt-6.3-astra[medium]
escalation_dial: gpt-6.3-astra[high]
auto_diff: false
after: Inspect changes and checks.
---

## 场景 `work`

先读调用方与本地惯例，复用公共工具，保持改动在范围内。编辑完成后运行每条可用检查各一次，修复范围内失败并报告缺口。
