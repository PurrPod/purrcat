# 后端 API：分类与调用时机

插件与宿主同源，`/api/*` 直接 `fetch` 即可，不需要经过 `callAction`。每个端点的必填参数见 `api-params.md`；请求体字段语义已写进 OpenAPI 的 `description`，未列出的端点查 `GET /openapi.json`，不要猜参数。

## 什么时候用 API，什么时候用 callAction

| 要做的事 | 用什么 | 典型 |
| --- | --- | --- |
| 业务数据读写 | `fetch('/api/...')` | 任务、记忆、工具/市场、文件、Graph、AgentLoop、配置、项目、请求、Note、Evolve、系统 |
| 宿主窗口 / 面板 / 浮窗 | `callAction` | `slot.move`、`slot.close`、`slot.hide` |
| 原生对话框 / 文件选择 | `callAction` | `dialog.files`、`dialog.folder`、`dialog.message` |
| 内置浏览器 / 网页拾取 | `callAction` | `browser.*` |
| 设置中心 | `callAction` | `settings.open`、`settings.close` |
| 插件自身配置 / 自带后端 | `callAction` | `config.get/set`、`plugin.rpc` |
| 需要宿主状态协调 | `callAction` | `chat.send`、`chat.sendBatch`、`sessions.*`、`session.*`、`requests.resolve` |
| 文件预览路由 | `callAction` | `preview.openFile`、`preview.openFolder`、`preview.takePendingFile` |
| 读宿主 UI 状态 | `callAction` | `state.get`、`branch.select` |

判断标准：**后端已有的数据与执行能力走 API；需要宿主窗口、原生能力、插件生命周期或共享 UI 状态走 `callAction`。** 纯透传 action（`chat.interrupt`、`projects.list`、`requests.list`、`ref.graphs`）已移除，不要再新增同类包装。

## 调用前确认参数

1. 先查 `api-params.md` 的速查表；`*` 表示必填。
2. 未列出的端点：`GET /openapi.json`，按 `paths[<path>][<method>]` 找 `parameters` 与 `requestBody`；必填字段看 `required`，`$ref` 到 `components.schemas`。
3. 路径参数与关联 ID 不要省略：`/api/chat` 的 `session_id` 必填，任务接口必须带 `task_id`，进化工厂必须带 `workplace_id`。
4. 非 2xx 读取 `{detail}` 并给用户可见提示，不要静默当作成功。

## 网络位置：插件前端 vs 沙盒终端

- **插件代码**运行在宿主 iframe 内，与后端同源：直接 `fetch('/api/...')`，不要写 `localhost`、端口或 `host.docker.internal`。
- **Agent 的 Bash** 在 Docker 沙盒里，`localhost` 是容器自己，访问不到宿主。宿主后端默认只监听 `127.0.0.1`；若需要从沙盒访问，请让用户以 `PURRCAT_API_HOST=0.0.0.0` 重启宿主，沙盒容器已通过 `extra_hosts` 配好 `host.docker.internal`（指向宿主网关）：
  - `http://host.docker.internal:27182/api/...`
  - `http://host.docker.internal:27182/openapi.json`
- 端口默认 27182；若 27182 被占用，宿主会回退到 27183、27184…。以宿主数据目录的 `runtime.json`（默认 `~/.purrcat/runtime.json`，字段 `api_port`）为准；用宿主文件工具读取，或让用户确认。
- `host.docker.internal` 只用于沙盒里的 curl / 测试脚本，不要写进插件代码。

## API 分类

