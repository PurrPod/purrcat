# 配置 / 设置

## `configSchema` 细节

数组，每项一个字段：

| 键 | 说明 |
| --- | --- |
| `key` | 配置键名（会出现在 config 对象里） |
| `label` | 设置面板里的显示名，缺省用 `key` |
| `type` | `text`（默认）／`switch`／`number`／`select`／`range`／`wallpapers`／`plugin-multi`（值为插件 id 数组，由插件自行消费） |
| `default` | 默认值；不写则 `switch=false`、`number=0`、`select=第一个 option`、其余为空串 |
| `options` | 仅 `select`：字符串数组，或 `[{ "value": "...", "label": "..." }]` |
| `min` / `max` / `step` | 仅 `range`：`min` 默认 0、`max` 默认 1、`step` 默认 0.01；初值取 `default`，未写取 `max`；key 叫 `opacity` 时按「透明度」渲染 |

## 动作

| actionId | payload | data |
| --- | --- | --- |
| `config.get` | `{plugin_id}` | 该插件配置对象（无则 `{}`） |
| `config.set` | `{plugin_id, config}` | 合并后的配置对象 |
| `settings.meta` | 无 | `{plugins, config}` |
| `settings.open` | `{tab?}`（`plugins` / `model` / `sensor` / `file` / `mcp` / `soul` / `acp` / `deploy`，缺省沿用上次） | `{status:"ok"}` |
| `settings.close` | 无 | `{status:"ok"}` |

## 读取方式

- 监听宿主下发的 `{ type: 'configApply', config }`，变更时拿到合并后的全量配置。
- 或主动 `callAction('config.get', { plugin_id: '自己的id' })`。
- 读写都必须带**自己的** `plugin_id`，不要用列表里最后一个插件或全局配置回写。
