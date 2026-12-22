# 01 — 决策记录与公开契约冻结（ADR 0009）

Status: resolved

Dependencies: none

Files:
- `docs/adr/0009-reminders-not-refusals-and-surface-alignment.md`（新建）
- `docs/adr/0004-swimlane-workflow-native-agy-and-thin-mcp.md`（追加状态回指）
- `docs/adr/0005-simplify-routing-review-triage-and-drop-telemetry.md`（追加状态回指）
- `docs/adr/0006-gate-core-numbered-approval-and-session-coverage.md`（追加状态回指）
- `docs/adr/0007-approved-plan-gate-and-cross-vendor-review.md`（追加状态回指）
- `docs/adr/0008-review-triage-anti-formalism-and-host-small-edit.md`（追加状态回指）

## Objective

在修改任何代码与随包文档前，新增 ADR 0009 正式冻结 1.3.0 公开契约，并逐条记录对 ADR 0004–0008 的撤回与修订，避免后续工单把已废止的硬拦截改头换面重新写回。

## Requirements

1. 明确 1.3.0 职责边界：插件只负责传达与一次性提醒，绝不拒绝工具调用或永久阻断收尾；方案批准、撤销、附条件同意及免审意愿全部由主代理结合宿主选择题和用户原话判断。
2. 记录 Antigravity 1.6.1 实机钩子探针结论（`PreToolUse` `allow` 丢弃 `reason`、`PostToolUse` 仅 `overwriteResult`、`PostInvocation` 可用 `injectSteps`、`Stop` 支持一次性 `continue`）。
3. 冻结三项核心契约：三场景（`plan`/`work`/`review`）、7 个删除字段（`plan_id`、`unit_names`、`review_sha256`、`review_files`、`review_frozen_at`、`allow_stale_reuse_reason`、`escalate_reason`）与 `escalated`、三类保留拒绝（`GEMINI_ADVISOR_LANE_ACTIVE=1`、300 秒冷却、不可读或无事可做输入）。
4. 记录保持项与未采纳项：保留 `plan-gate.md` 文件名、保留 `receipt_version: 1`、钩子提醒用简明英文固定前缀、整树差异含未跟踪非忽略文件、非空无裁决词 `review` 报告不判 `empty_report`、不引入 Claude Code 代理文件体系与自动台账。
5. 列出与 `fable-advisor 7.4.0`（ADR 0050）的对齐点及 14 天观察窗复盘条件。
6. 在 ADR 0004–0008 的 `Status` 行或文末追加简短回指，指向 ADR 0009，不破坏原有历史正文。

## Verification

- 人工核对 ADR 0009 涵盖 `spec.md` 第 1–5 节全部决策，且相对链接均可解析到仓库内跟踪文件。
- 运行 `git diff --stat docs/adr/` 确认仅新增 ADR 0009 及更新 ADR 0004–0008 回指。

## Comments

- 2026-12-22：随 `.scratch/1.3.0-reminders/spec.md` 创建，等待批准。
- 2026-12-22：已创建 `docs/adr/0009-reminders-not-refusals-and-surface-alignment.md` 并完成 ADR 0004–0008 的状态追记回指。
