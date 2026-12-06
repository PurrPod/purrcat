# 校验与合并

## 校验脚本（格式 / 功能 / 关键词汇）

沙盒根目录内置自测脚本 `evals/validate.py`，做三重校验：

- **格式**：YAML 可解析；顶层为映射；`name` 与文件名一致；必填字段齐备。
- **关键词汇**：`hooks` 的每个阶段、每个动作都必须属于白名单（旧阶段名 `on_tool_calling` 会 warn 并按新名处理）；
  动作的必填参数齐备；`file_operation.action` 取值合法；`tool_use_check.name` 属于原生工具白名单
  （MCP 工具请走 `CallMCP`）；`@引用` 符号已登记（含 `@MEMO` / `@MEMO3` / `@BUDGET`）。
- **功能**：`loop_end_max_retry` 必须是非负整数；`enable` 只能是 `main` / `worker`（或二者组成的数组）；
  `model` 若填写必须是字符串（是否存在于 `models` 模型清单在派发时校验）；`file_operation` 具备可用的 `path`；
  `command_run.args` 必须是字符串数组；`delay` 与 `interval` 只能二选一。
  顶层 `path`、`expect`、`command_on` 均已移除；前两者会 warn，`command_on` 会作为未知动作报 error。
  `max_count` 写在 `on_loop_end` 之外的阶段会 warn（该位置不生效）。
  **检查类动作**（`tool_use_check`、`keyword_check`、`file_operation` 的 `read`/`exist_check`/`delete`、
  `skill_info`、`mcp_info`）**漏写 `failed_prompt` 会判 warn**——这类检查不通过时不会有任何反馈注入给模型，等于白写。
  `file_operation` 只使用 `failed_prompt`。`command_run` 只执行命令，不参与检查，也不注入提示。
  `on_tools_executed` 的 `tool_use_check` 例外：只配 `successed_prompt`，未命中静默放行；
  在该阶段写 `failed_prompt` / `max_count` 会 warn。

```bash
cd /agent_vm/agentloop_workplace/<uuid>
uv run evals/validate.py
```

结论写入 `evals/outputs/validation.json`。**有 ❌（error）项一律不许提交合并**，⚠️（warn）项按需处理。

## 提交合并

校验全绿后调用 `KernelUpgrade(action="merge", type="agentloop", target="uuid/<name>")` 申请合并审批
（uuid 为沙盒目录名）。批准后系统会：

1. 把 `<name>.yaml` 拷贝到正式目录 `~/.purrcat/paradigms/`；
2. Git 提交版本记录。

合并前系统会**宿主侧重跑同一套校验**（防止篡改脚本），有错直接拒绝——所以务必先自查再申请。
覆盖默认范式 `default.yaml` 时会在合并结果里额外提醒：它对新会话立即生效。
