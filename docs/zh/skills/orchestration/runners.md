# runner——codex 车道

首次运行 runner 之前先读本指南。主代理通过确定性脚本 `scripts/run-codex.mjs` 直接驱动 GPT 家族（`gpt-6.2-sol`、`gpt-6.2-astra`），依赖 [OpenAI Codex CLI](https://github.com/openai/codex) 与 Node。runner 在 `implement` 模式下服务 `worker` 角色，在 `report` 模式下服务只读 `advisor` 角色（`explorer` 运行在 `agy` 车道；见下文「报告模式」）。

## 0. 路由与前言到达车道

runner 会读取当前 `mode` 对应的前言文件——`implement` 读 `lane-preamble.md`，`report` 读 `lane-preamble-report.md`（相对 `<plugin-root>/scripts/` 解析）——并原文拼在五部契约之前传给车道。若当前模式的前言文件缺失，runner 在拉起 CLI 之前以非零状态退出，绝不静默丢弃执行侧契约。runner 的路由写在 spec 里：包含 `role`、`tier`、`basis`，以及由 `model` 与 `effort` 构成的拨盘（第 1 节）。

## 1. 编写 spec

在 `implement` 模式下，从干净工作树起步——`git status --porcelain` 为空。runner 通过 `git status` 检测车道改动，事前已有脏文件会让空跑被误认成产出（见下文 `no_diff`）。

将五部契约写成 JSON 写入目标仓库的 `.gemini-advisor/pending/<slug>.json`：

```json
{
  "objective": "…", "files": ["…"], "interfaces": "…", "constraints": "…",
  "verification": ["…shell command…"],
  "role": "worker", "tier": "crux", "basis": {"kind": "key-difficulty", "ref": "…"},
  "model": "gpt-6.2-astra", "effort": "medium", "service_tier": "fast", "idle_timeout_sec": 600
}
```

路由字段要求如下：

- `role`：`implement` 模式取 `worker`；`report` 模式取 `advisor`。
- `tier`：`mainstay`、`crux` 或 `rescue`。runner 拒绝 `same-model`：同模派发仅限 `agy` 车道。
- `basis`：`{"kind": …, "ref": …}`，高于 `mainstay` 时必填，`mainstay` 可选；`kind` 须为 `SKILL.md` 允许该角色在该档位使用的种类，`ref` 非空。
- 拨盘（`model` 与 `effort`）必须落在档案 `Antigravity 候选` 表对应角色与档位的格内。codex runner 按补全省略默认值之后的有效拨盘检查。

路由校验未通过的 spec 在启动 CLI 之前即被判为 `spec_invalid` 拒绝。校验只检查依据存在且格式正确，依据真伪仍由主代理判断。

调优字段全部可选且 fail-loud——越界取值或未知顶层键会被判为 `spec_invalid`，绝不静默截断或改写。回执忠实记录 runner 提交给 CLI 的值：

- `model`：静态白名单 `gpt-6.2-astra`（默认）、`gpt-6.2-sol`、`gpt-6-astra` 或 `gpt-6.1-sol`，其余值一律判 `spec_invalid`。
- `effort`：`model_reasoning_effort`，可选 `low | medium | high | xhigh | max`。省略时按型号提交 runner 的省略默认：`gpt-6.2-astra` 与 `gpt-6-astra` 为 `medium`，`gpt-6.2-sol` 与 `gpt-6.1-sol` 为 `high`；这只是 runner 的省略默认，具体任务选哪个拨盘由填充表决定。
- `title`：可选，原文纯文本。runner 将提示词首行写为 `[车道] ` 接 `title`；省略时以 spec 文件名（去掉 `.json`）替代。CLI 会话列表以该行作为会话名，前缀标识将车道会话与普通会话区分开。读者是用户，因此标题用用户语言的单个名词短语，只含描述目标的词，不含数字与标点，除标识外最多 12 个汉字或 6 个英文词（如 `Token renewal API`）。其余细节全部放进五部契约。
- `service_tier`：留空走 Codex 默认；`"fast"` 是 Codex 快速档：速度约提升 1.5 倍、ChatGPT 额度消耗约 2.5 倍、不损失智能，API key 计费下不生效。
- `profile`：默认不填；仅在用户明确指定 Codex profile 时设置。runner 在 `exec` 后传入 `--profile <name>`，由 Codex 在基础配置之上叠加 `$CODEX_HOME/<name>.config.toml`，新建与续跑通用。
- `idle_timeout_sec`：静默超时（默认 600 秒）：事件流在最后一次事件之后静默超过该时长即杀死子 CLI 进程。持续产出事件的车道可以一直跑下去；只有长时间静默才会被切断，而切断路径会跳过验证，丢失全部验证证据。
- `timeout_sec`：整次运行的可选绝对时长上限；默认不设上限。只在当前请求明确限时时填写；记忆或笔记里的数字不算依据。
- `resume_session_id`：既有 codex 会话 id；见下文「返工票」。
- `mode`：`implement`（默认）或 `report`；见下文「报告模式」。

**永不切模型。** runner 从不自行换模型。在会话尚未建立前即失败的情况（`preparation_stalled`，或尚未得到 session id 的 `codex_failed`）只试一次并直接回报：回执记录该错误类别，`model_requested` 与 `model_used` 均记原请求型号。之后由主代理按 [SKILL.md](SKILL.md)「改道」处理。

## 2. 运行 runner

本技能所在目录为 `<plugin-root>/skills/orchestration`，runner 位于上两级目录：

```bash
node "<plugin-root>/scripts/run-codex.mjs" --spec .gemini-advisor/pending/<slug>.json --cwd "$(pwd)"
```

## 3. 在 Antigravity 中等待 runner

车道完成的唯一标志是 **runner 进程退出**——既看不得事件流暂时停顿，也看不得某个睡眠定时器。

完成证据是 pending 文件被删除，或 `.gemini-advisor/receipts/` 下出现回执。

通过 `run_command` 调用有两种等待方式：

- **短任务前台等待。** 预计几秒内结束的 spec 可设 `WaitMsBeforeAsync: 10000`（工具上限 10,000 ms）；若超时未结束，宿主会自动转后台并在退出时唤醒主会话。
- **后台等待（多数 `worker` 与 `advisor` 任务推荐）。** 设 `WaitMsBeforeAsync: 500` 与 `IsDaemon: false`，随后继续无关工作或结束回合。Antigravity 的响应式唤醒机制会在进程退出后自动恢复会话；届时再审阅回执。只要运行中标记新鲜，receipt gate 会放行本轮结束。

禁止自写任何等待循环：不要写 `sleep`、`while`、`until`、`pgrep`，也不要循环调用 `manage_task{Action:"status"}`。重读日志文件不能替代等待进程退出。并发执行多份 codex 契约时，在同一回合分别发起各自的 `run_command` 调用（并发写入者各自使用独立的 `--cwd` 目录）。

运行期间，runner 会在 `.gemini-advisor/running/<spec_hash>.json` 维护运行中标记（记录 runner、pid、spec 路径、开始时间、当前阶段 `preparing | cli | verifying`、事件数与 `session_id`），每 60 秒刷新一次并在 stderr 打印一行进度，如 `[run-codex] running 4m00s; phase cli; 132 events; last event 0m12s ago`。runner 会在任何观察到的退出路径上删除该标记；超过 180 秒未刷新的标记视为已死 runner。若启动时发现对应标记仍新鲜，runner 直接以状态 1 退出，不写回执也不拉起 CLI：同一份 spec 同一时刻只允许一个 runner。

CLI 进程退出后，runner 停止执行计时器并留出最多 2 秒让继承的标准输出管道排空，随后释放残余管道、记录诊断并按观察到的退出码继续验证和写回执。预检、Git 检查与验证命令共用同一套管道排空上限；这不会限制仍在运行中的验证命令本身。

超时与中断在 POSIX 上分两步终止 CLI 进程树：runner 先向 CLI 进程组发 SIGINT 让其收尾并关闭会话记录，5 秒宽限期后仍存活再发 SIGKILL。独立清理总限从第一信号起算：POSIX 为 7 秒（宽限 5 秒加 2 秒），Windows 为 2 秒；CLI 退出后管道最多再等 2 秒。Windows `taskkill` 自身也有 2 秒运行上限和 2 秒清理上限。杀进程失败不会让等待永久挂死。若诊断提示未观察到进程退出，继续或再派写入者前先确认并终止残留进程；失败回执不保证子进程树已清理干净。

让 runner 自然结束永远比强杀便宜。子 CLI 脱离进程组运行，不会顺带收到发给 runner 进程组的信号。runner 捕获 SIGTERM 与 SIGINT 并按上述步骤清理子进程树、写入 `interrupted` 回执——而直接调用 `manage_task{Action:"kill"}` 或发 `SIGKILL` 可能导致子 CLI 继续留在后台修改仓库且没有回执。

codex 车道运行期间没有消息通道：runner 一次性交付提示词。如需中途纠偏，按运行中标记里的 `pid` 执行 `kill <pid>` 发送 SIGTERM 让中断清理链完整跑完（CLI 不响应 SIGINT 时最多耗时 7 秒）。随后删除旧 pending spec，带着 `interrupted` 回执里的 `codex_session_id` 作为 `resume_session_id` 重新排队修正契约即可续上原上下文。

静默超时只检测无事件流：持续输出事件却停滞空转的车道不会触发静默超时，若未设 `timeout_sec` 也没有总时长上限。长任务后台运行期间，主代理可在穿插工作时查看最新进度行与工作树变化，但查看不能替代等待 runner 退出。车道可能长时间检索、分析或跑测试而不改文件，因此无文件改动本身不等于跑飞；此时应读取 `$CODEX_HOME/sessions/<YYYY>/<MM>/<DD>/rollout-<timestamp>-<session id>.jsonl`（`$CODEX_HOME` 默认 `~/.codex`）中对应标记 `session_id` 的会话尾部输出。全新运行的 codex 标记在首次读到会话 id 刷新前为 `null`，续跑从一开始即带 `resume_session_id`。`session_id` 为 `null` 时主代理不得凭猜测中断任务。只有确认输出在无进展地原地打转时，才按上述 `kill <pid>` 流程终止。

## 4. 评判回执

runner 将回执输出到 stdout 并写入 `.gemini-advisor/receipts/<spec_hash>.json`：

- `error_class`：`complete | spec_invalid | codex_unavailable | preparation_stalled | idle_timeout | timeout | interrupted | codex_failed | verification_failed | no_diff | unexpected_diff | empty_report | git_status_failed`。
- `codex_session_id`：绑定到本次派生进程的事件流，绝不会和并发会话混淆；续跑时等于原 `resume_session_id`。
- `model_requested`、`model_used`、`fallback_reason`（恒为 null）、`resumed_from`（无续跑时为 null）、`end_to_close_ms`（终止事件至进程自然关闭耗时；未见终止事件或管道被强行释放时为 null，属诊断字段而非门槛）、`max_idle_ms`（子进程创建至最后事件间最长事件间隔；未观测到事件时为 null，用于评估静默阈值是否过紧或余量大小）、`idle_timeout_sec` 与 `timeout_sec`（实际生效值；未封顶时 `timeout_sec` 为 null）。三层语义：`model_requested` 是 spec 请求的型号，`model_used` 与 `effort` 是 runner 提交给 CLI 的参数，runner 不去回读 CLI 运行事件确认实际执行配置——引用回执的型号与强度时写「已提交，未观测」。
- `dirty_baseline`：跑前 `git status --porcelain` 非空为 `true`、为空为 `false`、预检 `git status` 失败为 `null`（运行继续）。两种模式都会记录。
- `role`、`tier`、`basis`：spec 提交的路由信息。`lane_finished_at`：CLI 进程退出时刻，记录在 runner 跑验证之前；作为续用窗口的计时起点（见「返工票」）。
- `changed_files`，以及每条验证命令的 `exit_code`、`output_tail`（合并输出末尾 2,000 字符）和 `output_log`（相对 `--cwd` 的路径 `.gemini-advisor/receipts/<spec_hash>.verification-<n>.log`，保存完整输出；写文件失败时为 null）。

收到 `complete` 时 runner 会自行删除 pending spec。

在 `implement` 模式下，`files` 非空且没有任何改动时记为 `no_diff`，pending 文件保留。普通任务出现该状态属静默空跑，需排查；在返工票上则是缺陷未复现时的合理回复，此时阅读报告、删除 pending 文件并如实说明。`implement` 模式下无法判定改动集合记为 `git_status_failed`，不算 `complete`。报告模式不触发该状态：跑后 `git status` 失败只留空 `changed_files` 并保留 `dirty_baseline`，随后照常按 `empty_report` 与 `complete` 裁决。

`idle_timeout` 与 `timeout` 说明是计时器切断了车道，而非产出必错——且两条超时路径都跳过了验证，回执不含可评判的验证证据。被切会话的磁盘状态完好，在续用窗口内（见「返工票」）干净的恢复方式是开一张带该回执 `codex_session_id` 作 `resume_session_id` 的返工票让原会话收尾验证。不要自己替被切车道手跑验证代过。

runner 会在 CLI 退出后自己再跑一遍契约 `verification` 清单并把输出记入回执。同时前言会要求车道在退出前把自己最后一次相关编辑后尚未见过的命令跑一遍，以把低成本修复留在车道内部。读失败细节时应从 `output_log` 定位具体失败用例并只复测失败项，不要把整份清单重跑一遍。`complete` 回执只是该契约的证据，既不等于契约已通过验收，也不等于整体任务完成。

codex 车道验收通过 = `error_class: complete` + 非空 `codex_session_id` + 验证输出可对照工作树抽检通过 + diff 通过 [SKILL.md](SKILL.md) 的分层验收。缺失或非 `complete` 的回执一律算未完成。Tier 3 启用 advisor 的验收形状，选用哪个填充查填充表的 advisor 行。

务必把 `.gemini-advisor/` 加入目标仓库的 `.gitignore`——回执内嵌命令输出。回执以 spec 哈希命名，不同 spec 并发运行不会互相覆盖回执——但多个写入者共用一棵工作树会互相覆盖源码改动，光改 pending 文件名不算隔离。挑更优 diff 的赛跑必须为每位选手配独立工作目录（`codex` 用 `git worktree add`，`agy` 选手用 `workspace: "share"` 或 `"branch"`），运行 `codex` 时各自持有自己的 pending spec 与 `--cwd` 并把回执写入各自目录；移除 worktree 前先转移其中的 `.gemini-advisor/receipts/` 回执与日志。所有并发的 `codex` 写入契约都遵循同样隔离规则。

### receipt gate（`hooks/receipt-gate.py`）

回执由插件 `Stop` 钩子（**receipt gate**）机械兜底：只要 `.gemini-advisor/pending/` 下还有缺少 `complete` 回执且无新鲜运行中标记的 spec，钩子就会返回 `decision: "continue"` 阻止结束。存在新鲜运行中标记时允许结束回合，因为后台 runner 退出后宿主会唤醒主会话。放弃或改道某份待办 spec 时必须删除其 pending 文件并明确向用户说明，严禁只靠门禁兜底。门禁只检查回执是否存在且为 `complete`，内容审查仍由主代理承担。

## 返工票

返工票是一份新的五部 pending 文件，且携带上轮被返工运行的 `codex_session_id` 作为 `resume_session_id`。runner 会执行 `codex exec resume <id>` 复用已付费上下文；回执记录 `resumed_from`，其会话 id 仍等于原 id。Objective 写清缺陷，Files 保持原范围，Verification 写覆盖失败用例与修复波及面的最小可运行检查——内文不含修复方案（格式见 [SKILL.md](SKILL.md)）。若返工票仍未通过，按归因决定下一步（见 `SKILL.md`「升级梯」）：契约缺口在返工上限内继续带 `resume_session_id` 发修正契约；能力失败按 `SKILL.md` 升级梯升至下一档开新会话——去掉 `resume_session_id`，在接管契约里附上原契约、上轮报告与回执。

每次复用会话都必须在车道续用窗口内进行（见 `SKILL.md`「会话续用」与路由档案「会话续用窗口」）。在 `codex` 车道，计时起点是回执里的 `lane_finished_at`。严禁使用 `finished_at`：它在验证跑完之后才写。超出窗口或返工上限时去掉 `resume_session_id`，在同档位同拨盘开新会话并带上缺陷、原契约、上轮报告与回执。

## 报告模式

`mode` 是 codex runner 的可选字段：`implement`（默认）或 `report`。报告模式将只读 `advisor` 角色派发到 GPT 家族且不期望改动工作树：

- CLI 在只读沙箱工具集下运行（`--sandbox read-only`）；`files` 表示只读范围且可为空；`verification` 可为空。
- 提示词前置 `lane-preamble-report.md`，而非 `lane-preamble.md`。
- 工作树无变化是正常结果并记为 `complete`；回执额外携带 `mode` 与 `report`（CLI 末条回复，即车道答案）。
- 开跑前工作树干净而跑后变脏的，判为错误类别 `unexpected_diff`，绝不算 `complete`：只读角色写了文件即失败。若 `dirty_baseline` 为 `true`，则跳过 `unexpected_diff`，照常判定 `empty_report` 与 `complete`，`changed_files` 仍记录跑后观察值；此时只读沙箱工具集是唯一写保护。
- 报告模式下跑后 `git status` 失败不报 `git_status_failed`。`dirty_baseline` 保持开跑前记录（开跑前也失败如无 git 仓库时为 `null`），照常判定 `empty_report` 与 `complete`；只读工具集充当写保护。
- 收到的报告文本为空或全空白时记为 `empty_report`，绝不算 `complete`：只读角色未给出有效回答，pending spec 保留。无 git 时该规则同样生效。
- 报告模式判定优先级：先 `unexpected_diff`（车道弄脏工作树），再 `empty_report`，最后 `complete`。`git_status_failed` 不在该判定序列中。
- receipt gate 规则照常生效：缺 `complete` 回执的报告模式 pending spec 同样阻止结束会话。

未知的 `mode` 取值判 `spec_invalid`。pending/回执流、等待协议与 `resume_session_id` 在报告模式下完全一致。

## 派发，而非探测

切勿在路由前探测 Codex 登录态或发试探性的 `codex exec` ping：直接按路由派发并让 runner 回执决定——`codex_unavailable` 会触发 [SKILL.md](SKILL.md) 的改道规则。事前最多只检查命令是否存在（`which codex`）。
