# SPEC-061：MCP 工厂升级到 SDK v2 与 2026-07-28 协议

## 背景

MCP 最新规范为 `2026-07-28`，Python SDK 已进入 v2：`FastMCP` 更名为 `MCPServer`，协议移除
`initialize` 握手与协议级会话，要求 `server/discover`、`resultType`，并要求 Python 3.11+。
当前工厂仍生成 `FastMCP` 骨架、把依赖钉在 `mcp[cli]<2`，自测脚本还通过
`mcp._tool_manager` 直接调用内部函数，既不符合最新规范，也无法在 SDK v2 上运行。

## 行为

- 新建 MCP 沙盒生成 `app.py`：`from mcp.server import MCPServer`，
  `mcp = MCPServer("<name>")`；`server.py` 仍以 stdio 启动。
- `setup.sh` / `setup.ps1` 生成的工程声明 `requires-python = ">=3.11"`、
  `dependencies = ["mcp[cli]>=2"]`，并用 `uv venv --python 3.11` 创建环境。
- `scripts/evaluation.py` 通过官方 `Client(mcp)` 执行 `tools/list` 与 `tools/call`，
  不再访问 `_tool_manager`；快照额外记录 `title`、`outputSchema`、`annotations`。
- 自测判定读取 `is_error` 与 `structured_content`：工具业务错误按 `expect_error` 判定，
  不再依赖 Python 异常。
- 开发手册升级为 v2.0.0：说明无状态协议、`server/discover`、`ToolError`、结构化输出、
  工具命名规则，以及 v1 → v2 的迁移步骤。
- 沙盒镜像基础版本从 Python 3.10 升到 3.11。

## 验收标准

- [ ] AC-1：`mcp_improve_init` 生成的 `app.py` 含 `MCPServer`，不含 `FastMCP`。
- [ ] AC-2：`setup.sh` / `setup.ps1` 含 `requires-python = ">=3.11"` 与 `mcp[cli]>=2`。
- [ ] AC-3：`scripts/evaluation.py` 含 `Client(mcp)`，不含 `_tool_manager.`。
- [ ] AC-4：guide 的 `SKILL.md` 标注协议 `2026-07-28` 与 `MCPServer`，并提供 v1 → v2 迁移章节。
- [ ] AC-5：两个沙盒 Dockerfile 均使用 `python:3.11-slim`。

## 非目标

- 不新增 Streamable HTTP 远程服务能力，仍只产出本地 stdio 服务。
- 不实现 OAuth / 授权、Resources / Prompts 生成器。
- 不自动迁移已合并的正式 MCP；由 Agent 按 guide 的迁移章节处理。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_evolve_skill_guides.py` | AC-1、AC-2、AC-3、AC-4 |
| L3 | 静态红线 | AC-5 |

## 风险与回滚

- 现有 `my_agent_env:latest` 若仍是 Python 3.10，需要重新构建镜像；`uv venv --python 3.11`
  会在缺失时尝试下载，但离线环境仍会失败。
- 已合并的 v1 MCP 不会自动升级；升级沙盒需按 guide 覆盖 `app.py`、`pyproject.toml` 与
  `scripts/evaluation.py`。
