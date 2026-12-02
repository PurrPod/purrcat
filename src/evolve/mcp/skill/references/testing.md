# 测试与验收

## 真实可用性测试

- 禁用 CallMCP（沙盒未合并，宿主机感知不到）；禁用 Mock 数据，必须真实链路可用。
- 在 `scripts/` 下自行编写测试脚本验证逻辑；发现报错严禁放弃，必须修复核心代码使其健壮。
- 🔴 严禁修改 `scripts/evaluation.py`（工厂标准产物生成器，破坏后
  `KernelUpgrade(action="test", type="mcp")` 永远无法通过）。
- 🔴 **每次改动代码或工具描述后**，建议重新执行 `python scripts/evaluation.py` 刷新快照，
  避免报告用旧描述渲染。宿主机只读快照、**不会自动重跑**；若 schema_dump 比源码旧，
  `KernelUpgrade(action="test", type="mcp")` 会在返回中给出「快照可能已过期」提醒
  （不拦截，可自行判断是否忽略）。

## evaluation.py 怎么测

脚本通过 SDK 的 `Client(mcp)` 在进程内走协议层：

1. `tools/list` 获取工具定义，写入 `evals/outputs/schema_dump.json`
   （`name` / `title` / `description` / `inputSchema` / `outputSchema` / `annotations`）。
2. `tools/call` 逐条执行 `executions`，读取 `content`、`structuredContent` 与 `is_error`。
3. 判定结果写入 `evals/outputs/execution_results.json`，每条带 `verdict`。

这样既不依赖 `_tool_manager` 私有 API，也能覆盖协议结果；如果老项目脚本还在用
`_tool_manager`，直接用 `guide/templates/evaluation.py` 覆盖。

工具抛 `ToolError` 时，客户端拿到的不是异常，而是 `is_error=True` 的普通结果；
`expect_error` 用例据此判定，不要用 `try/except` 去捕获工具业务错误。

## 测试用例（evals/evals.json）

- `triggers`：建议 5-10 个正反例（至少 1 正 1 反，模板已给 2 个示例），检验 description 的
  语义竞争力；反例 `expected_tool` 设为 `null`。
  - **正例未唤醒 = error**：必须修工具描述或命名，不能放宽断言。
  - **反例被唤醒 = warning**：只记录告警，不阻断合并；但连续多次告警应回头收敛描述。
- `executions`：**最好不要超过 10 个用例，工具过多的话可以适当增加**（宿主按快照逐条执行，
  过多会显著拉长测试耗时）。覆盖所有边界场景的入参，检验 inputSchema 健壮性。
  每个执行用例按实际数据特性选一档断言：
  - **稳定不变量**（标记/字段名/错误信息/布尔）→ `expected_output`：校验返回值包含该子串。
  - **易变实时数据**（价格/排名/数量等会漂移）→ `not_empty: true`：只断言「返回非空」，
    不对具体值下判断，避免值漂移误红。
  - **预期报错**（参数校验、越界）→ `"expect_error": true`：工具必须返回 `is_error=True` 才 PASS，
    否则负例会误判为失败；可用 `error_contains` 再校验错误文本。
  - 三种都不写 = 只证明「没报错」，证明不了结果，属于弱覆盖。

模板见 `templates/evals.json`（含 `__MCP_NAME__` 占位，复制后替换）。

## 盲测产物

`KernelUpgrade(action="test", type="mcp", target="<uuid>/<name>")` 会在后台严格串行执行：

1. **l0 配置与结构**：`mcp_config.json` 的 `mcpServers.<name>` 格式，`app.py` 的 `MCPServer`、
   `server.py` 的 `mcp.run(...)` 与 tools 导入，`evals.json` 的 executions 用例。
2. **l1 工具注册与执行**：读取 `evals/outputs/schema_dump.json` 与 `execution_results.json`，
   校验工具是否成功注册、执行用例是否全部通过。
3. **l2 意图检索**：按 `triggers` 做语义竞争与唤醒测试。

任一前序阶段失败立即终止。产物落在 `<name>/iteration-N/`，每个阶段一个 JSON
（`l0.json` / `l1.json` / `l2.json`），失败时后续阶段不再产出。
测试完成后系统会主动推送结果，等待通知即可。
