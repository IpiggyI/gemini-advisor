# 规划与决策门

按 `delegation-card.md` 的编号执行。琐碎常量调整、文案润色和单行配置改值豁免。

**规划阶段（第 1 至 3 项）**

用 `codex` 的 `scene=plan` 进行盲双轨规划，请用户批准。规划期间只用只读 `plan`、`check` 和原生 `research`。批准后才能派 `scene=work`。

**执行阶段（第 4 至 5 项）**

4. 降低标准前直接请用户批准。
5. 仅实现或检查失败时派 `codex` 的 `scene=check`，第三次尝试前核实根因。审查同处连续两轮阻断不适用本项，按 `SKILL.md` 停补。

## 通过 `exit_plan_mode` 提交

列出文件与验证命令，至少提供一条独占一行的合法分工声明。例如：

`Unit: parser who=self basis=局部修正解析器`

涉及高风险架构、迁移或跨模块改动时，独立起草，只向 Codex 提供目标、文件与约束，不透露结论。用 `file:line` 证据核验分歧。

写入 `Plan: complex` 和 `Codex: <hash>`，哈希取自已完成的 `scene=plan` 回执 `.gemini-advisor/receipts/<spec_hash>.json` 的 64 位十六进制 `spec_hash`。按四个标题合并。

- **一致结论**
- **采纳增量**
- **代码核验排除项**
- **待拍板分歧**
