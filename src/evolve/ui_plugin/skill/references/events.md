# 宿主事件

宿主 → 插件：`{ type: 'event', event, data }`。事件**按 slot 路由**，只有「范围」为 `全体` 的才广播给所有插件。

| event | 时机 | data | 范围 |
| --- | --- | --- | --- |
| `host.unmount` | 宿主卸载插件 | — | 全体 |
| `host.nativeCover` | 宿主原生界面覆盖插件区域 | `{ covered }` | 全体 |
| `host.layoutChanged` | 布局模式切换，或平铺窗口滚动/改宽/重排/切换行 | `{ mode, activeRow }` | 全体 |
| `session.switched` | 当前会话切换 | `{ session_id }` | 全体 |
| `branch.switched` | 对话分支切换 | `{ branch_id }` | 全体 |
| `requests.updated` | 待办请求状态变化 | `{ request_id }` | 全体 |
| `browser.tabEvent` | 内置浏览器标签页事件 | 标签页事件对象 | 全体 |
| `layout.empty` | 布局空置（无会话等） | `{ empty }` | `session` |
| `config.updated` | 插件配置被更新 | `{ plugin_id, config }` | `settings` |
| `browser.openUrl` | 请求在浏览器打开链接 | `{ url }` | 命中槽 |
| `preview.openFile` | 请求预览本地文件 | `{ path }` | 命中槽 |
| `preview.openFolder` | 请求打开本地文件夹 | `{ path }` | 命中槽 |

说明：`preview.openFolder` 也可以作为 `callAction` 的 actionId 使用（与 `preview.openFile` 等价）；不要把它误当成只能收、不能发的单向事件。
| `conversation.local` | 本会话消息流本地即时插入 | `{ session_id, events }` | `session` / `sidebar` |
| `conversation.updated` | 本会话消息流变化 | `{ session_id }` | `session` / `sidebar` |
| `projects.updated` | 项目增删改或会话归属变化 | `{ project_id }` | `sidebar` |

要点：

- `panel` 槽收不到 `conversation.*`，且事件只带 `session_id`；判断任务完成需轮询 `state.get` 或产物 `mtime`，并加超时兜底。
- `host.unmount` 必须做收尾：清定时器、断开轮询、关内置浏览器标签。
- `host.nativeCover` 为真时隐藏自绘浮层与菜单。
