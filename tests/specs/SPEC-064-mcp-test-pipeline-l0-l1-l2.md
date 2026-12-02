# SPEC-064：MCP 测试流水线改为 l0 / l1 / l2 串行

## 背景

MCP 测试原先只有一次宿主评测：读取沙盒快照后直接生成一份 HTML 报告，无法区分
配置/结构错误、工具注册失败与意图检索失败，前端也不能按阶段查看。

## 行为

- MCP 测试拆为三个阶段，后台严格串行执行，前序失败立即终止：
  - **l0 配置与结构**：`mcp_config.json`（兼容旧沙盒根级 `mcp_server_config.json`）中的
    `command` / `args` / `env`、`app.py` 的 `MCPServer`、`server.py` 的 `mcp.run(...)` 与
    tools 导入、`evals.json` 的 executions。
  - **l1 工具注册与执行**：读取 `evals/outputs/schema_dump.json` 与 `execution_results.json`，
    校验工具注册数量、用例数量一致性与执行通过率。
  - **l2 意图检索**：按 `triggers` 执行 `MCPSearcher.simulate_trigger`；正例未唤醒为 `fail`，
    反例被唤醒为 `warn`（不阻断）。
- 每阶段在 `iteration-N/` 下写 `l0.json` / `l1.json` / `l2.json`。
- `GET /api/evolve/test/report` 对 `mcp` 返回 `stages`（`l0` / `l1` / `l2`），与 skill 一致。
- 前端 MCP 详情页用 l0 / l1 / l2 分段展示报告，切换按钮靠右；报告徽章贴右且不拉伸。

## 验收标准

- [ ] AC-1：l0 对合法配置与源码结构返回 `passed=true`；配置损坏或缺少 `server.py` 返回 `false`。
- [ ] AC-2：l1 在工具注册非空且执行用例全通过时 `passed=true`；存在失败用例时 `false`。
- [ ] AC-3：l2 正例未唤醒为 `fail`、反例被唤醒为 `warn`，告警不阻断。
- [ ] AC-4：流水线任一期前序阶段失败时，后续阶段不产出 JSON。
- [ ] AC-5：`read_eval_report("mcp", ...)` 返回 `stages.l0/l1/l2`。
- [ ] AC-6：报告 meta 单元格有左内边距，徽章右对齐且不占满整行。

## 非目标

- 不改变沙盒内 `scripts/evaluation.py` 的生成逻辑，宿主仍只读快照。
- 不改变 `MCPSearcher` 的检索阈值与 Top K 规则。
- 不迁移历史 `iteration-N/report.html` 产物。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_evolve_eval.py` | AC-1 ~ AC-5 |
| L3 | 静态红线 | 前端脚本语法与插件清单 |

## 风险与回滚

- 旧迭代只有 `report.html`，前端会显示“该阶段没有产出 JSON”；重新运行测试即可。
- 回滚需恢复 `mcp/evaluator.py` 的报告拼装与前端单报告视图。
