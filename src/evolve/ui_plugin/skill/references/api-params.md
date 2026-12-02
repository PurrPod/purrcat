# 后端 API 参数速查

`*` = 必填；路径参数一律必填。未列出的端点或字段，先 `GET /openapi.json` 查 `parameters` / `requestBody`，不要猜。

OpenAPI 的请求体字段已带 `description`，字段语义优先以运行时 `GET /openapi.json` 为准；本表用于快速定位必填项，两者冲突时以 OpenAPI 为准，仍不确定就问用户，不要按字段名硬猜。

## 关键字段含义

| 字段 | 含义 |
| --- | --- |
| `session_id` | 会话 id；`/api/chat` 必填。当前会话从 `state.get` 或 `GET /api/sessions` 取。 |
| `branch_id` | 会话分支，默认 `main`。 |
| `draft` | 未发送的草稿会话；首条消息后转正。 |
| `paradigm` | AgentLoop 名称；空串表示默认范式。 |
| `executor` | 派发单元：graph 名（`worker-team`）或 `enable: worker` 的 agentloop 名（`worker`）；省略时用 `default_worker`。 |
| `worker_kind` | `worker`（单 Agent）或 `worker-team`（多 Agent graph）；同名同时存在于两类时必填。 |
| `inputs` | worker 初始输入；agentloop worker 只接受 `prompt`，graph 按其输入 schema。 |
| `plugin_id` | UI 插件 id；任务 `source` 记为 `ui:<plugin_id>`。 |
| `source` | 任务/消息来源；插件不要伪造，经宿主 action 会自动填。 |
| `type`（evolve） | `skill` / `mcp` / `sensor` / `agentloop` / `graph`，默认 `skill`。 |
| `workplace_id` / `name` | 进化工厂沙盒 id 与产物名；`workplace_id` 由 `GET /api/evolve/list` 返回。 |
| `date`（Note） | `YYYY-MM-DD`，非法日期返回 400。 |
| `q`（memory search） | 检索词；空串返回空。`mode=regex` 时作为正则表达式，`mode=date` 时作为 `YYYY-MM-DD` 或 `YYYY-MM-DD HH:MM`。 |
| `uri` / `mime`（task artifact） | 产物路径与 MIME；`uri` 必填。 |
| `approved` / `ignore` / `feedback` | 审批结论；`approved` 默认 false，`ignore` 表示静默忽略。 |
| `is_approved` / `reject_reason` | 进化工厂采纳/驳回；驳回时写原因。 |

## 会话 / 聊天 / 项目 / 请求

| 方法 | 路径 | 必填参数 / body |
| --- | --- | --- |
| GET | `/api/sessions` | — |
| POST | `/api/sessions/new` | `{alias?, draft?, paradigm?, project_id?}` |
| GET | `/api/sessions/{session_id}` | `session_id*`；`?branch_id` |
| PUT | `/api/sessions/{session_id}/rename` | `session_id*`；`{alias*}` |
| DELETE | `/api/sessions/{session_id}` | `session_id*` |
| POST | `/api/sessions/{session_id}/checkout` | `session_id*` |
| GET | `/api/sessions/{session_id}/status` | `session_id*` |
| GET | `/api/sessions/{session_id}/branches` | `session_id*` |
| POST | `/api/sessions/{session_id}/branch` | `session_id*`；`{alias?}` |
| DELETE | `/api/sessions/{session_id}/branches/{branch_id}` | `session_id*`、`branch_id*` |
| GET | `/api/sessions/{session_id}/paradigm` | `session_id*` |
| POST | `/api/sessions/{session_id}/paradigm` | `session_id*`；`{paradigm?}` |
| POST | `/api/chat` | `{message*, session_id*, source?}` |
| POST | `/api/chat/batch` | `{events*, session_id?, source?}` |
| POST | `/api/chat/interrupt` | — |
| POST | `/api/chat/compress-memory` | — |
| GET | `/api/agent/token` | `?session_id` |
| GET | `/api/projects` | — |
| POST | `/api/projects` | `{name*}` |
| PUT | `/api/projects/{project_id}` | `project_id*`；`{name?}` |
| DELETE | `/api/projects/{project_id}` | `project_id*`；`?delete_sessions` |
| GET | `/api/requests` | — |
| GET | `/api/requests/resolved` | — |
| POST | `/api/requests/{req_id}/resolve` | `req_id*`；`{approved?, feedback?, ignore?}`（`approved` 默认 false） |
| DELETE | `/api/requests/{req_id}` | `req_id*` |

## 任务 / Worker

