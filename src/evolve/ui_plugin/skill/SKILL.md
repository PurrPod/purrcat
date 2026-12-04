---
name: purrcat-ui-plugin
description: 开发 PurrCat 极简模式（web-minimal）的 UI 插件：声明 plugin.json、写 iframe 入口、用 callAction 与宿主通信、按需挂后端。KernelUpgrade 创建/升级 ui-plugin 时本手册会拷进插件目录的 guide/。
version: 2.0.0
---

# UI Plugin 开发手册

本目录是 UI 插件的开发参考，由 `KernelUpgrade(action="create"|"upgrade", type="ui-plugin")` 拷贝到
插件目录下的 `guide/`，不参与插件运行。

插件目录就是宿主扫描的沙盒插件根：`agent_vm/ui-plugin/<id>/`。**写文件即安装**，改完让用户刷新（Ctrl+R）即可看到；新增插件或改了 `plugin.json` 必须刷新，宿主自身不用重启。

## 你负责什么

为极简模式（`web-minimal`）写 iframe 插件：声明 `plugin.json`、写入口 HTML、按需挂一个后端子进程。
业务数据直接调同源 `/api/*`，宿主能力与共享 UI 状态通过 `callAction` 动作总线；判断规则见 `references/api.md`。

不适用：

- 聊天内可交互卡片 → 用 `purrcat-genui`。
- 外部工具服务 → 用 MCP。
- 宿主自身行为（布局、设置中心、白条），不是插件。

## 插件目录

```text
agent_vm/ui-plugin/<id>/
├── plugin.json          # 必需
├── README.md            # 插件说明：结构、接口、配置、维护方式（交付必需）
├── index.html           # entry 入口（默认 index.html）
├── ...                  # 相对引用的样式/脚本/图片
├── server/              # 可选后端
└── guide/               # 本手册（SKILL.md + references/ + templates/ 组件库与后端样例），开发参考
```

- 目录名 = `plugin.json` 的 `id`；`id` 只用小写字母、数字、`-`、`_`，且以字母或数字开头。
- 插件自身资源一律相对路径引用同目录文件；静态路由有路径穿越校验，`../` 会 404。
- 想改造已安装的内置插件，用 `KernelUpgrade(action="upgrade", type="ui-plugin", target="<id>")` 先搬进沙盒。

## README（交付必需）

插件根目录必须有 `README.md`，写给后续接手的人类和其他 Agent，不是宣传文案。至少写清：

1. **结构**：插件做什么、占用哪个槽、入口文件与各 `.js` / `.css` / `server/` 的分工。
2. **接口**：用到的 `/api/*`、宿主 `callAction`、事件、后端 RPC handler，以及数据从哪来、写到哪去。
3. **配置**：`configSchema` 每项的含义、默认值与生效方式。
4. **维护**：本地怎么启动/调试、改完怎么验证、哪些文件或契约不能随意动、已知限制。
5. **验证**：一条能复现主流程的最短操作路径，方便下一位 Agent 改完后自测。

代码结构变化时同步更新 README，避免说明与实现脱节。

## 先定三件事

1. **入驻区域**：只声明 `slot.area`，窗口形态（单例 / 面板 / 浮窗 / 模态）由宿主决定。
2. **是否需要后端**：纯前端优先；业务数据与文件读写直接调 `/api/*`，只有要自定义本地进程、私有依赖或长连接时才加 `backend`。
3. **是否需要配置**：需要用户可调参数就写 `configSchema`，插件侧监听 `configApply` 或主动 `config.get`。

### `slot.area` 速查

| `area` | 宿主行为 |
| --- | --- |
| `rail` | 左侧白条图标栏（仅图标 / 图标+文字两态） |
| `sidebar` | 会话列表，单例 |
| `session` | 会话区，单例 |
| `background` | 背景层，单例 |
| `panel-container` | 全局唯一面板容器，右上角抽屉切换视图 |
| `panel` | 与聊天区并排的内容面板（推荐，默认用此，除非特殊要求） |
| `pet` | 浮窗，可多实例、拖拽、缩放、隐藏 |
| `popup` | 居中模态弹窗 |

## API 索引

先确定要实现什么功能，再读对应的参考文件；不要一次把全部契约塞进上下文。

