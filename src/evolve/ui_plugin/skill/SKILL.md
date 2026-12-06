---
name: purrcat-ui-plugin
description: PurrCat 极简模式 iframe 插件手册：声明 plugin.json、写入口、用 callAction 与宿主通信、按需挂后端。KernelUpgrade 创建/升级插件时拷进 guide/。
version: 3.0.0
---

# UI 插件手册

插件 = 独立 iframe + `plugin.json`。业务数据走 `/api/*`，宿主能力走 `callAction`。
写在 `agent_vm/ui-plugin/<id>/`，写文件即安装；改完让用户 Ctrl+R。本手册在 `guide/`，不参与运行。

- 目录：`plugin.json`、`index.html`（entry）、`README.md`、可选 `server/`、`guide/`；资源用相对路径，`../` 会 404。
- 只写 iframe 插件：聊天卡片用 `purrcat-genui`，外部工具用 MCP，宿主布局/设置不是插件。
- 改造内置插件先用 `KernelUpgrade(action="upgrade", type="ui-plugin", target="<id>")` 搬进沙盒。

## 1. 先定三件事

| 决定 | 默认 | 规则 |
| --- | --- | --- |
| 槽位 | `panel` | 只声明 `slot.area`，窗口形态由宿主决定 |
| 后端 | 不加 | 纯前端优先；要本地进程、长任务或私有依赖才加 |
| 配置 | 不加 | 需要用户可调参数才写 `configSchema` |

| `area` | 用途 |
| --- | --- |
| `panel` | 与聊天并排的内容面板（默认） |
| `rail` | 左侧白条图标栏 |
| `sidebar` | 会话列表（单例） |
| `session` | 会话区（单例） |
| `background` | 背景层（单例） |
| `panel-container` | 全局唯一面板容器 |
| `pet` | 浮窗，可多实例、拖拽、缩放 |
| `popup` | 居中模态 |

`slot` 可写 `"panel"` 或 `{ "area": "panel" }`；必须显式声明。`pet` / `popup` 可加 `size`、`center`。

## 2. 视觉：默认 minimalist

- 先读本指南所在文件夹下的 `templates/libraries/minimalist/SKILL.md`，用它的 token 和组件：白灰底、1px 发丝线、系统字体、单一强调色。仅用户明确指定风格时覆盖默认。默认外观必须直接消费 `colors_and_type.css` 的语义 token（`--background`、`--foreground`、`--primary`、`--border`、`--muted`），强调色取 `--primary`（近黑）；不要自行把 `--accent` 改成其他品牌色，也不要在 CSS 里手写主题色值。用户明确指定配色时才覆盖，并且只覆盖语义 token。排版上最多一层侧分栏，砍掉标语、提示文字和次要标签。如果一个页面非得靠这些东西才看得懂，那就去改布局。每个决定都要同时提升用户体验（UX）、开发者体验（DX）和智能体体验（AX），而且不能弄坏任何东西。不要把功能平铺在页面上，可按流程分层：列表 → 详情 → 操作，首页只放入口和全局通览，不放过多内部详情细节。功能多就拆 `.html` / `.js` / `.css`，入口只负责切换。插件外框由宿主提供，内部不要再套圆角卡片。

## 3. plugin.json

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

| 字段 | 说明 |
| --- | --- |
| `id` | 等于目录名；小写字母、数字、`-`、`_`，字母或数字开头 |
| `icon` | 内置名（`list` / `pencil` / `history` / `image` / `globe` / `panel-left` / `panel-top` / `layout-panel-left` / `plus` / `settings`）、内联 `<svg>`、相对路径或文本；缺省取首字母 |
| `configSchema` | `type` / `default` / `options` 见 `references/config.md` |
| `requires` | 声明宿主随包库（marked / katex / highlight），用 `/minimal/shared/<name>/<version>/...` 引用 |
| `openUrl` / `filePreview` | 确实要接收网页链接或本地文件预览时才加 |
| `dependency` | `{ "type": "...", "id": "..." }`；无依赖写 `[]` |
| `backend` | 见 §6 |

旧写法 `slotDef` 与 `{ "kind": "npm" }` 仅兼容，新插件不要再用。

## 4. 与宿主通信

- 业务数据：`fetch('/api/*')`（任务、记忆、工具、文件、项目/请求等），选哪个见 `references/api.md`、`references/api-params.md`。
- 宿主能力：`callAction(actionId, payload)`（窗口、对话框、浏览器、设置、生命周期、会话切换/草稿/忙碌）。
- 请求：`{ type: 'callAction', id, actionId, payload }`；应答：`{ type: 'callActionResult', id, ok, data | error }`。

本插件的核心特色功能在于能够方便用户直接通过 UI 和 Agent 无缝交互而不是只能通过聊天框，所以 API 推荐重点参考和派发后台任务、后台任务执行情况、主 Agent 对话注入、文件路径获取有关的 API，其它 API 参考价值有限，按需阅读即可。

派发任务时，`task_name` 只是显示名，会参与任务目录命名：不要包含 `:`、`/`、`\`、`*`、`?`、`"`、`<`、`>`、`|` 等 Windows 非法路径字符，建议用中文、字母、数字和连字符。需要筛选本插件派发的任务时，用任务列表返回的 `source`（`ui:<plugin_id>`），不要把插件 id 拼进 `task_name`。

### 指令注入与任务协作

