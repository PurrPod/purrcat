# 插件自身

| actionId | payload | data |
| --- | --- | --- |
| `plugin.delete` | `{plugin_id}` | `{status:"ok"}` |
| `plugin.rpc` | `{plugin_id, handler, payload?, timeout?}` | handler 的 `result` 本身（不是 `{result}` 包装） |

## 自带后端

- 前端：`callAction('plugin.rpc', { plugin_id: '自己的id', handler: 'ping', payload: {...} })`。
- 后端协议、`ready` 握手与依赖安装见根目录 `SKILL.md` 的「可选后端」。
- 后端未就绪或进程崩溃时，`ok` 为假、`error` 里带回 stderr；UI 要据此降级提示。
