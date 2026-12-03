# SVG 绘图、闪卡与扩展

| 组件 | 参数 |
| --- | --- |
| `Svg` | `(children, width, height)`；作为画布 |
| `G` | `(children, transform, fill, stroke)` |
| `Circle` | `(cx, cy, r, fill)` |
| `Ellipse` | `(cx, cy, rx, ry, fill)` |
| `Rect` | `(x, y, width, height, rx, fill)` |
| `Line` | `(x1, y1, x2, y2, stroke, width)` |
| `Path` | `(d, fill, stroke, width)` |
| `Polyline` | `(points, fill, stroke, width)` |
| `Polygon` | `(points, fill, stroke)` |
| `SvgText` | `(text, x, y, size, fill, anchor="start" / "middle" / "end")` |
| `Flashcard` | `(frontChildren, backChildren, hint)`；点击翻转 |
| `Celebration` | `(show, count=40)`；`show` 为真时飘彩带 |
| `HtmlView` | `(html, height=300, title)`；sandbox iframe，仅限简单静态 HTML |

## 绘图

- `Svg` 子节点只能是绘图组件，文字用 `SvgText`。
- `SvgText` 不会自动换行或避让：长标签手动拆成多条，错开水平位置或上下分层，同一行至少留 12px 间距。
- `SvgText` 不要紧贴 `Line` 上方，看起来会像下划线；标尺用 `Circle` + 文字，或让线与文字至少留 12px 间距。
- `Svg` 的宽高用于 `viewBox`，实际显示会按容器等比缩放。
- 颜色可用样式名（`chart1` `muted` 等）或 `"#RRGGBB"`。

```genui
root = Svg([
  Rect(20, 40, 90, 44, 10, "chart2"),
  SvgText("Client", 65, 67, 13, "ink", "middle"),
  Line(110, 62, 190, 62, "muted", 2),
  Rect(190, 40, 90, 44, 10, "chart3"),
  SvgText("API", 235, 67, 13, "ink", "middle")
], 300, 120)
```

## 闪卡

```genui
$i = 0
$cards = [{q: "TCP 三次握手第一步？", a: "客户端发送 SYN"}, {q: "第二步？", a: "服务端回复 SYN+ACK"}, {q: "第三步？", a: "客户端发送 ACK"}]
card = $cards[$i % @Count($cards)]
root = Col([
  Row([Badge("卡片 " + ($i + 1) + " / " + @Count($cards), "neutral"), Spacer(), Badge("点击翻转", "info")], 2, "center"),
  Flashcard(card.q, card.a, "答案在背面"),
  Row([
    Button("上一张", @Set($i, $i - 1), "ghost"),
    Button("下一张", @Set($i, $i + 1), "solid", "primary")
  ], 2, "center")
], 3)
```

## HtmlView

- `HtmlView` 是 sandbox iframe，不能访问宿主 DOM，也不要依赖外部脚本。
- 只用于简单的静态 HTML 展示；普通文本、表格、代码优先用 [markdown.md](markdown.md) 里的组件或直接写 Markdown。
- 需要完整网页交互时用 MCP App，而不是 `HtmlView`。
