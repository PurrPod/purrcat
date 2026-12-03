# 布局与排版

| 组件 | 参数 |
| --- | --- |
| `Col` | `(children, gap, align)`；纵向堆叠，同质内容并排时改用 `Grid` |
| `Row` | `(children, gap, align, justify, wrap)`；第二个参数是间距不是列数，等宽分列用 `Grid` |
| `Box` | `(children, direction, gap, padding, background, radius, border, width, height, flex, justify, wrap)` |
| `Grid` | `(children, columns=2, minWidth=0, gap)`；等宽分列首选，`minWidth > 0` 时按容器自动折行 |
| `Card` | `(children, variant="outline" / "soft", padding, gap)` |
| `Carousel` | `(items, itemWidth=240, gap)`；`itemWidth` 支持数字（px）或 `"100%"` 等 CSS 长度，超过容器会自动夹紧 |
| `Popover` | `(trigger, content)`；trigger 为字符串或组件 |
| `Spacer` | `()` |

## 水平排版规则

- 一排独立指标：`Grid([StatCard(...), StatCard(...)], n)`；每个指标一张小卡片，字号统一。
- 一组指标共用一张卡：`Card([Grid([Stat(...), Stat(...), Stat(...)], n)], "soft", 12)`。
- 2–4 个其他小卡片：`Grid([...], n)`。
- 一行左右分布：`Row([left, Spacer(), right], 2, "center")`。
- 窄列里并排图表：`Grid([...], 2, 220)`，容器不够宽会自动折成一列。
- 同质内容优先 `Grid`，不要连续写多个单元素 `Col` / `Row`。
- 卡片总层级控制在 4 层以内；单项列表超过 12 条先聚合或分页。

## 间距与对齐

- `gap` / `padding` 写数字时按 4px 倍数换算：`2` → 8px，`3` → 12px，`4` → 16px。
- `Row` / `Col` 的 `align`：`start` `center` `end` `stretch`。
- `Row` 的 `justify`：`start` `center` `end` `between` `around` `evenly`。
- `Grid` 的第三参 `minWidth` 用来做响应式：例如 `Grid([...], 2, 220)` 在窄容器里自动变成一列。
- `Carousel` 不需要额外设置宽度；`itemWidth="100%"` 时一次只露出一张。

## 常见结构

```genui
// 左右分布的标题行
Row([Badge("实时", "success"), Spacer(), Caption("更新于 10:20")], 2, "center")

// 两张并排卡片
Grid([
  StatCard("营收", "128 万", "+12%", "ink", "success"),
  StatCard("毛利", "46 万", "+8%", "ink", "success")
], 2, 220)

// 一组指标共用一张卡
Card([
  Grid([
    Stat("总 UV", "12.4k", "+6.2%", "ink", "lg", "success"),
    Stat("转化率", "18.4%", "+2.1%", "ink", "lg", "success"),
    Stat("客单价", "¥286", null, "ink", "lg")
  ], 3)
], "soft", 12)
```
