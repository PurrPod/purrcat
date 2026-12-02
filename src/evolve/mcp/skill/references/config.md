# 配置与宿主机路径

## 运行基线

- MCP Python SDK v2（`mcp[cli]>=2`），需要 Python 3.11+；入口仍是 `server.py`，默认 stdio。
- 协议版本 2026-07-28：无握手、无会话，`server/discover` 由 SDK 实现。
- `scripts/evaluation.py` 通过 `Client(mcp)` 走协议层，不依赖私有 API。

## 路径与宿主机环境 🚨 必读

MCP 合并后将在**宿主机**上运行（宿主机读取 mcp_config.json 并以子进程启动你的 server），
而非当前沙盒！因此配置与代码中的所有相关路径（`--directory`、文件读写路径等）
都必须按**宿主机环境**定义：

- 当前沙盒根目录与宿主机的映射关系：`/agent_vm` → 宿主机 `AGENT_VM_DIR`
- 示例：沙盒内路径 `/agent_vm/mcp_workplace/xxx` 在宿主机上对应
  `<AGENT_VM_DIR>/mcp_workplace/xxx`
- 🔴 严禁在配置或代码中硬编码沙盒路径（`/agent_vm/...`）：合并后在宿主机上运行时路径不存在，
  启动即失败。优先使用相对路径（如 `--directory "."`，系统合并时自动定位到正式目录）；
  确需绝对路径时，必须通过上述映射换算为宿主机真实路径。

## 配置文件（mcp_config.json）🚨 必读

系统已在沙盒根目录为你生成标准配置文件 `mcp_config.json`。
开发完成后你**必须**根据实际情况修改它，合并时系统将**完全依赖该文件**注册你的 MCP！

结构固定为 `{"mcpServers": {"<mcp 名>": {command, args, env, description}}}`（与市场包一致），
系统只读取当前 MCP 名对应的那一项。

0. **描述（description）**：填写这个 MCP 的一句话用途，合并时会原样写入全局
   `~/.purrcat/mcp_config.json`，并显示在设置中心的 MCP 卡片上。它不参与进程启动，
   也不影响配置指纹，修改后不会触发 MCP 重启。

1. **启动命令**：入口文件不是 `server.py`，或通过 `uvx` 等指令启动时，务必修改 `command` 和 `args`
   （`uv run` 的 `--directory` 可写相对路径 `.`，合并时系统会自动定位到正式目录）。
2. **环境变量 (env)**：依赖外部 API Key 或参数时，**必须**在 `env` 字典中显式声明。
   - 示例：`"env": {"OPENAI_API_KEY": "", "CUSTOM_PORT": "8080"}`
   - 敏感密钥的值请留空字符串 `""`，框架合并后用户会在主配置中填写真实密钥。
   - 🔴 代码侧读取范式：合并后 `env` 会注入 MCP 子进程的环境变量，工具代码中必须用
     `os.getenv("OPENAI_API_KEY")` 读取（**不要硬编码密钥**），并处理缺失场景：

     ```python
     key = os.getenv("OPENAI_API_KEY")
     if not key:
         raise ValueError("缺少 OPENAI_API_KEY，请用户在 mcp_config.json 中补填后重试")
     ```

3. 该文件必须是格式合法的 JSON 且**不得重命名**，否则合并将直接报错失败。