| 方法 | 路径 | 必填参数 / body |
| --- | --- | --- |
| GET | `/api/tasks` | — |
| POST | `/api/tasks/run` | `{task_name*, executor?, worker_kind?, inputs?, plugin_id?}` |
| GET | `/api/tasks/{task_id}/state` | `task_id*` |
| GET | `/api/tasks/{task_id}/log` | `task_id*` |
| GET | `/api/tasks/{task_id}/token` | `task_id*` |
| GET | `/api/tasks/{task_id}/elapsed` | `task_id*` |
| GET | `/api/tasks/{task_id}/artifact` | `task_id*`；`?uri*`、`?mime` |
| POST | `/api/tasks/{task_id}/stop` | `task_id*` |
| DELETE | `/api/tasks/{task_id}` | `task_id*` |
| POST | `/api/tasks/{task_id}/submit` | `task_id*`；`{content*, node_id*}` |
| POST | `/api/tasks/{task_id}/push` | `task_id*`；`{message*, node_id?}` |
| POST | `/api/tasks/{task_id}/nodes/{node_id}/approve` | `task_id*`、`node_id*` |
| POST | `/api/tasks/{task_id}/nodes/{node_id}/reset` | `task_id*`、`node_id*` |
| GET | `/api/workers` | — |

## 工具 / 市场

| 方法 | 路径 | 必填参数 / body |
| --- | --- | --- |
| GET | `/api/tools/skills` | — |
| POST | `/api/tools/skills/install` | `{url*}` |
| POST | `/api/tools/skills/install-batch` | `{urls*}` |
| POST | `/api/tools/skills/uninstall` | `{name*}` |
| POST | `/api/tools/skills/refresh` | — |
| GET | `/api/tools/mcp` | — |
| GET | `/api/tools/mcp/list` | — |
| POST | `/api/tools/mcp/install` | `{config_json*, repo?}` |
| POST | `/api/tools/mcp/uninstall` | `{name*}` |
| POST | `/api/tools/mcp/refresh` | — |
| GET | `/api/tools/market/{kind}` | `kind` = `sensors` / `graphs` / `agentloops` / `ui-plugins` |
| GET | `/api/tools/market/{kind}/installed` | 同上 |
| POST | `/api/tools/market/{kind}/install` | `{name*}`；sensors 用 `{sensor*}` |
| POST | `/api/tools/market/{kind}/uninstall` | `{name*}` |

## 记忆

| 方法 | 路径 | 必填参数 / body |
| --- | --- | --- |
| GET | `/api/memory/search` | `?q`（实际检索应传，空串返回空）、`?mode`（hybrid / semantic / bm25 / regex / date，默认 hybrid） |
| GET | `/api/memory/events` | `?offset`、`?limit` |
| GET | `/api/memory/profiles` | `?offset`、`?limit` |
| PUT | `/api/memory/events/{event_id}` | `event_id*`；`{...}` |
| DELETE | `/api/memory/events/{event_id}` | `event_id*` |
| PUT | `/api/memory/profiles/{profile_id}` | `profile_id*`；`{...}` |
| GET | `/api/memory/dreaming` | — |
| PUT | `/api/memory/dreaming` | `{...}` |
| POST | `/api/memory/dreaming/run` | — |
| POST | `/api/memory/dreaming/cancel` | — |
| GET | `/api/memory/experiences` | — |
| DELETE | `/api/memory/experiences/{exp_id}` | `exp_id*` |
| GET | `/api/memory/graph` | — |
| DELETE | `/api/memory/graph/relation` | `?source_node_id*`、`?target_node_id*` |
| GET | `/api/memory/markdown` | — |
| PUT | `/api/memory/markdown` | `{...}` |

## 文件系统

| 方法 | 路径 | 必填参数 / body |
| --- | --- | --- |
| GET | `/api/filesystem/roots` | — |
| GET | `/api/filesystem/list` | `?path*`、`?include_hidden` |
| GET | `/api/filesystem/read` | `?path*` |
| GET | `/api/filesystem/stat` | `?path*` |
| POST | `/api/filesystem/write` | `{path*, content*}` |
| GET | `/api/filesystem/preview` | `?path*` |
| GET | `/api/filesystem/resolve` | `?path*` |
| GET | `/api/filesystem/diffs` | — |
| GET | `/api/filesystem/backups` | — |
| GET | `/api/filesystem/history_list` | — |
| POST | `/api/filesystem/undo` | `{path*, backup_id*}` |
| POST | `/api/filesystem/ack` | `{path*, backup_id*}` |
| POST | `/api/filesystem/ack_all` | — |
| GET | `/api/filesystem/document` | `?path*` |
| GET | `/api/filesystem/office-pdf` | `?path*` |

## Graph / AgentLoop（范式）

| 方法 | 路径 | 必填参数 / body |
| --- | --- | --- |
| GET | `/api/graphs` | — |
| GET | `/api/graphs/nodes` | — |
| GET | `/api/graphs/{name}` | `name*` |
| GET | `/api/graphs/{name}/schema` | `name*` |
| POST | `/api/graphs/{name}` | `name*`；body 为 graph.json 内容 |
| GET | `/api/paradigms` | — |
| GET | `/api/paradigms/{name}` | `name*` |
| POST | `/api/paradigms/{name}` | `name*`；body 为 paradigm 内容 |
| DELETE | `/api/paradigms/{name}` | `name*` |
| POST | `/api/paradigms/reset` | — |

