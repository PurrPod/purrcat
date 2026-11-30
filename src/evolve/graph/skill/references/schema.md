# 目录、顶层字段与节点

## 目录约定

```text
<name>/                       # 沙盒内你的图文件夹
├── graph.json                # 图定义（必需）
└── asset/                    # 静态资源（可选）
```

**文件夹名 = `graph.json` 内的 `name` 字段**，两者必须严格一致（合并校验会拦）。

## graph.json 顶层字段

```json
{
  "version": "2.0",
  "name": "<name>",
  "description": "One-line English description.",
  "core": "openai:deepseek-v4-flash",
  "global_schema": { "prompt": { "type": "string", "required": true, "description": "用户任务描述" } },
  "nodes": [ ... ],
  "edges": [ ... ]
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 必须与文件夹名一致 |
| `description` | 是 | 一句话描述 |
| `version` | 建议 | 规范版本（当前 `"2.0"`）|
| `core` | 否 | 该图执行所用模型，缺省 `openai:deepseek-v4-flash` |
| `global_schema` | 否 | 全局输入变量声明 `{ 变量名: { type, required, description } }`，驱动前端表单与运行时校验 |
| `nodes` | 否 | 节点定义数组 |
| `edges` | 否 | 连边定义数组 |

## 节点对象与端口语义

```json
{ "id": "nd_tpl", "type": "template_renderer", "name": "组装指令", "position": [100, -50],
  "config": { "template": "你好 {{prompt}}" } }
```

| 字段 | 说明 |
| --- | --- |
| `id` | 节点唯一标识（图内不重复），边通过它连线 |
| `type` | 节点类型（见下方白名单）|
| `name` | 节点显示名 |
| `position` | `[x, y]` 画布坐标 |
| `config` | 该节点类型的配置对象；**只有少数节点需要填**，见 4.1 |

- 端口分 **static**（固定）与 **dynamic**（由 `config` 动态生成，如 `task_input.global_vars` 生成输出端口、
  `template_renderer.template` 里的 `{{变量}}` 生成输入端口）。
- **触发端口 `trigger`**：若节点有 `trigger` 输入端口且**未连线**，开局自动执行；**连线**则等上游信号。

## 节点类型白名单

| `type` | 名称 | 主要端口（输入 → 输出）| `config` 需填 |
| --- | --- | --- | --- |
| `task_input` | 全局输入 | — → `dynamic_outputs`（按 global_vars 生成）| `global_vars` |
| `task_output` | 全局输出 | `dynamic_inputs` → — | `target_vars` |
| `string` | 自定义输入 | `trigger` → `text`/`number`/`boolean`/`json` | `value` |
| `template_renderer` | 模板渲染器 | `template`/`dynamic_vars`/`trigger` → `rendered_text` | `template` |
| `message_card_builder` | 消息卡片构建器 | `content`/`trigger` → `message_list`（固定 role=user、type=workflow_input） | — |
| `appender` | 列表追加 | `base_list`/`append_list` → `merged_list` | — |
| `json_builder` | JSON 构建器 | `dynamic_inputs`/`trigger` → `json_string` | `kv_pairs` |
| `json_extractor` | JSON 提取器 | `data` → `dynamic_outputs` | `extract_keys` |
| `env_loader` | 环境变量加载器 | — → `dynamic_outputs` | `exposed_keys` |
| `skill_info` | Skill 知识包 | `trigger` → `skill_kit_string` | `skills_list` |
| `mcp_info` | MCP 知识包 | `trigger` → `mcp_kit_string` | `mcp_servers` |
| `agent_loop` | 智能体循环 | `messages`/`agentloop` → `messages`/`summary` | 范式靠端口，`config` 可留空 |
| `human_intervention` | 人工干预 | `trigger`/`context_data`/`prompt` → `human_reply`/`context_data` | — |
| `file_reader` | 文件读取/预览 | `trigger`/`source` → `content`/`file` | — |
| `file_writer` | 文件落盘 | `trigger`/`content`/`filename` → `file` | — |

> 已废弃类型（`preview`、`if_else_router`、`python_runner` 等）会被校验器判错，必须改用上表类型。

### `config` 只有少数节点需要填

**上表 `config` 需填 列为 `—` 的 6 种节点完全不需要 `config`**（写成 `{}` 或干脆省略即可）：
`message_card_builder`、`appender`、`human_intervention`、`file_reader`、`file_writer`，
外加 `agent_loop`（它唯一的 `config.summary_file` 有默认值 `summary.txt`，可留空）。
它们的行为**全靠输入端口**决定，不要凭空臆造 config 字段。

其余 9 种节点的 `config` 字段如下（下表字段名是固定的，写错名字不会生效）：

| 节点 | `config` 字段 | 类型 | 说明与示例 |
| --- | --- | --- | --- |
| `task_input` | `global_vars` | list | 声明全局输入变量，逐项 `{name, required, description}`，据此生成输出端口与任务表单。示例：`[{"name":"prompt","required":true,"description":"用户任务描述"}]` |
| `task_output` | `target_vars` | list | 声明要输出的目标键，逐项 `{name}`，据此生成动态输入端口 |
| `string` | `value` | textarea | 常量内容正文，节点按内容自动派生 `text`/`number`/`boolean`/`json` 输出端口 |
| `template_renderer` | `template` | textarea | Jinja2 模板正文，正文里的 `{{变量}}` 会派生左侧输入端口；若另有连线接入 `template` 端口，**连线内容优先** |
| `json_builder` | `kv_pairs` | list | 要构建的 JSON 键名，逐项 `{name}`；某键有连线时取连线值，无连线则取此处默认值 |
| `json_extractor` | `extract_keys` | list | 要从输入 JSON 中提取的键名（支持嵌套），逐项 `{name}` |
| `env_loader` | `exposed_keys` | list | 从本工作流 `env.json` 中暴露的键名，逐项 `{name}`；未声明者保持隐藏，避免数据流污染 |
| `skill_info` | `skills_list` | list | 推荐给 Agent 的技能名，逐项 `{name}`；**必须先用 `Search(route="skill")` 查证其真实存在** |
| `mcp_info` | `mcp_servers` | list | 推荐给 Agent 的 MCP 服务器名，逐项 `{name}`；**必须先用 `Search(route="mcp")` 查证其真实存在** |

> **`agent_loop` 用哪个范式，不是靠 `config`**：由它的 `agentloop` **输入端口**决定（常见做法：用 `string` 节点写一个常量接进去）。该端口接受三种形态：
> ① 完整的 AgentLoop YAML 文本；② **范式名**（如 `"video-editing"`，运行时经 `resolve_paradigm_path` 解析到 `~/.purrcat/paradigms/<名>.yaml`）；③ 范式文件的绝对路径。
> 不连线则按**空范式**执行：**完全不响应任何钩子**（不构建系统提示、不注入、不做结束校验），也不会回退默认范式。传范式名是**合法且推荐**的用法。
