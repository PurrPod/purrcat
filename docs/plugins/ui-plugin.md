# UI Plugin 开发指南（极简模式界面插件）

> 落地目录：`~/.purrcat/webmin-plugins/<id>/` ｜ 市场仓库：`PurrPod/ui-plugins` ｜ 宿主：`ui/web-minimal`（`/minimal`）｜ 相关接口：[../api/webmin.md](../api/webmin.md)
>
> Agent 侧执行手册：`KernelUpgrade(action="create"|"upgrade", type="ui-plugin")` 会把开发手册整体拷到
> 插件目录的 `guide/`（`SKILL.md` + 按模块拆分的 `references/` 契约 + `templates/` 骨架）；本文仍是权威参考。

UI Plugin 以 **iframe** 入驻极简模式（`web-minimal`）宿主的 `slot.area` 区域，通过 **postMessage 的 `callAction` 动作总线**与纯静态宿主通信。业务数据读写直接调用同源 `/api/*`；`callAction` 只用于宿主能力与宿主状态协调，见 5.3 前的边界说明。

---

## 1. 插件目录结构

```text
ui-plugins/<id>/               # 市场仓库中的单元
├── plugin.json                # 清单（必需）
├── index.html                 # entry 入口页面（必需）
└── ...                        # 样式/脚本/图片等相对引用资源（可选）
```

**文件夹名 = `plugin.json` 的 `id` = 插件标识**，三者必须一致。

---

## 2. `plugin.json` 字段清单

