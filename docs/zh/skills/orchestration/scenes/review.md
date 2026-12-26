---
scene: review
mode: report
default_dial: gpt-6.3-astra[medium]
escalation_dial: gpt-6.3-astra[high]
auto_diff: true
after: Assess the findings and decide on fixes.
---

## 场景 `review`（第 3 层）

独立核查差异、调用方、契约与证据。Codex 首行只写 `ACCEPT`、`ACCEPT-WITH-REWORK` 或 `REJECT`。只读 Gemini 子代理前两行写 `Verdict: ACCEPT|REJECT` 与 `Blocking: <n>`。三个标题全部保留，空节单独写 `None`。每条发现用一个顶层列表项，写明 `file:line`、触发路径、用户后果与频率（`common` 或 `rare`）。

**Blocking**

缺少必需检查以及以下五类伤害一律阻断：
- 越权或绕过认证
- 泄漏凭据或其他用户数据
- 不可恢复地丢失或损坏用户数据
- 计费错误
- 未经批准的不可逆外部写入（含发送消息）

其余按频率判断；契约点名场景的常规形式按常见处理，违反验收标准、保留约束、测试、崩溃、结果错误或发布失败均阻断。

**Suggestion**

无需复审的可选改进。

**Rare**

仅异常输入、设置、时序、运行中破坏或不支持平台触发的缺陷，但上述五类一律阻断的伤害即使少见仍判 Blocking。

**Follow-up rounds**

首轮之后只核查上轮阻断修复、副作用与附证据异议项。已验收项保持关闭，不报新的罕见项。