- 需要注入指令且任务通常没有并行需求时，直接向主 Agent 注入；任务有明显并行可能时，派发任务给 `default_worker` 或特定的 AgentLoop / Graph，它们支持并行独立运行。
- UI 插件可作为一个独立的工作空间：与本插件有关的数据放在插件根目录的 `data/` 之类的目录里，符合高内聚的工程理念，尽量不要散布到沙盒。
- 复杂的 UI 插件通常需要搭配不同的 AgentLoop 或 Graph 来完成固定的工作流或注入固定的指令集：动态零碎提示词可以直接在插件里写好模板；通用的系统提示词可以写进特定 AgentLoop，但一般 `default_worker` 已经够用；如果是长 SOP 文档、工具集或说明书，建议新开一个 skill，并在提示词注入中提醒可以参考对应的 skill。

```js
window.parent.postMessage({ type: 'callAction', id: 'r1', actionId: 'config.get', payload: { plugin_id: 'hello-panel' } }, '*');
```

- `ok` 为真取 `data`，否则展示 `error` 并降级；未列出的 `actionId` 返回 `data: null`。
- 推送：`{ type: 'configApply', config }`、`{ type: 'event', event, data }`；事件表见 `references/events.md`。
- `chat.send` / `chat.sendBatch` 只表示消息已受理，不是完成；`panel` 收不到 `conversation.*`。完成判定必须轮询产物 `mtime` 或 `state.get`，并加超时兜底。
- 网络：iframe 内用相对 `/api/*`；沙盒里测试用 `http://host.docker.internal:<port>`（默认 27182，回退读 `~/.purrcat/runtime.json` 的 `api_port`）。

## 5. 前端红线

| 约束 | 做法 |
| --- | --- |
| CSS 变量 | 不跨 iframe 继承，全部带 fallback：`color: var(--wm-label, #16191d)`；token 见 `ui/web-minimal/assets/theme.css` |
| 原生弹窗 | `alert` / `confirm` / `prompt` 不可用，自己画浮层 |
| 卸载 | `host.unmount`：清定时器、断轮询、关浏览器标签（`browser.closeAll`） |
| 原生覆盖 | `host.nativeCover` 且 `covered` 为真时，隐藏自绘浮层/菜单 |
| 单例 | `sidebar` / `session` / `background` 只挂一个实例 |
| iframe 递归 | 禁止加载宿主自身页面（`/api/*` 除外） |
| 配置回写 | 只读写自己的 `plugin_id` |
| 文件拖拽 | 统一 `application/x-purrcat-file`，payload 为 `{ path, name, isDir }` 的 JSON；见 `references/files.md` |

## 6. 可选后端

```json
"backend": { "command": "node", "args": ["server/server.js"], "cwd": "." }
```

- `command` 走 `PATH` 或可执行文件路径；相对路径以插件目录为基准，禁止越界。宿主不经 shell，Windows 下 `.cmd` / `.bat` 自动经 `cmd.exe /c`。
- stdin/stdout 一行一个 JSON：宿主写 `{ id, handler, payload }`，插件回 `{ id, ok, result | error }`。
- 启动后 15 秒内必须输出 `{"event":"ready"}`，否则被杀；stdout 只写协议行，日志写文件或 stderr。
- Node 后端自动安装 `server/package.json`；非 Node 自行携带依赖。
- 面板挂载自动 start、关闭自动 stop；进程退出后下次 RPC 自动重启。
- 最小实现见 `templates/backend/server/server.js`。

## 7. 交付

根目录必须有 `README.md`：结构、接口、配置、维护、验证，写给接手的人。代码结构变了同步更新。

自检：

- [ ] 目录名 = `id`，`entry` 指向真实文件，JSON 可解析。
- [ ] 有 README，且与当前实现一致。
- [ ] `callAction` 按 `id` 匹配应答，失败有用户可见提示。
- [ ] 处理了 `configApply`、`host.unmount` 与 `host.nativeCover`。
- [ ] `panel` 没依赖 `conversation.*`，完成判定有超时；配置只用当前 `plugin_id`。
- [ ] 派发后持久化 `task_id`；历史页按 `state` 恢复/刷新，`result.json` 不作为状态源；未派发与运行中要区分。
- [ ] 没写死 `localhost` / 端口；有后端时 `ready` 已打印；JS 过 `node --check`；Ctrl+R 后从零可用。

## 8. 按需读

先看 `references/general.md` 覆盖 80% 场景；下面按功能查。

| 要实现 | 读 |
| --- | --- |
| 最常用的收发消息、任务、链接与文件路径 | `references/general.md` |
| 后端业务、API 与 `callAction` 的选择 | `references/api.md` |
| 各 API 必填参数 | `references/api-params.md` |
| 消息、会话 / 分支 / 项目 / 待审批 | `references/session.md` |
| 插件配置、设置中心 | `references/config.md` |
| 选文件 / 文件夹、预览、交给 Agent | `references/files.md` |
| 浮窗拖动、关闭、隐藏 | `references/container.md` |
| 调自带后端 | `references/plugin.md` |
| 内置浏览器、网页元素拾取 | `references/browser.md` |
| 宿主事件、卸载收尾、原生覆盖 | `references/events.md` |
| 组件与 token | `templates/libraries/minimalist/` |
| 后端骨架 | `templates/backend/server/server.js` |

## 9. 什么时候必须写 Skill

注入的提示词为了节省成本只包含必要的元信息，关于系统或任务的说明可以写成一个专用 skill。

在有较长的固定 SOP 和固定化流程时必须要写成 skill 来配合后台任务，skill 的内容可以是 SOP 文档，也可以是一套专用工具脚本与说明，skill 的积淀是一个非常非常重要的过程，也是帮助优化系统、节省时间和 token 成本的手段，所以务必要重视。skill 的创建请使用 KernelUpgrade 工具实现并走完完整的测试流程。
