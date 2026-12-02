# SPEC-062：MCP 合并保留 description

## 背景

沙盒 `mcp_config.json` 已允许 Agent 填写 `description`，但 `mcp_request_handle` 合并时只提取
`command` / `args` / `env`，导致描述在写入全局 `~/.purrcat/mcp_config.json` 时丢失，设置页
也无法展示。

## 行为

- 新建沙盒的 `mcp_config.json` 模板包含 `description: ""`，供 Agent 填写一句话用途。
- 合并时保留非空 `description`，与 `command` / `args` / `env` 一起写入全局配置；空值不写入。
- `description` 不进入配置指纹，修改它不会触发 MCP 子进程重启。
- 设置中心的 MCP 卡片在存在描述时展示该文本。
- 合并结果提示会标注“已同步 description”。

## 验收标准

- [ ] AC-1：`_merged_server_config` 保留并 trim 非空 `description`，丢弃未知字段。
- [ ] AC-2：新沙盒的 `mcp_config.json` 模板包含 `description` 键。
- [ ] AC-3：设置中心 MCP 卡片展示非空 `description`。

## 非目标

- 不在设置中心的表单里新增 description 编辑框；仍由 Agent 在沙盒配置中填写。
- 不改变 `command` / `args` / `env` 的现有校验与路径改写。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_evolve_skill_guides.py` | AC-1、AC-2 |
| L3 | 静态红线（TS strict / 构建产物） | AC-3 |

## 风险与回滚

- 旧 MCP 配置没有 `description` 时行为不变，卡片保持原样。
- 若外部工具依赖“全局配置只含三个键”，多余的 `description` 需要被忽略；当前读取方只取
  `command` / `args` / `env` / `url` / `headers`，兼容。
