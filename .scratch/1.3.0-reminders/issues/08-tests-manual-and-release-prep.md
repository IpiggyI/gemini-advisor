# 08 — 清理旧测试、Windows 测试更新、版本说明书与发布前验收

Status: ready-for-human

Dependencies: 03, 04, 06, 07

Files:
- `tests/replay/`（删除整目录）
- `tests/test_gate_core_replay.py`（删除）
- `tests/test_plan_gate.py`（删除）
- `tests/test_edit_gate.py`（删除）
- `tests/test_command_gate.py`（删除）
- `tests/test_receipt_gate.py`（删除）
- `tests/test_gemini_adapter.py`（删除）
- `tests/test_hooks_windows.cjs`（重写）
- `tests/test_runner_lifecycle_windows.cjs`（更新）
- `docs/manuals/1.3.0.html`（新建）
- `plugins/gemini-advisor/plugin.json`（更新版本号为 `1.3.0` 并更新描述）

## Objective

删除仅验证旧硬门禁的测试集，更新 Windows 原生 Node 测试，编写并实测 1.3.0 双层自明 HTML 版本说明书，递增版本号并执行发布前批次验收与宿主冒烟清单（未获椰椰授权前不提交、不推送、不重装）。

## Requirements

1. **删除旧测试**：整份删除 `tests/replay/` 及 6 个旧钩子/适配器测试文件，不留跳过标记。
2. **更新 Windows 原生测试**：
   - `tests/test_hooks_windows.cjs`：覆盖 `hooks.json` 无 `PreToolUse`、`SessionStart` 注入与 30 天提醒标记清理、`PostInvocation` 判断行提醒一次性注入、`Stop` 收尾提醒一次性 `continue` 与随后 `allow`、缺 Python fail-open、中文路径与括号路径、`run-hook.cmd` 无残留 `NUL`。
   - `tests/test_runner_lifecycle_windows.cjs`：去掉 `routing-profile.mjs` 复制与 `check` 场景，改用带 frontmatter 的场景或直接合法规格，核验 `GEMINI_ADVISOR_LANE_ACTIVE=1` 拒绝与子进程继承、非 `files` 差异与生命周期清理。
   - 在 Linux 下跳过只能记为 `skipped`，Windows 真机验收由原生 Windows Node 完成并单独记录。
3. **版本说明书 `docs/manuals/1.3.0.html`**：
   - 沿用离线单文件自包含中文 HTML、暖色中性浅色/深色双主题（`auto`/`light`/`dark` 持久化）与双层折叠抽屉基线（表层大白话上手，底层折叠抽屉零事实损失保留规则、字段、三类拒绝、协议与源码锚点）。
   - 完整覆盖：第一部分当前 1.3.0 行为（三钩子与一次提醒、拍板与风险触发评审、三场景与三类拒绝、三项结果交回、30 天清理与 14 天复盘）；第二部分相对 1.2.1 的全部改动与迁移注意（旧字段移除、在途待验收规格处理、旧测试清理、ADR 0009 索引）。
   - 递增版本号前完成两项校验：Python `html.parser` 检查（标签闭合、零外链 `http(s)://`、零相对文件 `href`、无重复 `id`、侧栏锚点与章节一一对应）以及仓外临时目录本地 `127.0.0.1` HTTP + `playwright-cli` 实测 `1440×900` 浅深双主题渲染（零控制台报错、零水平溢出、互动组件可用、截图目检）。
4. **更新清单**：`plugins/gemini-advisor/plugin.json` 的 `version` 更新为 `"1.3.0"`，`description` 同步为三场景与一次性提醒体系。
5. **批次验收与宿主冒烟**：按 `spec.md` `## Batch checks` 逐项运行并记录实际结果与输出；需要本机重装或 Windows 真机运行的项目先标为待用户授权/核验，不私自提交推送。

## Verification

- `agy plugin validate plugins/gemini-advisor --strict --json`
- 全部 13 个 Python 测试脚本全部通过（见 `spec.md` `## Batch checks`）
- `docs/manuals/1.3.0.html` 结构检查与双主题浏览器目检通过
- WSL/Windows 原生 Node 测试与真实宿主冒烟结果记录到 `spec.md` `## Batch checks`

## Comments

- 2026-12-22：随 `.scratch/1.3.0-reminders/spec.md` 创建，等待批准。
- 2026-12-22：已完成旧测试与 `__pycache__` 删除、两份 Windows `.cjs` 脚本重写/更新与 `node --check`、`docs/manuals/1.3.0.html` 结构及浅深双主题浏览器验收、`plugin.json` 递增至 `1.3.0` 及 WSL 全量验证（详见 `spec.md` `## Batch checks`）。保持 `ready-for-human`，待原生 Windows Node 实测、授权提交推送与双端安装后冒烟。
- 2026-12-22：椰椰已在原生 Windows 终端跑通 `node tests/test_hooks_windows.cjs`（PASS 1–6）与 `node tests/test_runner_lifecycle_windows.cjs`（recursive guard refused、inherited 2215ms、timeout 814ms、hang 2461ms）。保持 `ready-for-human`，待授权提交推送与双端安装 1.3.0 后完成真实宿主冒烟。
