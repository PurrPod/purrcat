# 文本与 Markdown 组件

卡片内需要混排说明、标题、列表或表格时使用。纯正文回答仍优先直接写 Markdown。

| 组件 | 参数 |
| --- | --- |
| `Title` | `(text, size="sm" / "md" / "lg" / "xl" / "2xl" / "3xl", color)` |
| `Text` | `(text, size="xs" / "sm" / "md" / "lg", color, weight="normal" / "medium" / "semibold", italic, lineThrough, tabularNums, maxLines)` |
| `Caption` | `(text, color="muted")` |
| `Label` | `(text)`；小号说明标签 |
| `Badge` | `(text, color="neutral" / "info" / "success" / "warning" / "danger" / "purple" / "pink" / "ink")` |
| `Link` | `(text, href)` |
| `Divider` | `()` |
| `List` | `(items, marker="bullet" / "number" / "none", timeline=false)`；items 可为字符串或 `ListItem` |
| `ListItem` | `(title, description?, marker?, extraChildren?)` |
| `Markdown` | `(markdownText)`；渲染一段 Markdown |
| `Quote` | `(textOrChildren, cite?)` |
| `Code` | `(code, language?)` |
| `Math` | `(tex, inline=false)` |
| `Table` | `(columns, rows)`；columns 为字符串数组，rows 为数组或对象数组 |

- `Text` 的第 4 个参数是字重，之后依次是斜体、删除线、等宽数字、最大行数。
- `Table` 的 rows 用数组时按列顺序取值，用对象时按键取值；数字列与表头保持同一左对齐线，并使用等宽数字。
- 短句用 `Text`；需要加粗、链接、行内代码混排时用 `Markdown`。
- `ListItem` 的 `description` 显示为第二行说明，`marker` 可写 `"08:30"` 这类自定义标记。
- `List` 的 `timeline=true` 会把标记连成时间轴，适合行程、步骤。
- `Divider` 只用于卡片内部的分段；正文里的分隔线直接写 Markdown `---`。

示例：

```genui
root = Col([
  Title("北京一日游", "lg"),
  Caption("经典中轴线 · 全程地铁 + 步行"),
  Divider(),
  List([
    ListItem("天安门广场", "08:30 看升旗", "08:30"),
    ListItem("故宫博物院", "09:30-12:30 中轴线精华", "09:30"),
    ListItem("景山公园", "14:00 登万春亭俯瞰故宫", "14:00")
  ], "number", true),
  Table(["项目", "预算"], [["门票", 60], ["交通", 20], ["餐饮", 120]])
], 3)
```