| 要实现 | 读 |
| --- | --- |
| 任务、记忆、工具、文件、Graph、AgentLoop、配置等后端业务；何时用 API / `callAction` | `references/api.md` |
| 各 API 的必填参数速查 | `references/api-params.md` |
| 发消息、会话 / 分支 / 项目 / 待审批请求（中断直接调 API） | `references/session.md` |
| 读写插件配置、打开设置中心 | `references/config.md` |
| 选文件 / 文件夹、文件预览、把文件交给 Agent | `references/files.md` |
| 浮窗拖动、关闭、隐藏 | `references/container.md` |
| 删除插件、调用自带后端 | `references/plugin.md` |
| 内置浏览器、网页元素拾取 | `references/browser.md` |
| 宿主事件、卸载收尾、原生界面覆盖 | `references/events.md` |

## plugin.json

最小清单：

```json
{
  "id": "hello-panel",
  "name": "Hello 面板",
  "description": "A minimal panel plugin.",
  "slot": { "area": "panel" },
  "entry": "index.html",
  "configSchema": [
    { "key": "greeting", "type": "text", "label": "问候语", "default": "你好" }
  ]
}
```

字段要点：

- `slot` 可写字符串 `"panel"`，也可写对象 `{ "area": "panel" }`；必须显式声明，不写会把 id 当区域名。
- `pet` / `popup` 可额外声明尺寸：`{ "area": "pet", "size": { "w": 300, "h": 360 }, "center": true }`；`size` 数字按 px、字符串按 CSS 长度。
- `icon` 可写宿主内置图标名（`list` / `pencil` / `history` / `image` / `globe` / `panel-left` / `panel-top` / `layout-panel-left` / `plus` / `settings`）、一段 `<svg>...</svg>`、图片相对路径或普通文本；不填取名称首字母。
- `configSchema` 支持的 `type`、默认值与 `options` 细节见 `references/config.md`。
- `requires` 声明宿主随包提供的前端库（marked / katex / highlight 等），通过 `/minimal/shared/<name>/<version>/...` 引用。
- `openUrl` / `filePreview` 是能力声明，只有确实要接收网页链接或本地文件预览时才加。
- `dependency` 只描述插件类型依赖，格式 `{ "type": "...", "id": "..." }`，无依赖写 `[]`。
- 旧写法 `slotDef` 与 `{ "kind": "npm" }` 仍兼容，新插件不要再用。

## 通信协议

纯数据读写直接 `fetch('/api/*')`（任务、记忆、工具、项目/请求列表等），分类与选择规则见 `references/api.md`；`callAction` 只用于宿主能力（窗口、原生对话框、浏览器、设置、插件生命周期、预览）和需要协调宿主状态的操作（会话切换、草稿、忙碌判断、事件广播）。

请求：

```js
window.parent.postMessage({ type: 'callAction', id: 'r1', actionId: 'config.get', payload: { plugin_id: 'hello-panel' } }, '*');
```

应答固定为 `{ type: 'callActionResult', id, ok, data | error }`：`ok` 为真取 `data`，否则把 `error` 展示给用户并降级。
未列出的 `actionId` 不报错，但 `data` 为 `null`。

宿主主动下发：

- `{ type: 'configApply', config }`：配置合并结果，变更时推送。
- `{ type: 'event', event, data }`：按槽路由的事件；完整表见 `references/events.md`。

`chat.send` / `chat.sendBatch` 只表示消息已受理，不会回「Agent 处理完了」；`panel` 槽也收不到
`conversation.*`。要判断完成，必须记录发出时间，轮询产物 `mtime` 或 `state.get` 中的字段，并加超时兜底。

网络位置：插件代码运行在宿主 iframe，直接用相对 `/api/*`；在沙盒里用 Bash 测试时用
`http://host.docker.internal:<port>`，`localhost` 是容器自己。端口默认 27182，回退时读宿主数据目录的
`runtime.json`（默认 `~/.purrcat/runtime.json`）的 `api_port`。

## 前端硬约束

