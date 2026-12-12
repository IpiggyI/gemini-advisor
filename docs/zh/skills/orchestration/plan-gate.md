# 规划关口与决策二分（`plan-gate.py`）

本按需参考文档规范规划呈交、`Plan: complex` 双轨合并协议以及规划/执行期边界。

## 决策类型门按阶段二分

**规划期触发（第 1–3 项 → `codex` `scene=plan` 盲双轨 + 交用户拍板）：**
1. architecture, data migration, API shape, or refactor strategy（确定架构、数据迁移、API 形态或重构策略）
2. overturning an established plan（推翻既定方案）
3. changing a public interface or cross-module dependency（修改公共接口或跨模块依赖）

**执行期触发（第 4–5 项）：**
4. relaxing acceptance criteria（放宽验收标准）→ 直接交用户拍板，绝不静默降低断言或验收门槛
5. the same problem failing twice（同一问题连续两次失败）→ 立即派发 `codex` `scene=check` 按源码行号做事实核查与根因定位，禁止盲目第三次试错

琐碎改值（常量微调、文案润色、单行配置修改）豁免本门禁。

## 规划态护栏与标准方案流程

- **规划阶段严禁派发 `scene=work`：** `Orchestrator` 规划阶段宿主不拦截 `advisor_dispatch`，代理须自觉仅在规划态使用只读 `plan`、`check` 或 `research`，待审批通过后再执行 `work`。
- **标准方案呈交：** 在 `Orchestrator` 下完成方案与 `Unit:` 分工表（如 `Unit: step-fix who=self basis=verified scope`、`Unit: api-impl who=codex scene=work basis=isolated backend`）后呈请用户确认并调用 `exit_plan_mode`。

## 复杂方案协议（`Plan: complex`）

针对高风险架构调整或跨模块联动：
1. **盲双轨出案：** 主代理先列自有思路要点，同时独立向 `codex` 派发 `scene=plan`（仅提供事实需求与代码范围，不投喂倾向性结论）。
2. **源码逐条核验：** 对分歧点打开对应代码验证 `file:line`，采信事实而非偏好。
3. **四栏合流与回执绑定：** 传给 `exit_plan_mode` 的方案必须含 `Plan: complex`、至少一条合规 `Unit:` 行、已完成且 `scene == "plan"` 且 `error_class == "complete"` 的 `Codex: <64位hex>` 回执哈希，以及下列四个标题：
   - **一致结论**
   - **采纳增量**
   - **代码核验排除项**
   - **待拍板分歧**
