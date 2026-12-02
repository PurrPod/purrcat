# 架构与工具规范

## 目录分层（防循环导入）

- `app.py`：全局实例，只有一行 `mcp = MCPServer("<name>")`（SDK v2）。
- `server.py`：主入口，导入 app 与所有 tools（合并后系统以它为唯一启动入口）。
- `tools/`：所有 Tool 函数写这里，从 app 导入 mcp 实例
  （⚠️ 工具函数名勿与 import 的业务函数同名，防递归）。
- `core/`：底层数据层/业务逻辑。

## Tool 编写规范

- Docstring 第一行 = 工具功能描述，直接决定意图路由测试能否通过。
- `Args:` 块解释每个参数的含义与格式，帮助大模型正确提取实体。
- 必须有 Type Hint（`str`/`int`/`list[str]`...）；有默认值 = 可选参数。
- 在 `server.py` 中 `import tools.xxx` 才会被 `MCPServer` 扫描注册。
- 工具名 1–128 字符，只允许字母、数字、`_`、`-`、`.`，同一服务内唯一。
- 可选但推荐：`@mcp.tool(title="人类可读标题")`；只读/破坏性等行为用 `annotations` 声明
  （客户端只应把它当提示，不能替代真正的权限控制）。
- 返回值优先用 Pydantic 模型或 `dict`：SDK 会生成 `outputSchema` 与 `structuredContent`，
  同时仍序列化一份文本给模型。只返回 `str` 时没有结构化输出。
- 模型可读的失败（参数不合法、资源不存在）抛 `ToolError`，错误信息写清「错在哪 + 正确格式 + 示例」；
  其他异常会变成 `is_error=True`，但模型只看到通用错误文本。
- 🔴 红线：禁止 `print()` 到 stdout（污染 STDIO 协议会崩溃），统一用 `logging.info()`。

## 协议层（只列工具相关）

- SDK 已实现 `server/discover`、`resultType`、`_meta` 与无状态请求分发，业务代码不要手写握手。
- 2026-07-28 没有 `initialize` 与协议级会话；需要跨调用状态时，用显式句柄作为普通工具参数。
- 本工厂只要求 Tools；Resources / Prompts 不是默认目标，需要时先和用户确认。
- 只有用户明确要求“聊天内交互卡片”时，才参考 `references/mcp-apps.md` 的进阶说明。