- 宿主 CSS 变量不跨 iframe 继承，插件样式必须带 fallback，如 `color: var(--wm-label, #16191d)`；token 见 `ui/web-minimal/assets/theme.css`。
- Electron 环境下 `alert` / `confirm` / `prompt` 不可用（`prompt` 直接返回 `null`）；确认框、输入框自己画浮层。
- 必须处理 `host.unmount`：清定时器、断开轮询、关闭内置浏览器标签（`browser.closeAll`）。
- 收到 `host.nativeCover` 且 `covered` 为真时，隐藏自绘的浮层/菜单，避免盖在宿主原生界面上。
- `sidebar` / `session` / `background` 是单例区域，不要假设自己能多开。
- 不要用 iframe 加载宿主自身页面（`/api/*` 除外），会形成递归嵌套。
- 配置读写必须带自己的 `plugin_id`，不要用列表里最后一个插件或全局配置回写。
- 文件行拖拽到聊天输入框统一用 `application/x-purrcat-file`，payload 为 `{ path, name, isDir }` 的 JSON；文件通道见 `references/files.md`。

## 设计与排版

- 风格统一使用内置 `minimalist/` 组件库：先读 `templates/libraries/minimalist/SKILL.md` / `README.md`，再按需取 `colors_and_type.css`、`components/` 与 `preview/`。
- 砍掉标语、提示文字和次要标签。如果一个页面非得靠这些东西才看得懂，那就去改布局。每个决定都要同时提升用户体验（UX）、开发者体验（DX）和智能体体验（AX），而且不能弄坏任何东西。
- 插件是宿主容器里的一小块：分栏最多一层，宽度不够优先上下堆叠；组件之间留呼吸空间，别靠缩小字号硬塞。
- 不要在插件里再造一套会话列表 / 历史记录（已由 `sidebar` / `session` 槽负责）；需要数据调 `sessions.list` / `state.get`。
- 功能多就拆多个 `.html` / `.js` / `.css`，入口 `index.html` 负责切换与挂载，别把所有界面塞进一个 HTML。
- 按用户操作流程分层（列表 → 详情 → 操作）：首页只放选择与进入类入口，具体操作按钮跟着它所属的对象出现。
- 插件窗口的边框与圆角由宿主提供，内部不要再套一层圆角卡片容器。

## 可选后端

```json
"backend": { "command": "node", "args": ["server/server.js"], "cwd": "." }
```

- `command` 走 `PATH` 或可执行文件路径；相对路径以插件目录为基准，禁止越出插件目录。
- 宿主不经 shell，直接 argv 拉起；Windows 下解析到 `.cmd` / `.bat`（如 `npm`）时自动经 `cmd.exe /c`。
- 通信：宿主向 stdin 逐行写 `{ id, handler, payload }`；插件向 stdout 回 `{ id, ok, result }` 或 `{ id, ok, error }`。
- **启动后必须打一行 `{"event":"ready"}`**，15 秒内没收到会被判「后端未就绪」并杀掉。
- stdout 只允许输出协议行，调试日志写插件目录内的文件，否则污染协议。
- Node 后端会自动安装 `server/package.json` 依赖（`npm ci` 或 `npm install --omit=dev --ignore-scripts`）；非 Node 后端自行携带依赖。
- 面板 iframe 挂载时自动 `start`，关闭时自动 `stop`；进程退出后下次 RPC 自动重启。
- 最小可运行实现见 `templates/backend/server/server.js`：stdin/stdout 一行一条，启动后先打 `ready`。


## 自检清单

- [ ] 目录名 = `plugin.json` 的 `id`，`entry` 指向真实文件，JSON 可解析。
- [ ] 根目录有 `README.md`，结构、接口、配置与维护方式与当前代码一致。
- [ ] `callAction` 封装按 `id` 匹配应答，失败分支有用户可见提示。
- [ ] 处理了 `configApply`（有配置时）与 `host.unmount`（有定时器/浏览器/轮询时）。
- [ ] 没有使用 `alert` / `confirm` / `prompt`。
- [ ] 所有 `var(--wm-*)` 都带 fallback。
- [ ] `panel` 插件没有依赖 `conversation.*`，完成判定有超时兜底。
- [ ] 配置读写只用自己的 `plugin_id`。
- [ ] 插件代码没有写死 `localhost` / 端口；沙盒测试用 `host.docker.internal`。
- [ ] 有后端时 `ready` 已打印，stdout 无调试输出。
- [ ] 逻辑较多的 JS 抽成独立文件并 `node --check` 过语法。
- [ ] 刷新 `/minimal` 后 from-scratch 可用；改后端代码后重开面板或调 restart 生效。
- [ ] 交付时告诉用户按 Ctrl+R 刷新，以及占用了哪个区域、如何改回。