| 模块 | 前缀 | 用途 | 常用端点 |
| --- | --- | --- | --- |
| 会话与对话 | `/api` | 发消息、中断、会话 CRUD / 分支 / 状态 | `POST /api/chat`、`POST /api/chat/batch`、`POST /api/chat/interrupt`、`GET /api/sessions`、`GET /api/sessions/{id}/status` |
| 项目 | `/api/projects` | 会话分类器 | `GET/POST /api/projects`、`PUT/DELETE /api/projects/{id}` |
| 待审批请求 | `/api/requests` | 审批队列 | `GET /api/requests`、`POST /api/requests/{id}/resolve` |
| 任务 | `/api/tasks` | 后台任务生命周期 | `POST /api/tasks/run`、`GET /api/tasks`、`GET /api/tasks/{id}/state`、`GET /api/tasks/{id}/log` |
| Worker | `/api/workers` | 可派发单元（graph 与 `enable: worker` 的 agentloop） | `GET /api/workers` |
| 工具 | `/api/tools` | Skill / MCP / 市场安装与卸载 | `GET /api/tools/skills`、`GET /api/tools/mcp`、`POST /api/tools/market/.../install` |
| 记忆 | `/api/memory` | 事件、画像、梦境、搜索 | `GET /api/memory/search`、`GET /api/memory/events` |
| 文件系统 | `/api/filesystem` | 目录树、读写、预览 | `GET /api/filesystem/roots`、`GET /api/filesystem/list`、`GET /api/filesystem/read` |
| Graph | `/api/graphs` | 图列表 / 详情 / 节点 / 保存 | `GET /api/graphs`、`GET /api/graphs/{name}` |
| 范式（AgentLoop） | `/api/paradigms` | 列表 / 读取 / 保存 / 删除 / 重置 | `GET /api/paradigms`、`GET /api/paradigms/{name}` |
| 配置 | `/api/config` | 模型、传感器、MCP、记忆、文件、挂载、ACP、部署 | `GET /api/config/model`、`GET /api/config/sensor`、`GET /api/config/memory` |
| MCP Apps | `/api/mcp/apps` | 应用 HTML / payload / 调用 | `GET /api/mcp/apps/{id}/payload`、`POST /api/mcp/apps/{id}/call` |
| 进化工厂 | `/api/evolve` | 沙盒、评测、报告 | `GET /api/evolve/list`、`POST /api/evolve/init` |
| 系统 | `/api/system` | 环境状态 | `GET /api/system/env/status` |
| 极简模式 | `/api/webmin` | 插件静态资源与后端 RPC | `GET /api/webmin/plugin/{id}/{path}`、`POST /api/webmin/plugin-rpc/{id}/{handler}` |
| ACP / 终端 | `/acp`、`/api/terminal` | 网关与 WebSocket；插件通常不用 | — |

## 常用写法

派发后台任务：

```js
const res = await fetch('/api/tasks/run', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    task_name: 'weekly-report',
    executor: 'default_worker',   // 或 GET /api/workers 里的 name
    worker_kind: 'worker',        // graph 用 worker-team
    inputs: { prompt: '整理本周事项' },
    plugin_id: 'my-plugin'        // 任务来源记为 ui:my-plugin
  })
});
if (!res.ok) throw new Error((await res.json()).detail || '派发失败');
```

`task_name` 只是显示名，会参与任务目录命名：不要含 `:`、`/`、`\` 等 Windows 非法路径字符。需要按插件筛选任务时用任务列表里的 `source`（`ui:<plugin_id>`），不要把它编码进任务名。

查询、停止与产物：

- `GET /api/tasks/{id}/state`、`GET /api/tasks/{id}/log`、`GET /api/tasks/{id}/elapsed`
- `POST /api/tasks/{id}/stop`、`DELETE /api/tasks/{id}`
- `GET /api/tasks/{id}/artifact`

文件与目录：

- 先 `GET /api/filesystem/roots` 取挂载根，再用 `/list`、`/read`、`/write`、`/stat`。
- 本地路径用 `callAction('dialog.files')` 选择，然后交给 `/api/filesystem/stat` 做沙盒映射。

错误与认证：

- 非 2xx 时读取 `{ detail }` 并给用户可见提示。
- 除 `/acp/*` 需要 `X-PurrCat-Token` 外，本地 API 无鉴权；插件不要携带 token。