```json
{
  "id": "doodle-chat",
  "name": "涂鸦聊天",
  "description": "English one-liner.",
  "icon": "🖍️",
  "slot": { "area": "panel" },
  "entry": "index.html",
  "root": "user",
  "builtin": false,
  "dependency": [],
  "configSchema": [
    { "key": "color", "type": "select", "label": "主题色",
      "options": [{ "value": "warm", "label": "暖" }, { "value": "cool", "label": "冷" }],
      "default": "warm" }
  ],
  "backend": { "command": "node", "args": ["server/server.js"] }
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 插件标识，与文件夹名一致 |
| `name` | 是 | 展示名 |
| `description` | 否 | 一句话描述 |
| `icon` | 否 | 宿主图标栏/设置面板显示的图标（emoji、内置图标名或内联 SVG）；未知图标名、非法 SVG 或图片路径会回退默认插件图标 |
| `slot` | 是 | 入驻区域，见第 3 节。旧写法 `slotDef: { "type": "panel", "area": "panel" }` 亦可，`slot` 直接写区域对象即为新版 |
| `entry` | 否 | 入口 html（默认 `index.html`）|
| `root` | 否 | 来源标记：`user` / `sandbox` / `builtin`（同 id 冲突时优先级 **用户 > 沙盒 > 内置**）|
| `builtin` | 否 | 是否随宿主内置（内置插件不受用户删除影响）|
| `dependency` | 否 | 依赖数组，见 [README.md](README.md#依赖机制dependency) |
| `requires` | 否 | 宿主共享运行时依赖（前端库），见第 3.1 节 |
| `openUrl` / `filePreview` | 否 | 能力声明：`openUrl` 接收网页链接路由；`filePreview` 接收本地文件打开路由（只打开右侧预览，不改动左侧目录树；`.html/.htm` 走内置浏览器） |
| `configSchema` | 否 | 声明式配置表单，见第 4 节 |
| `backend` | 否 | 后端启动声明：`{ "command": "node", "args": ["server/server.js"], "cwd": "server" }`，可选 `startup_timeout`；Python 插件可用 `uv run` 自带依赖，见第 7 节。旧写法 `{ "kind": "npm" }` 仍兼容（回退到 `server/server.js`）|

## 3. `slot.area` 区域清单（专有词汇表 · 区域）

`area` 是插件声明的唯一入驻维度；**行为（单例 / 容器抽屉 / 浮窗）由宿主按区域内置**。

| `area` | 名称 | 宿主内置行为 | 窗口类型 |
| --- | --- | --- | --- |
| `rail` | 左侧白条 | 白条图标栏本身（含两态：仅图标 / 图标+文字）| 固定 |
| `sidebar` | 会话列表 | 同区域**单例**（同时只能有一个）| 固定 |
| `session` | 会话 | 同区域**单例** | 固定 |
| `background` | 背景 | 同区域**单例**（如网状斑点背景）| 固定 |
| `panel-container` | 面板容器 | 全局唯一容器，右上角抽屉切换视图；可用 `callAction` 的 `slot.move` 等控制 | 面板 |
| `panel` | 面板 | 与聊天区并排的栏目（内容插件）| 面板 |
| `pet` | 浮窗类 | **多实例**，可拖拽 / 缩放 / 隐藏 | 浮窗 |
| `popup` | 模态弹窗 | 居中模态弹窗 | 模态 |

> 宿主在 `UI_GROUPS` 中声明各区域行为；`slot` 只声明“入驻哪个区域”，**不要试图在插件里自行声明窗口类型**。

## 3.1 共享运行时（`requires`）

宿主随包提供一组常用前端库，按**版本目录**发布，路径不可变：

```json
"requires": [
  { "name": "marked", "range": "^12" },
  { "name": "katex", "range": "^0.16" },
  { "name": "highlight", "range": "^11" }
]
```

- 这些库在主程序 `package.json` 里声明为 `devDependencies`；`npm install` 的 `postinstall` 会执行 `scripts/sync-vendor.mjs`，从 `node_modules` 生成到 `ui/web-minimal/shared/<name>/<version>/`。生成目录**不进入版本库**（已加入 `.gitignore`）。
- 通过 `/minimal/shared/<name>/<version>/...` 引用（例如 `/minimal/shared/marked/12.0.2/marked.min.js`）；升级时改依赖版本并重新 `npm install` 即可，路径随版本变化。
- 当前清单见 `ui/web-minimal/shared/manifest.json`；`GET /api/webmin/manifest` 的 `shared` 字段会返回解析后的 `{ version, base }`。
- 内置插件可以引用这些资源；外部插件同样可用，但应把它当作稳定公共接口（版本目录不会原地替换）。
- 若 `shared/` 被删除，`purrcat desktop start` / `update` 会检测并自动重建；手动可用 `npm run sync:vendor`。
- `requires` 只做声明与校验，不触发下载；缺失的库会在清单响应里标记 `ok: false`。

---

## 4. `configSchema` 配置表单

宿主据此渲染配置面板并调用 `configApply` 下发。`type` 取值：`text`（默认，单行文本）、`switch`（开关）、`number`（数字）、`select`（下拉，需 `options[]`）、`range`（滑块，配 `min` / `max` / `step`）、`wallpapers`（壁纸选择）、`plugin-multi`（插件多选，值为插件 id 数组，由插件自行消费，如侧栏快捷栏）。每个字段含 `key` / `type` / `label` / `default`。

插件侧读取方式：监听宿主下发的 `configApply`（见下节事件），或主动 `callAction('config.get', { plugin_id })`。

---

## 5. `callAction` 动作总线协议（核心）

### 5.1 插件 → 宿主

```js
window.parent.postMessage({ type: 'callAction', id: 'req-1', actionId: 'config.get', payload: { plugin_id: 'doodle-chat' } }, '*');
```

- `type` 固定 `'callAction'`；`id` 为本次调用唯一标识（用于匹配响应）。

### 5.2 宿主 → 插件

| 消息 | 结构 | 说明 |
| --- | --- | --- |
| 调用结果 | `{ type: 'callActionResult', id, ok, data \| error }` | 对 `callAction` 的应答，按 `id` 匹配；`ok` 为布尔，成功取 `data`，失败取 `error` |
| 配置下发 | `{ type: 'configApply', config }` | 宿主合并后的插件配置，配置变更时推送 |
| 事件广播 | `{ type: 'event', event, data }` | 宿主主动广播，见 5.4 |

> 应答信封固定为 `{ type: 'callActionResult', id, ok, data | error }`：
> `ok: true` → 结果在 `data`（各 action 见 5.3）；`ok: false` → 失败原因在 `error`（字符串，务必据此做降级提示）；
> 未列出的 `actionId` 不会报错，但 `data` 为 `null`。

**纯数据读写直接调用同源 `/api/*`，不要新增透传 action**。`callAction` 只用于宿主能力（窗口/面板、原生对话框、内置浏览器、设置中心、插件生命周期、预览路由）和需要协调宿主状态的操作（会话切换、草稿、忙碌判断、事件广播）。业务数据、任务、记忆、工具市场等直接 `fetch('/api/...')`，模块分类见 [../api/README.md](../api/README.md)。

注意运行位置：插件代码在宿主 iframe 内，直接使用相对 `/api/*`；Agent 在 Docker 沙盒里用 Bash 测试时，`localhost` 是容器自己，应使用 `http://host.docker.internal:<api_port>`，端口默认 27182，回退时读宿主数据目录的 `runtime.json`（默认 `~/.purrcat/runtime.json`）的 `api_port`。宿主后端默认只监听 `127.0.0.1`，需要沙盒访问时请以 `PURRCAT_API_HOST=0.0.0.0` 启动宿主。

以下 action 已移除，继续调用会得到 `null`：

| 已移除 | 替代 |
| --- | --- |
| `chat.interrupt` | `POST /api/chat/interrupt` |
| `projects.list` | `GET /api/projects` |
| `requests.list` | `GET /api/requests` |
| `ref.graphs` | `GET /api/graphs` |

### 5.3 `actionId` 契约（payload → data）

**会话 / 对话**

| actionId | payload | data（返回） |
| --- | --- | --- |
| `state.get` | 无 | 宿主群状态副本 `{activeSessionId, sessions, draft, draftParadigm, activeBranchId, ...}`（其中 `plugins` 为 `undefined`） |
| `chat.send` | `{session_id?, message}` | 后端 `/api/chat` 的 JSON body（含 `processed_message`）；草稿会话的首条消息会触发后端构建系统提示词，并把消息截断为前 10 个字作为会话名 |
| `chat.sendBatch` | `{session_id?, events: [...]}` | 后端 `/api/chat/batch` 的 JSON body（含 `processed_events`）；草稿会话按批次里的首条用户文本命名 |
| `chat.traceToSkill` | `{session_id?, name, goal, is_upgrade?}` | `{status:"ok"}`（`name` / `goal` 为空会抛错） |

> 插件发起的 `chat.send` / `chat.sendBatch` 会由宿主自动附加 `source: "ui:<plugin_id>"`（取自调用方 iframe，插件无需也不能自报）。
> 事件仍以 `type:"user"` 落库（输入钩子照常触发），聊天里会显示 `ui:<plugin_id>` 来源标记；任务派发同样记录该前缀。
> 派发任务的 `task_name` 只是显示名，会参与任务目录命名，不能含 `:`、`/`、`\` 等 Windows 非法路径字符；需要筛选本插件派发的任务时用任务列表返回的 `source`（`ui:<plugin_id>`），不要拼进 `task_name`。

| `sessions.list` | 无 | 会话数组（含 `project_id` 与 `draft`；`project_id` 空串表示未分类，`draft:true` 表示未发送的草稿） |
| `sessions.new` | `{project_id?}` | `{status:"ok", draft:true, session_id}`；立即落盘真实会话并进入草稿态，系统提示词延迟到首条消息构建；已在草稿态时停留在当前草稿；Agent 忙碌时 `{status:"busy"}`（不新建）。`project_id` 非空表示在该项目内新建，后端会注入该项目文档库的位置与 git 交接约定 |
| `session.switch` | `{session_id}` | `{status:"ok"}`；忙碌且切到别的会话时 `{status:"busy"}`。切走未发送的空草稿会先检出目标再删除草稿 |
| `session.rename` | `{session_id, alias}` | `{status:"ok", alias}` |
| `session.delete` | `{session_id}` | `{status:"ok"}` |
| `session.branch` | `{session_id?, alias?}` | 后端返回的会话对象（含 `id`）；忙碌时 `{status:"busy"}` |
| `projects.create` | `{name}` | 后端创建的项目对象 |
| `projects.update` | `{project_id, name?}` | 后端返回的项目对象 |
| `projects.delete` | `{project_id, delete_sessions?}` | `{status:"ok", deleted_sessions}` |
| `session.setDraftParadigm` | `{paradigm}` | `{status:"ok", paradigm}`；非草稿态 `{status:"noop"}`。草稿已是真实会话，会同步写入其后端绑定 |
| `branch.select` | `{branch_id?}`（默认 `main`） | `{status:"ok"}` |
| `requests.resolve` | `{request_id, approved, feedback?, ignore?, duration?}` | 后端请求 JSON |

**配置 / 设置**

| actionId | payload | data（返回） |
| --- | --- | --- |
| `config.get` | `{plugin_id}` | 该插件配置对象（无则 `{}`） |
| `config.set` | `{plugin_id, config}` | 合并后的配置对象 |
| `settings.meta` | 无 | `{plugins, config}` |
| `settings.open` / `settings.close` | `settings.open`: `{tab?}`（`plugins`/`model`/`sensor`/`file`/`mcp`/`soul`/`acp`/`deploy`，缺省沿用上次标签页） | `{status:"ok"}` |

**文件 / 数据**

| actionId | payload | data（返回） |
| --- | --- | --- |
| `dialog.files` | 无 | **绝对路径字符串数组**；取消 → `[]`（Electron 外调用抛错） |
| `dialog.folder` | 无 | 同上（文件夹的绝对路径数组） |
| `dialog.resolveFiles` | `{files: [File]}`（`<input type=file>` 选好的 File） | `{paths: [...]}` |
| `dialog.pickWallpaper` | 无 | 上传后的后端 JSON；取消 → `null` |
| `dialog.message` | `{title, description?, options?: [{id, label, kind?}], dismissible?}` | `{option: string \| null}`：应用级弹窗，返回用户选中的 `id`；取消/关闭 → `null` |

**容器（float 插件用；宿主只操作调用方自己的实例）**

| actionId | payload | data（返回） |
| --- | --- | --- |
| `slot.move` | `{dx?, dy?}` | `{status:"ok"}` |
| `slot.close` | 无 | `{status:"ok"}`（隐藏调用方浮窗） |
| `slot.hide` | 无 | `{status:"ok"}`（「关闭并记住」，白条可再启用） |

**插件自身**

| actionId | payload | data（返回） |
| --- | --- | --- |
| `plugin.delete` | `{plugin_id}` | `{status:"ok"}` |
| `plugin.activate` | `{plugin_id}` | `{status:"ok"}`；面板插件打开 / 聚焦对应标签页，固定槽插件切为其活动实例 |
| `plugin.rpc` | `{plugin_id, handler, payload?, timeout?}` | **handler 的 `result` 本身**（不是 `{result}` 包装） |

**内置浏览器（原生视图，仅 Electron 主窗口可用）**

| actionId | payload | data（返回） |
| --- | --- | --- |
| `browser.available` | 无 | `{available: boolean}` |
| `browser.newTab` | `{url}` | `{tabId}` |
| `browser.closeTab` | `{tabId, nextTabId?}` | `{status:"ok"}` |
| `browser.switchTab` | `{tabId}` | `{status:"ok"}` |
| `browser.navigate` | `{tabId, url}` | `{status:"ok"}` |
| `browser.reload` / `browser.goBack` / `browser.goForward` | `{tabId}` | `{status:"ok"}` |
| `browser.bounds` | `{x, y, w, h, abs?}`（`abs=1` 时 x/y 为宿主窗口绝对坐标，否则相对插件 iframe） | `{status:"ok"}`；被窗口条滚出内容区时按剩余可见宽度截断显示（左缘不越过白条），完全不可见或无法换算来源时隐藏并返回 `{status:"hidden"}` |
| `browser.hide` | 无 | `{status:"ok"}` |
| `browser.closeAll` | 无 | `{status:"ok"}`（关闭全部标签；插件 iframe 卸载时宿主会自动调用） |
| `browser.pickStart` | `{tabId}` | `{imageDataUrl, width, height, viewportCssWidth, viewportCssHeight}` |
| `browser.pickEnd` | `{tabId}` | `{status:"ok"}` |
| `browser.locate` | `{tabId, x, y}` | 元素定位结果；不可用 → `null` |
| `browser.pickElement` | `{tabId, x, y}` | 元素语义信息（`outerHTML` / `innerText` / `attributes` / `cssSelector` / `rect`）；不可用 → `null` |
| `browser.openExternal` | `{url}` | `{status:"ok"}`（系统浏览器打开） |
| `browser.openUrl` | `{url}` | 统一链接路由结果（http → 内置浏览器） |
| `preview.openFile` | `{path}` | `{status:"ok"}`（先经 `/api/filesystem/stat` 映射沙盒路径并判定类型；目录→`preview.openFolder`，文件→交给声明 `filePreview` 的面板插件） |
| `preview.openFolder` | `{path}` | `{status:"ok"}`（与 `preview.openFile` 等价，专门用于目录） |
| `preview.takePendingFile` | `{}` | `{path}`（取走并清空待预览文件，供插件挂载后补取） |
| `preview.takePendingFolder` | `{}` | `{path}`（取走并清空待打开文件夹，供插件挂载后补取） |

> 文件管理插件的文件行支持拖拽到聊天输入框：drag payload 使用 `application/x-purrcat-file`（JSON：`{path,name,isDir}`），聊天插件读取后以 `file-quote` 引用入输入区。

> 完整 / 权威实现见宿主源码 `ui/web-minimal/src/host/actions.ts` 的 `dispatch()`（由 esbuild 打包为 `assets/host.js`）；
> 宿主 HTTP 接口清单见 [../api/webmin.md](../api/webmin.md)。
>
> **文件与上传**：宿主 / 前端 / 后端同机运行，`dialog.files` 返回的是绝对路径，后端可直接 `fs` 读取（不必读成 base64 再走 `plugin.rpc`）；要交给 Agent（大模型）读时用 `POST /api/system/agent/upload`（落盘 `agent_vm/.buffer/upload`）。

### 5.4 事件（`type: 'event'`）

**事件按 slot 路由**：只发给声明了对应槽的插件（"范围"列为 `全体` 的才是广播给所有插件）。

| `event` | 时机 | `data` | 范围 |
| --- | --- | --- | --- |
| `host.unmount` | 宿主卸载插件 | — | 全体 |
| `host.nativeCover` | 宿主原生界面覆盖插件的显示区域 | `{ covered }` | 全体 |
| `host.layoutChanged` | 布局模式切换，或平铺窗口滚动/改宽/重排/切换行 | `{ mode, activeRow }` | 全体 |
| `session.switched` | 当前会话切换 | `{ session_id }` | 全体 |
| `branch.switched` | 对话分支切换 | `{ branch_id }` | 全体 |
| `requests.updated` | 待办请求状态变化 | `{ request_id }` | 全体 |
| `browser.tabEvent` | 内置浏览器标签页事件 | 标签页事件对象 | 全体 |
| `layout.empty` | 布局空置（无会话等）| `{ empty }` | `session` |
| `config.updated` | 插件配置被更新 | `{ plugin_id, config }` | `settings` |
| `browser.openUrl` | 请求在浏览器打开某链接 | `{ url }` | 命中槽 |
| `preview.openFile` | 请求预览本地文件 | `{ path }` | 命中槽 |
| `preview.openFolder` | 请求在资源管理器中打开本地文件夹 | `{ path }` | 命中槽 |
| `conversation.local` | 本会话消息流本地即时插入 | `{ session_id, events }` | `session` / `sidebar` |
| `conversation.updated` | 本会话消息流发生变化 | `{ session_id }` | `session` / `sidebar` |
| `projects.updated` | 项目增删改或会话归属变化 | `{ project_id }` | `sidebar` |

> `panel` 槽的插件**收不到** `conversation.*`，而且它只带 `session_id`（无消息内容、无"完成"标记）：
> 插件若要判定 Agent 任务完成，需自行轮询 `GET /api/tasks/{id}/state` + 超时兜底。派发成功后应把 `task_id` 与 job 一起持久化，历史页/重开后按 `task_id` 恢复轮询；`result.json` 只是产物，不是状态源，未派发、运行中、完成但缺产物要分开显示。

---

## 6. 最小可运行示例

**`plugin.json`**

```json
{
  "id": "hello-panel",
  "name": "Hello 面板",
  "description": "A minimal panel plugin.",
  "icon": "🐾",
  "slot": { "area": "panel" },
  "entry": "index.html",
  "configSchema": [
    { "key": "greeting", "type": "text", "label": "问候语", "default": "喵~" }
  ]
}
```

**`index.html`**

```html
<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>Hello</title>
<style>body{font-family:system-ui;margin:16px;background:transparent}</style></head>
<body>
  <h3 id="hi">喵~</h3>
  <button id="send">发到会话</button>
<script>
  let reqSeq = 0;
  const pending = new Map();
  function call(actionId, payload) {
    const id = 'r' + (++reqSeq);
    return new Promise(res => { pending.set(id, res);
      window.parent.postMessage({ type: 'callAction', id, actionId, payload }, '*'); });
  }
  window.addEventListener('message', e => {
    const m = e.data || {};
    if (m.type === 'callActionResult' && pending.has(m.id)) { pending.get(m.id)(m.ok ? m.data : m.error); pending.delete(m.id); }
    if (m.type === 'configApply') { document.getElementById('hi').textContent = m.config.greeting || '喵~'; }
  });
  document.getElementById('send').onclick = () => call('chat.send', { message: '你好，来自面板插件' });
</script>
</body>
</html>
```

---

## 7. 开发与调试

- **本地预览**：插件目录放到 `~/.purrcat/webmin-plugins/<id>/`，重启极简宿主（`/minimal` 页面 `Ctrl+R`）即可加载。
- **调试**：插件在 iframe 内运行，用浏览器开发者工具选中对应 iframe 上下文看 Console；`callAction` 出错会落宿主控制台。
- **资源引用**：`index.html` 内使用相对路径引用同目录资源。
- **自带后端**：在 `plugin.json` 声明 `backend.command` / `args`（可选 `cwd`），宿主按声明启动独立子进程，插件侧用 `plugin.rpc` 调用：

  ```json
  "backend": {
    "command": "uv",
    "args": ["run", "--project", ".", "server/main.py"],
    "cwd": ".",
    "startup_timeout": 180
  }
  ```

  - `command`：可执行名（走 `PATH`，如 `node`、`python`、`uv`、`npm`）或可执行文件路径；相对路径以插件目录为基准，禁止越出插件目录。
  - `args`：字符串数组，原样传给子进程；`cwd` 为可选工作目录（相对插件目录，缺省为插件目录）。
  - `startup_timeout`：可选，等待后端输出 `ready` 的秒数（5–600，缺省 15）。Python 插件首次 `uv sync` 可能较慢，建议放宽到 120–180。
  - **Python 依赖**：插件根目录自带 `pyproject.toml` 与 `uv.lock`，用 `uv run` 启动；uv 会在插件目录创建独立 `.venv` 并安装插件依赖，不依赖宿主解释器。`.venv/` 应加入插件 `.gitignore`，`uv.lock` 应随插件提交。
  - 宿主不经 shell，直接以 argv 拉起；Windows 上解析到 `.cmd` / `.bat`（如 `npm`）时自动经 `cmd.exe /c`。
  - 兼容旧插件：未声明 `backend.command` 且存在 `server/server.js` 时，仍用 `node` 启动。
  - 宿主把后端当独立子进程拉起；**进程退出后，下次 RPC 会自动重新拉起**。
  - **依赖安装**：仅 Node 后端沿用自动安装——检测到插件目录下 `server/package.json` 时，宿主会在 `server/` 内执行 `npm ci`（有 `package-lock.json` / `npm-shrinkwrap.json` 时）或 `npm install`，并固定使用 `--omit=dev --ignore-scripts --no-audit --no-fund`。依赖变化后按文件指纹自动重装；安装结果记录在 `~/.purrcat/plugin-deps/<plugin_id>.json`。非 Node 后端需自行随插件携带依赖；Python 推荐 `pyproject.toml` + `uv.lock` + `uv run`。
  - **离线分发**：插件目录里自带 `server/node_modules` 时直接复用，不联网重装；内置插件为只读目录，不做运行时安装，必须随包携带依赖。
  - **生命周期**：面板标签打开（iframe 挂载）时宿主自动 `start`，标签关闭时自动 `stop`。改完后端代码关掉再打开标签即可加载新代码，无需重启 PurrCat；标签开着时也可调 `POST /api/webmin/plugin-backend/{plugin_id}/restart` 主动重启。
  - 宿主 → 插件（stdin，一行一条）：`{"id","handler","payload"}`。
  - 插件 → 宿主（stdout，一行一条，必须回）：`{"id","ok":true,"result":...}` 或 `{"id","ok":false,"error":"..."}`。
  - **启动后必须向 stdout 打一行 `{"event":"ready"}`**：宿主据此判定"后端已就绪"，默认 15 秒内未收到会杀掉进程并报"后端未就绪"；可用 `backend.startup_timeout` 放宽。前端 `plugin.rpc` 随之失败。
  - 主动上报（宿主当前仅观测，`ready` 除外）：`{"event":"<name>","data":...}`。
  - stdout 只许输出协议行，调试信息写插件目录内的日志文件，否则会污染协议。
  - **调试**：后端 `stderr` 会被宿主捕获并在报错里回显；iframe 的 `console` 在宿主 Electron 窗口的开发者工具（`Ctrl+Shift+I`）里看。

最小骨架（照此改即可，**别漏掉最后那行 ready**）：

```js
'use strict';
const readline = require('readline');
const handlers = {
  ping: (payload) => ({ pong: (payload && payload.msg) || null }),
};
function send(obj) { process.stdout.write(JSON.stringify(obj) + '\n'); }
readline.createInterface({ input: process.stdin, crlfDelay: Infinity }).on('line', (line) => {
  const text = String(line || '').trim();
  if (!text) return;
  let req;
  try { req = JSON.parse(text); }
  catch (_) { send({ id: null, ok: false, error: '请求不是合法 JSON' }); return; }
  const fn = handlers[req.handler];
  if (!fn) { send({ id: req.id, ok: false, error: '未知 handler: ' + req.handler }); return; }
  try { send({ id: req.id, ok: true, result: fn(req.payload || {}) }); }
  catch (e) { send({ id: req.id, ok: false, error: String((e && e.message) || e) }); }
});
// ★ 必须：就绪握手，缺了它宿主会等 15 秒后判定"后端未就绪"
send({ event: 'ready' });
```

---

## 8. 开发注意

- 宿主 CSS 变量**不跨 iframe 继承**，插件样式必须自带 fallback，如 `color: var(--wm-label, #16191d)`；token 全量见 `ui/web-minimal/assets/theme.css`。
- 宿主跑在 Electron 里，`window.prompt` / `alert` / `confirm` 不可用（`prompt` 直接返回 `null`）；输入与二次确认请用插件自绘浮层。
