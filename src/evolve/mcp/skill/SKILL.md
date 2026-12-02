---
name: purrcat-mcp
description: 开发 PurrCat MCP Server（MCP Python SDK v2 / MCPServer + stdio / 2026-07-28 协议）：工具分层、描述与结构化输出、协议层自测、evals.json 用例、通过宿主机盲测后合并。KernelUpgrade 创建/升级 mcp 时本手册会拷进沙盒根目录的 guide/。
version: 2.1.0
---

# MCP 开发手册

本目录由 `KernelUpgrade(action="create"|"upgrade", type="mcp")` 拷贝到沙盒根目录的 `guide/`，
不参与运行。MCP 服务本体在 `<uuid>/<name>/`。

## 你负责什么

写一个可被宿主以 stdio 拉起的 MCP Server：用 `MCPServer` 声明工具，把外部能力暴露给 Agent。
合并后系统按 `<name>/mcp_config.json` 注册并以子进程启动 `server.py`。

本工厂只要求 **Tools**。Resources、Prompts 等能力不是默认目标，不要为了“更完整”而添加。

## 工具相关基线

- `app.py` 使用 SDK v2 的 `MCPServer`；项目要求 Python 3.11+ 与 `mcp[cli]>=2`。
- 协议 2026-07-28 是无状态的：SDK 已处理 `server/discover`、`resultType`、`_meta`，
  不要手写 `initialize` 握手或协议级会话。
- 本工厂只产出 stdio 服务；上述无状态规则同样适用于 stdio。
- 工具名 1–128 字符，只允许字母、数字、`_`、`-`、`.`，同一服务内唯一。
- 返回值优先用 Pydantic 模型或 `dict`，SDK 会生成 `outputSchema` 与 `structuredContent`；
  只返回 `str` 就没有结构化输出。
- 模型可读的失败抛 `ToolError`，写清「错在哪 + 正确格式 + 示例」。

## 动手顺序（SOP）

1. **读骨架**：`app.py`（`MCPServer` 实例）、`server.py`（入口）、`tools/sample.py`（工具样例）、
   `core/config.py`（stderr 日志）。分层与防循环导入见 `references/architecture.md`。
2. **写工具**：工具函数放 `tools/`，从 `app` 导入 `mcp`；docstring 第一行写清功能，
   `Args:` 解释每个参数；类型注解齐全。在 `server.py` 里 `import tools.xxx` 才会注册。
3. **建环境**：Windows 执行 `powershell -ExecutionPolicy Bypass -File setup.ps1`；
   macOS/Linux 执行 `bash setup.sh`。
4. **写用例**：编辑 `evals/evals.json`（triggers + executions），规则见 `references/testing.md`。
5. **真实链路自测**：禁用 CallMCP（沙盒未合并，宿主感知不到），禁用 Mock；在 `scripts/` 下
   自行写脚本真打接口，报错必须修核心代码，不能靠放宽断言。
6. **生成快照**：`python scripts/evaluation.py`，通过官方 `Client(mcp)` 走 `tools/list` / `tools/call`，
   产出 `evals/outputs/schema_dump.json` 与执行结果。
7. **宿主机盲测**：`KernelUpgrade(action="test", type="mcp", target="<uuid>/<name>")`，
   严格串行 l0 配置与结构 → l1 工具注册与执行用例 → l2 意图检索；任一前序失败即终止。
8. **修配置**：维护 `<name>/mcp_config.json`（含一句话 `description`，字段见 `references/config.md`）。
9. **合并**：`KernelUpgrade(action="merge", type="mcp", target="<uuid>/<name>")` 申请审批。

## 铁律

- 🔴 禁止 `print()` 到 stdout（污染 STDIO 协议会崩溃），统一 `logging.info()`（已配置到 stderr）。
- 🔴 工具函数名勿与 import 的业务函数同名，否则无限递归。
- 🔴 禁止硬编码密钥；用 `os.getenv()` 读取，并在 `mcp_config.json` 的 `env` 中声明。
- 🔴 路径按**宿主机**环境定义，禁止硬编码 `/agent_vm/...`；相对路径 `--directory "."` 优先。
- 🔴 不要修改 `scripts/evaluation.py`（工厂标准产物生成器）；改描述后重跑它刷新快照。
- 🔴 不要把 `MCPServer` 改回 `FastMCP`，也不要降级到 `mcp<2`：旧版不实现 2026-07-28。
- `executions` 用例最好不超过 10 个（逐条执行，过多会拉长测试耗时）。

## 进阶：MCP Apps（交互卡片）

**默认不要实现。** 只有用户明确要求“在聊天里显示可交互卡片/图表/表单/播放器”时，再读
`references/mcp-apps.md`。它属于 MCP 的可选扩展，不是普通工具的替代品；纯文本或结构化结果
能满足需求时，继续用工具返回。

一句话：工具在定义里声明 `_meta.ui.resourceUri` 指向 `ui://` HTML 资源，宿主把该资源放进
iframe 渲染，并通过桥接调用同一 Server 的工具。

## 参考索引

| 要实现 / 要查 | 读 |
| --- | --- |
| app/server/tools/core 分层、工具 docstring 与类型规范 | `references/architecture.md` |
| evals.json 用例、evaluation.py、快照过期、盲测产物 | `references/testing.md` |
| `mcp_config.json`、宿主机路径映射、env 读取范式 | `references/config.md` |
| 交互卡片（进阶，默认不用） | `references/mcp-apps.md` |
| 评测脚本模板（升级老 MCP 时复制） | `templates/evaluation.py` |
| 用例模板（含 `__MCP_NAME__` 占位） | `templates/evals.json` |

## 自检清单

- [ ] `server.py` 导入并运行了 `setup_logging()`，stdout 无调试输出。
- [ ] `app.py` 使用 `MCPServer`，依赖为 `mcp[cli]>=2`，Python ≥3.11。
- [ ] 每个工具都有首行功能描述、`Args:` 与类型注解，且已在 `server.py` 注册。
- [ ] 工具名符合 1–128 字符与允许字符集，且服务内唯一。
- [ ] 模型可读的失败用 `ToolError`；结构化返回已通过 `structuredContent` 验证。
- [ ] 代码读的每个 env 键都在 `mcp_config.json` 的 `env` 中声明，密钥留空由用户补。
- [ ] `mcp_config.json` 已填写 `description`。
- [ ] 配置与代码中没有硬编码 `/agent_vm/...` 路径。
- [ ] `evals/evals.json` 至少 1 正 1 反 trigger；executions 断言已按数据特性选择。
- [ ] `python scripts/evaluation.py` 成功产出 `evals/outputs/schema_dump.json`，脚本中没有 `_tool_manager.`。
- [ ] `mcp_config.json` 的 `mcpServers.<name>` 含 `command` 与字符串数组 `args`，`tools/` 已在 `server.py` 中导入。
- [ ] 没有为了“能力完整”而添加 Resources / Prompts / MCP Apps。
