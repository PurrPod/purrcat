---
name: purrcat-mcp
description: 开发 PurrCat MCP Server（FastMCP + stdio）：分层架构、工具描述规范、真实链路自测、evals.json 用例、通过宿主机盲测后合并。KernelUpgrade 创建/升级 mcp 时本手册会拷进沙盒根目录的 guide/。
version: 1.0.0
---

# MCP 开发手册

本目录由 `KernelUpgrade(action="create"|"upgrade", type="mcp")` 拷贝到沙盒根目录的 `guide/`，
不参与运行。MCP 服务本体在 `<uuid>/<name>/`。

## 你负责什么

写一个可被宿主以 stdio 拉起的 MCP Server：用 FastMCP 声明工具，把外部能力暴露给 Agent。
合并后系统按 `<name>/mcp_config.json` 注册并以子进程启动 `server.py`。

不适用：外部事件注入会话 → Sensor；界面 → UI 插件；多步编排 → Graph。

## 动手顺序（SOP）

1. **读骨架**：`app.py`（全局实例）、`server.py`（入口）、`tools/sample.py`（工具样例）、
   `core/config.py`（stderr 日志）。分层与防循环导入见 `references/architecture.md`。
2. **写工具**：工具函数放 `tools/`，从 `app` 导入 `mcp`；docstring 第一行写清功能，
   `Args:` 解释每个参数；类型注解齐全。在 `server.py` 里 `import tools.xxx` 才会注册。
3. **建环境**：Windows 执行 `powershell -ExecutionPolicy Bypass -File setup.ps1`；
   macOS/Linux 执行 `bash setup.sh`。
4. **写用例**：编辑 `evals/evals.json`（triggers + executions），规则见 `references/testing.md`。
5. **真实链路自测**：禁用 CallMCP（沙盒未合并，宿主感知不到），禁用 Mock；在 `scripts/` 下
   自行写脚本真打接口，报错必须修核心代码，不能靠放宽断言。
6. **生成快照**：`python scripts/evaluation.py`，产出 `evals/outputs/schema_dump.json` 与执行结果。
   每次改代码或工具描述后重跑。脚本模板见 `templates/evaluation.py`。
7. **宿主机盲测**：`KernelUpgrade(action="test", type="mcp", target="<uuid>/<name>")`。
8. **修配置**：按实际情况维护 `<name>/mcp_config.json`（字段见 `references/config.md`）。
9. **合并**：`KernelUpgrade(action="merge", type="mcp", target="<uuid>/<name>")` 申请审批。

## 铁律

- 🔴 禁止 `print()` 到 stdout（污染 STDIO 协议会崩溃），统一 `logging.info()`（已配置到 stderr）。
- 🔴 工具函数名勿与 import 的业务函数同名，否则无限递归。
- 🔴 禁止硬编码密钥；用 `os.getenv()` 读取，并在 `mcp_config.json` 的 `env` 中声明。
- 🔴 路径按**宿主机**环境定义，禁止硬编码 `/agent_vm/...`；相对路径 `--directory "."` 优先。
- 🔴 不要修改 `scripts/evaluation.py`（工厂标准产物生成器）；改描述后重跑它刷新快照。
- `executions` 用例最好不超过 10 个（真实链路并发，过多会拉长盲测耗时）。

## 参考索引

| 要实现 / 要查 | 读 |
| --- | --- |
| app/server/tools/core 分层、工具 docstring 与类型规范 | `references/architecture.md` |
| evals.json 用例、evaluation.py、快照过期、盲测产物 | `references/testing.md` |
| `mcp_config.json`、宿主机路径映射、env 读取范式 | `references/config.md` |
| 评测脚本模板（升级老 MCP 缺脚本时复制） | `templates/evaluation.py` |
| 用例模板（含 `__MCP_NAME__` 占位） | `templates/evals.json` |

## 自检清单

- [ ] `server.py` 导入并运行了 `setup_logging()`，stdout 无调试输出。
- [ ] 每个工具都有首行功能描述、`Args:` 与类型注解，且已在 `server.py` 注册。
- [ ] 工具函数名与 import 的业务函数不重名。
- [ ] 代码读的每个 env 键都在 `mcp_config.json` 的 `env` 中声明，密钥留空由用户补。
- [ ] 配置与代码中没有硬编码 `/agent_vm/...` 路径。
- [ ] `evals/evals.json` 至少 1 正 1 反 trigger；executions 断言（expected_output / not_empty / expect_error）已按数据特性选择。
- [ ] `python scripts/evaluation.py` 成功产出 `evals/outputs/schema_dump.json`。
- [ ] 改代码后已重跑 evaluation.py，再跑 `KernelUpgrade(action="test", type="mcp", ...)`。
