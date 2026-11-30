# 浮窗容器

仅浮窗（`pet`）插件使用；宿主只操作调用方自己的实例。

| actionId | payload | data |
| --- | --- | --- |
| `slot.move` | `{dx?, dy?}` | `{status:"ok"}` |
| `slot.close` | 无 | `{status:"ok"}`（隐藏调用方浮窗） |
| `slot.hide` | 无 | `{status:"ok"}`（关闭并记住，白条可再启用） |

浮窗尺寸在 `plugin.json` 的 `slot.size` 声明：

```json
{ "slot": { "area": "pet", "size": { "w": 300, "h": 360 }, "center": true } }
```

`size.w/h` 写数字按 px、写字符串按 CSS 长度；`center` 只对 `pet` 有意义（`popup` 天然居中）。