## 配置

设置页优先用 `callAction('settings.open')`；直接读写时用下表，完整字段以 OpenAPI 为准。

| 方法 | 路径 | 必填参数 / body |
| --- | --- | --- |
| GET / PUT | `/api/config/model` | PUT body 为模型配置对象 |
| GET / PUT | `/api/config/sensor` | PUT body 为传感器配置对象 |
| GET / PUT | `/api/config/file` | PUT body 为文件配置对象 |
| GET / POST | `/api/config/mounts` | POST body 为挂载配置对象 |
| POST | `/api/config/mounts/apply` | — |
| PUT / DELETE | `/api/config/mounts/{name}` | `name*` |
| GET / PUT | `/api/config/mcp` | PUT body 为 MCP 配置对象 |
| GET | `/api/config/mcp/tools` | — |
| POST | `/api/config/mcp/reload` | — |
| GET / PUT | `/api/config/memory` | PUT body 为记忆配置对象 |
| GET | `/api/config/memory/stats`、`/health` | — |
| POST | `/api/config/memory/migrate`、`/cleanup`、`/reconcile`、`/reindex` | — |
| GET | `/api/config/memory/embedding` | — |
| POST | `/api/config/memory/embedding/update` | — |
| GET / PUT | `/api/config/acp` | PUT body 为 ACP 配置对象 |
| POST | `/api/config/acp/redeploy`、`/reset-token` | — |
| GET | `/api/config/deploy` | — |
| POST | `/api/config/deploy/{item}` | `item*` |
| GET | `/api/config/deploy/disk` | — |
| POST | `/api/config/deploy/disk/compact`、`/prune`、`/rebuild`、`/flatten` | — |
| GET / PUT | `/api/config/sandbox-registry` | PUT body 为注册表配置对象 |
| GET / PUT | `/api/config/markdown/{filename}` | `filename*` |
| GET | `/api/config/setup-status` | — |
| POST | `/api/config/setup-data-root`、`/change-data-root` | body 配置对象 |
| GET | `/api/config/meta` | — |

## Note / MCP Apps

| 方法 | 路径 | 必填参数 / body |
| --- | --- | --- |
| GET | `/api/mcp/apps/{app_id}/html` | `app_id*` |
| GET | `/api/mcp/apps/{app_id}/payload` | `app_id*` |
| POST | `/api/mcp/apps/{app_id}/call` | `app_id*`；`{tool*, arguments?}` |

## 进化工厂

| 方法 | 路径 | 必填参数 / body |
| --- | --- | --- |
| GET | `/api/evolve/list` | `?type` |
| POST | `/api/evolve/init` | `{name*, is_upgrade*, goal?, type?, session_id?, trace?}` |
| GET | `/api/evolve/file` | `?workplace_id*`、`?name*`、`?type`、`?filename` |
| PUT | `/api/evolve/file` | `?workplace_id*`、`?name*`、`?filename*`、`?type`；`{content*}` |
| GET / POST | `/api/evolve/paradigm` | `?workplace_id*`、`?name*`；POST `{data*}` |
| POST | `/api/evolve/test/run` | `{workplace_id*, name*, type?, session_id?}` |
| GET | `/api/evolve/test/iterations` | `?workplace_id*`、`?type` |
| GET | `/api/evolve/test/report` | `?workplace_id*`、`?name*`、`?type`、`?iteration` |
| GET | `/api/evolve/test/benchmark` | `?workplace_id*`、`?type`、`?iteration` |
| GET | `/api/evolve/diff` | `?workplace_id*`、`?name*`、`?type` |
| POST | `/api/evolve/handle` | `{workplace_id*, name*, is_approved*, type?, reject_reason?}` |
| POST | `/api/evolve/rollback` | `{name*, type?}` |
| POST | `/api/evolve/reveal` | `{workplace_id*, type?}` |
| DELETE | `/api/evolve/workplace/{workplace_id}` | `workplace_id*`；`?type` |

## Webmin / 系统

| 方法 | 路径 | 必填参数 / body |
| --- | --- | --- |
| GET | `/api/webmin/manifest` | — |
| POST | `/api/webmin/plugin-rpc/{plugin_id}/{handler}` | `plugin_id*`、`handler*`；`{payload?, timeout?}` |
| GET | `/api/webmin/plugin/{plugin_id}/{path}` | `plugin_id*`、`path*` |
| POST | `/api/webmin/plugin/{plugin_id}/delete` | `plugin_id*` |
| GET | `/api/workers` | — |
| GET | `/api/system/env/status` | — |
| POST | `/api/system/agent/upload` | `multipart/form-data`，文件名由 `filename` 指定 |
| GET | `/api/system/agent/stats` | — |
| GET | `/api/health` | — |

未列出的端点（ACP、终端 WebSocket、部署细节等）先查 `GET /openapi.json` 的 `paths[<path>][<method>]`，按 `required` 取必填项；不要凭记忆拼参数。
