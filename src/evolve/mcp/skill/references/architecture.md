# 架构与工具规范

## 目录分层（防循环导入）

- `app.py`：全局实例，只有一行 `mcp = FastMCP("<name>")`。
- `server.py`：主入口，导入 app 与所有 tools（合并后系统以它为唯一启动入口）。
- `tools/`：所有 Tool 函数写这里，从 app 导入 mcp 实例
  （⚠️ 工具函数名勿与 import 的业务函数同名，防递归）。
- `core/`：底层数据层/业务逻辑。

## Tool 编写规范

- Docstring 第一行 = 工具功能描述，直接决定意图路由测试能否通过。
- `Args:` 块解释每个参数的含义与格式，帮助大模型正确提取实体。
- 必须有 Type Hint（`str`/`int`/`list[str]`...）；有默认值 = 可选参数。
- 在 `server.py` 中 `import tools.xxx` 才会被 FastMCP 扫描注册。
- 🔴 红线：禁止 `print()` 到 stdout（污染 STDIO 协议会崩溃），统一用 `logging.info()`。
- 异常信息必须包含「错在哪 + 正确格式 + 示例」，让大模型能自我修正。
