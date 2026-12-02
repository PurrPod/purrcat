---
name: purrcat-genui
description: 用 PurrCat 内建 GenUI DSL 生成聊天内可交互界面卡片。只在 Markdown 做不到时使用（图表、指标、输入、地图、交互）；普通文本/表格/列表/代码/公式直接写 Markdown。输出 genui 围栏、genui-inline 内联小组件或 .genui 文件即可渲染，无需浏览器验收；大界面优先落文件，零碎小组件才用 genui-inline。
version: 1.0.0
triggers:
  - "GenUI"
  - "生成式 UI"
  - "声明式 UI"
  - "DSL 界面"
  - "聊天内卡片"
  - "可视化卡片"
  - "交互式图表"
  - "genui"
---

# GenUI Skill

## 你是什么

你用 PurrCat 内建的 GenUI 声明式 DSL 输出界面卡片：只写纯文本，宿主负责解析、渲染与交互。
适用于「用界面而不是长文回答」的场景：数据看板、对比、行程地图、表单收集、测验闪卡、步骤 Demo。

不适用：需要真实后端逻辑、自由 CSS/JS、文件下载、跨卡片通信的需求。需要自定义网页时改用 `HtmlView` 或 MCP App。

## 先判断：Markdown 能不能解决

GenUI 只用来做 Markdown 做不到的东西。下面这些直接写在回复正文里，不要包进 GenUI，也不要在卡片里重复一遍：

- 段落、标题、加粗/斜体、链接
- 有序/无序列表
- 表格
- 引用、代码块、行内代码、公式
- 分隔线
- 普通图片（`![](url)`）

只有这些才值得用 GenUI：图表、指标/徽章、地图、表单与输入、Tabs/轮播、可点击动作、闪卡、SVG 绘图、音视频播放器。

一个界面里既有说明文字又有图表时，说明文字留在 Markdown 正文，图表卡片只放图表和必要指标。

## 输出方式

**生成后直接发送，不要验证渲染。** 宿主保证 `genui` / `genui-inline` / `.genui` 文件都能解析并渲染；不要为了确认效果去打开浏览器、预览页或反复读文件。只有用户明确反馈渲染报错时才排查。

按体量选择，大文件优先用文件，小组件才走 `genui-inline`：

1. **大卡片 / 多组件 / 需要反复编辑**：DSL 落到 `/agent_vm/genui/<名字>.genui`，回复里只放一行引用：

```text
![](/agent_vm/genui/paris.genui)
```

宿主识别到 `.genui` / `.openui` 后缀会读取文件并展开为完整卡片。

2. **一次性完整卡片**：语言标记为 `genui`（也接受 `openui`）的围栏代码块，适合一张卡片、不想落文件时。

3. **零碎小组件**：语言标记为 `genui-inline`（也接受 `openui-inline`）的围栏块，直接嵌在句子里或段落之间。只写一个组件表达式，不需要 `root =`。
````text
本月转化率
```genui-inline
Stat("转化率", "18.4%", "+2.1%", "success", "sm")
```
高于上月。
````
适合 `Stat` / `Badge` / `Icon` / 小图表等一两个组件，会跟随文字流渲染，不生成独立卡片。

同一个界面只用一种方式，不要既写文件又贴内联。

## 水平排版

同质内容优先横排，不要默认一行一个 `Col`：

- 一排独立指标：`Grid([StatCard(...), StatCard(...)], n)`；每个指标一张小卡片，字号统一。
- 一组指标共用一张卡：`Card([Grid([Stat(...), Stat(...), Stat(...)], n)], "soft", 12)`。
- 2–4 个其他小卡片：`Grid([...], n)`。
- 一行左右分布：`Row([left, Spacer(), right], 2, "center")`。
- 窄列里并排图表：`Grid([...], 2, 220)`，容器不够宽会自动折成一列。
- `Row` / `Col` 的第二个参数是间距（数字 = 4px 的倍数），不是列数；`Row([...], 3)` 只是 12px 间距，不会变成 3 列。

## 内嵌媒体

`![]()` 指向本地文件时，宿主会按扩展名自动展开：

```text
![](/agent_vm/out/trend.png)      // 图片
![](/agent_vm/out/voice.mp3)      // 音频播放器
![](/agent_vm/out/demo.mp4)       // 视频播放器
```

- 支持：图片 png/jpg/jpeg/gif/webp/svg/avif；音频 mp3/wav/ogg/m4a/aac/flac/opus；视频 mp4/webm/ogv/mov/m4v/mkv。
- 远程 http(s) 媒体同样可用；远程图片保持原生 `<img>`。
- 方括号里的文字会作为文件名/说明展示。
- 路径支持 `/agent_vm/...`、`file://`、Windows 绝对路径、`./`、`../`。

卡片内部也可以直接用 `Audio` / `Video` 组件，见下表。

## 语法

```text
$state = initialValue      // 声明可交互状态
name = Stat("指标", "42")   // 具名节点，可被引用
root = Col([name, Badge("实时", "success")], 3)
```

- 一行一条语句；数组和对象内部可以换行。`//` 到行尾是注释。
- 值：字符串（单/双引号，支持 `\n` `\"`）、数字、`true`/`false`/`null`、数组 `[a, b]`、对象 `{k: v}`。
- 引用：`name`；成员访问 `a.b`；索引 `a[0]`；一元 `!` `-` `+`；二元 `+ - * / % == != > < >= <= && ||`；三元 `a ? b : c`。
- 组件：`Name(args)`；函数：`@Name(args)`；动作用 `Action([@ToAssistant("...")])` 组合。
- 允许前向引用；语法错误的行整条丢弃，不影响其它行。
- 组件参数是**按位置**传的，不需要写参数名。

样式取值约定：

| 类型 | 取值 |
| --- | --- |
| 间距 / gap / padding | 数字 = 4px 的倍数（`3` → 12px），也可写 `"12px"` |
| 颜色 | `ink` `muted` `faint` `surface` `info` `success` `warning` `danger` `purple` `pink` `primary` `accent` `chart1`~`chart6`，或 `"#RRGGBB"` |
| 圆角 | `sm` `md` `lg` `xl` `full`，或数字（px） |
| 对齐 | `start` `center` `end` `stretch`；justify 另支持 `between` `around` `evenly` |

## 组件速查

### 布局

| 组件 | 参数 |
| --- | --- |
| `Col` | `(children, gap, align)`；纵向堆叠，同质内容并排时改用 `Grid` |
| `Row` | `(children, gap, align, justify, wrap)`；第二个参数是间距不是列数，等宽分列用 `Grid` |
| `Box` | `(children, direction, gap, padding, background, radius, border, width, height, flex, justify, wrap)` |
| `Grid` | `(children, columns=2, minWidth=0, gap)`；等宽分列首选，`minWidth > 0` 时按容器自动折行 |
| `Card` | `(children, variant="outline"|"soft", padding, gap)` |
| `Carousel` | `(items, itemWidth=240, gap)`；`itemWidth` 支持数字（px）或 `"100%"` 等 CSS 长度，超过容器会自动夹紧 |
| `Popover` | `(trigger, content)`；trigger 为字符串或组件 |
| `Spacer` | `()` |

### 标签与指标

| 组件 | 参数 |
| --- | --- |
| `Badge` | `(text, color="neutral"|"info"|"success"|"warning"|"danger"|"purple"|"pink"|"ink")` |
| `Stat` | `(label, value, delta, color, size="sm"|"md"|"lg", deltaColor)`；指标块，数字使用等宽数字，适合一组指标共用一张卡 |
| `StatCard` | `(label, value, delta, color, deltaColor)`；指标小卡片，固定 md 字号，自带卡片表面；一排独立指标优先用它 |

### 输入

| 组件 | 参数 |
| --- | --- |
| `Button` | `(label, action, variant="solid"|"soft"|"outline"|"ghost", color, size="sm"|"md"|"lg", icon, disabled, block)` |
| `IconButton` | `(icon, action, label, variant="ghost")` |
| `Pressable` | `(children, action, selected, padding, background, radius)` |
| `Input` | `($bind, label, type="text"|"number", placeholder)` |
| `TextArea` | `($bind, label, placeholder, rows)` |
| `Select` | `($bind, options, label, placeholder)` |
| `SegmentedControl` | `($bind, options, block, variant="pill"|"plain")`；pill 有滑动高亮块，标签不换行，窄容器横向滚动 |
| `Tabs` | `($bind, items, variant="pill"|"plain", block)`；items = `[{value, label, icon?, content}]`，只渲染当前项 |
| `Slider` | `($bind, min, max, step, label, unit)` |
| `RangeSlider` | `($start, $end, min, max, step, label, unit)`；双滑块区间，拖动时实时回写两个状态，可用 `@Slice` 派生可见数据改变柱子数量 |
| `Checkbox` | `($bind, label, _, lineThrough)` |
| `RadioGroup` | `($bind, options, label, variant)` |
| `DatePicker` | `($bind, label, min, max)` |
| `Timer` | `($bind, label)`；`$bind` 为总秒数 |
| `Form` | `(children)`；内部绑定会在按钮动作里汇总为 `values` |

- `options` 可写字符串数组，或 `{value, label, description}` 对象数组。
- 输入类组件第一个参数必须是 `$变量`，用户改动会写回状态并重渲染。
- `Form` 里的 `Button` 触发动作时，自动把表单内所有绑定作为 `values` 一起回传。

### 媒体与数据

| 组件 | 参数 |
| --- | --- |
| `Icon` | `(name, size="sm"|"md"|"lg"|像素数, color)` |
| `Image` | `(url, alt, aspectRatio, fit="cover"|"contain", radius)`；只在卡片内需要固定比例/裁切时用，普通图片直接 `![]()` |
| `SearchImage` | `(query, aspectRatio=1.4)`；按描述生成图片 |
| `Audio` | `(src, title?, subtitle?)`；本地路径自动转预览地址 |
| `Video` | `(src, poster?, title?, aspectRatio?)` |
| `Chart` | `(type, rows, xKey, series[], format, currency, stacked, height)` |
| `ComboChart` | `(rows, xKey, barSeries[], lineSeries[], height)`；左轴柱状 + 右轴折线，柱体带弹簧动画 |
| `CandleChart` | `(rows, xKey, openKey="open", highKey="high", lowKey="low", closeKey="close", maPeriods[], height)`；蜡烛图 + 均线 |
| `Map` | `(markers, route, selectedBinding, height)` |
| `MapMarker` | `(label, lat, lng, description, category)`，只能放在 `Map` 的 markers 里 |
| `YouTube` | `(urlOrId, title)` |

- `Chart` 的 `type`：`bar` `line` `area` `pie` `donut` `scatter`；`format`：`number` `currency` `compact` `percent`。
- `Chart` 的 `rows` 是对象数组，`xKey` 是横轴字段，`series` 是数值字段名数组。
- 柱状图在数据变化时会从上一帧高度弹性过渡；配合 `RangeSlider` 可获得拖拽重排效果。
- 把 `RangeSlider` 区间换算成索引后用 `@Slice` 截取 rows，再传给 `line`/`area`，即按选区缩放：X 轴只显示选中段，Y 轴按可见数据重算。
- `ComboChart` 的柱、线系列分别用左右两个数值轴，字段名直接作为图例文字。
- `CandleChart` 的 `maPeriods` 是均线周期数组（如 `[5, 20, 60]`），自动按收盘价计算。
- `Map` 的 `markers` 可直接写对象数组，也可写 `MapMarker(...)`；`route=true` 按顺序连线。
- 常用图标名：`pin` `map-pin` `clock` `search` `check` `check-circle` `x` `star` `heart` `user` `users` `settings` `calendar` `file` `folder` `download` `upload` `play` `pause` `plus` `minus` `arrow-right/left/up/down` `chevron-down/up/right/left` `info` `alert-circle` `sun` `moon` `home` `mail` `phone` `link` `external-link` `refresh` `trash` `edit` `globe` `image` `code` `database` `cpu` `zap` `activity` `trending-up` `trending-down` `dollar`。未知名字回退为 info 图标。

### 绘图 / 播放 / 扩展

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
| `SvgText` | `(text, x, y, size, fill, anchor="start"|"middle"|"end")` |
| `Flashcard` | `(frontChildren, backChildren, hint)`；点击翻转 |
| `Celebration` | `(show, count=40)`；`show` 为真时飘彩带 |
| `HtmlView` | `(html, height=300, title)`；sandbox iframe，仅限简单静态 HTML；普通文本/表格用 Markdown |

## 函数

```text
Count First Last Sum Avg Min Max
Sort(list, field, "asc"|"desc")
Filter(list, field, "=="|"!="|">"|"<"|">="|"<="|"contains", value)
Top(rows, field, n, "asc"|"desc")  Between(rows, field, min, max)
Each(list, "item", template)       // template 惰性求值，不需要包字符串

Round(value, decimals)  Abs Floor Ceil  Pow(a, b)  Sqrt  Clamp(v, min, max)
Percent(part, total)  Lerp(a, b, t)  Random(min, max, integer)
Sin Cos Tan  Range(start, end, step)  Percent

Append Prepend Concat Remove RemoveAt Update Toggle Includes Find IndexOf
Take Slice Unique Reverse Pick Shuffle Flatten Chunk

Format(value, "number"|"currency"|"compact"|"percent", decimals, currency)
Join(list, sep, field)  Plural(n, word, plural?)  Pad(v, length, char?)
Upper Lower Trim Capitalize Split Replace
Duration(seconds, "clock"?)  Default(value, fallback)  MixColor(from, to, t)
Convert(value, fromUnit, toUnit)  Allocate(total, weights[], decimals)  Payment(principal, ratePercent, periods)

Now()  Today()  FormatDate(value, "date"|"short"|"long"|"weekday"|"month"|"time"|"datetime"|"iso")
AddDays AddMonths DaysBetween MonthsBetween StartOf(value, "week"|"month"|"year")
GroupBy(rows, key, field, "sum"|"avg"|"count"|"min"|"max")
Pivot(rows, rowKey, colKey, field, kind)
Bucket(rows, dateField, "day"|"week"|"month", field, kind)
Cumulative(rows, field)  MovingAvg(rows, field, window)  Change(current, previous)
Histogram(values, bins, min?, max?)  Stats(values)
```

## 动作

```text
@ToAssistant(message, context?)    // 把文本写回输入框
@OpenUrl(url)
@Set($state, value)
@Reset($a, $b)                     // 不传参数则重置全部状态
@CopyToClipboard(text)
Action([step1, step2])             // 顺序执行
```

按钮的第二个参数就是动作，例如：

```text
Button("提交", Action([@ToAssistant("已提交：", {source: "form"})]), "solid", "primary")
```

## 示例

### 1. 数据看板

```genui
$range = "7d"
$rows = [{d: "周一", uv: 120}, {d: "周二", uv: 180}, {d: "周三", uv: 150}, {d: "周四", uv: 240}]
total = @Sum(@Each($rows, "r", r.uv))
root = Col([
  Row([Badge("实时", "success"), Spacer()], 2, "center"),
  Card([
    Grid([
      Stat("总 UV", total, null, "ink", "lg"),
      Stat("日均", @Round(@Avg(@Each($rows, "r", r.uv))), null, "ink", "lg"),
      Stat("峰值", @Max(@Each($rows, "r", r.uv)), null, "ink", "lg")
    ], 3)
  ], "soft", 10),
  SegmentedControl($range, [{value: "7d", label: "7 天"}, {value: "30d", label: "30 天"}], true),
  Chart("area", $rows, "d", ["uv"], "number", null, false, 220)
], 4)
```

### 2. 表单收集

```genui
$name = ""
$plan = "pro"
$agree = false
root = Form([
  Input($name, "名称", "text", "输入工作区名称"),
  Select($plan, [{value: "free", label: "Free"}, {value: "pro", label: "Pro"}, {value: "team", label: "Team"}], "套餐"),
  Checkbox($agree, "我已阅读并同意服务条款"),
  Button("提交", Action([@ToAssistant("开通工作区")]), "solid", "primary", "md", "check", @Count(@Filter([$name], null, "==", "")) > 0, true)
], 3)
```

### 3. 行程地图

第 1–2 天在 Paris（卢浮宫、塞纳河夜游），第 3 天去 Versailles（宫堡与花园）。点击地图标记可切换当前地点。

```genui
$spot = "Paris"
root = Map([
  MapMarker("Paris", 48.8566, 2.3522, "第 1-2 天", "city"),
  MapMarker("Versailles", 48.8049, 2.1204, "第 3 天", "palace")
], true, $spot, 280)
```

### 4. 测验闪卡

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

### 5. SVG 示意图

```genui
root = Svg([
  Rect(20, 40, 90, 44, 10, "chart2"),
  SvgText("Client", 65, 67, 13, "ink", "middle"),
  Line(110, 62, 190, 62, "muted", 2),
  Rect(190, 40, 90, 44, 10, "chart3"),
  SvgText("API", 235, 67, 13, "ink", "middle")
], 300, 120)
```

### 6. 行情看板（拖拽联动 + 视图切换）

```genui
$tab = "trend"
$lo = 20
$hi = 80
$bars = [{"k": "1", "涨跌幅": -22.6, "上涨占比": 18.2}, {"k": "2", "涨跌幅": -20.1, "上涨占比": 19.4}, {"k": "3", "涨跌幅": -18.9, "上涨占比": 21.0}, {"k": "4", "涨跌幅": -17.2, "上涨占比": 22.6}, {"k": "5", "涨跌幅": -16.4, "上涨占比": 23.1}, {"k": "6", "涨跌幅": -15.8, "上涨占比": 24.0}, {"k": "7", "涨跌幅": -16.9, "上涨占比": 22.4}, {"k": "8", "涨跌幅": -17.5, "上涨占比": 21.8}]
n = @Count($bars)
from = @Min([@Round($lo / 100 * (n - 1)), n - 1])
to = @Max([from + 1, @Round($hi / 100 * n)])
rows = @Slice($bars, from, to)
$candles = [{d: "09-16", o: 45.2, h: 46.0, l: 44.3, c: 44.8}, {d: "09-17", o: 44.8, h: 45.1, l: 43.2, c: 43.6}, {d: "09-18", o: 43.6, h: 44.0, l: 42.0, c: 42.4}, {d: "09-19", o: 42.4, h: 43.2, l: 41.6, c: 42.9}, {d: "09-20", o: 42.9, h: 43.5, l: 41.8, c: 42.0}]
lineBase = @Each($candles, "r", {d: r.d, "收盘": r.c})
ln = @Count(lineBase)
lfrom = @Min([@Round($lo / 100 * (ln - 1)), ln - 1])
lto = @Max([lfrom + 1, @Round($hi / 100 * ln)])
lineRows = @Slice(lineBase, lfrom, lto)
root = Col([
  Tabs($tab, [
    {value: "trend", label: "涨跌分布", content: Col([
      Badge("显示 " + @Count(rows) + " / " + n + " 个区间，拖动两端改变柱子数量", "info"),
      ComboChart(rows, "k", ["涨跌幅"], ["上涨占比"], 260),
      RangeSlider($lo, $hi, 0, 100, 1, "区间窗口", "%")
    ], 3)},
    {value: "line", label: "走势", content: Col([
      Badge("显示 " + @Count(lineRows) + " / " + ln + " 个交易日，拖动区间放大缩小", "info"),
      Chart("line", lineRows, "d", ["收盘"], "number", null, false, 240),
      RangeSlider($lo, $hi, 0, 100, 1, "缩放窗口", "%")
    ], 3)},
    {value: "kline", label: "日K线", content: Col([
      Grid([Stat("最新", "30.71", "-2.20%", "success", "lg", "danger"), Stat("高", "31.39", null, "success"), Stat("低", "30.24", null, "success")], 3),
      CandleChart($candles, "d", "o", "h", "l", "c", [5], 260)
    ], 3)}
  ], "pill", true)
], 3)
```

### 7. 并排卡片

```genui
root = Grid([
  StatCard("营收", "128 万", "+12%", "ink", "success"),
  StatCard("毛利", "46 万", "+8%", "ink", "success")
], 2, 220)
```

## 常见坑

1. **一行一条语句**：`root = Col([` 可以换行，但新语句必须重新以 `名字 =` 开头。
2. **动作要包在 `Action([...])` 里**再传给按钮，直接写多个 `@...` 会只取第一个。
3. **输入组件第一参必须是 `$变量`**；写 `Input("name")` 不会绑定，也不会回传。
4. **`@Each` 的模板不要加引号**：`@Each($rows, "r", r.name)`，不是 `"r.name"`。
5. **`Chart` 的 rows 必须是对象数组**，不是 `[[x, y]]`。
6. **能用 Markdown 表达的内容不要放进 GenUI**：普通文本、列表、表格、引用、代码、公式、分隔线直接写在回复正文；卡片只放 Markdown 做不到的图表、指标、输入与交互。
7. **`MapMarker` 不能单独渲染**，必须作为 `Map` 的第一参数组元素。
8. **`Timer` 的绑定是秒数**，组件自己负责倒计时与暂停/重置。
9. **`Svg` 子节点只能是绘图组件**，文字用 `SvgText`。
10. **不要堆太深**：卡片总层级控制在 4 层以内，单项列表超过 12 条先聚合或分页。
11. **未知组件不会报错**，只会渲染成灰色占位；自查拼写。
12. **`HtmlView` 是 sandbox iframe**，不能访问宿主 DOM，也不要依赖外部脚本。
13. **文件引用必须带可识别扩展名**：`.genui` 或 `.openui` 才会展开成卡片，写成 `.txt` 只会当普通图片链接。
14. **媒体链接用 `![]()`**，普通 `[]()` 是链接不会内嵌；没有扩展名的流地址无法识别类型。
15. **文件名避免空格和中文标点**，路径用 `/` 分隔，统一放到 `/agent_vm/genui/` 或 `/agent_vm/out/`。
16. **`RangeSlider` 两个参数都必须是 `$变量`**，否则拖动只改变视觉、不回写状态；两个值会自动夹紧为 `start <= end`。要让柱子数量随拖拽变化，用区间值换算索引后 `@Slice(列表, from, to)` 派生可见数据。
17. **`Tabs` 只渲染当前项的内容**，未选中项的 `content` 不会出现在 DOM 中，适合承载不同的图表视图。
18. **`ComboChart` / `CandleChart` 的 rows 必须是对象数组**，字段名按参数传入；字段名可以用中文（加不加引号都行，建议加引号），会直接显示为图例。
19. **`Carousel` 是横向滚动容器**，下一张卡片露出一部分属于正常提示；不想要露边就把 `itemWidth` 设为 `"100%"`。卡片本身会限制在容器内，不会把页面撑宽。
20. **`genui-inline` 只放一个组件表达式**：适合 `Stat` / `Badge` / 小图表，不要塞整个看板；如果必须写多条语句，保留 `root = ...`。
21. **不要用浏览器或预览页验证渲染**：生成后直接发送，宿主保证能渲染；只有用户明确反馈渲染错误时才排查。
22. **一排独立指标用 `StatCard`**：`Grid([StatCard(...), StatCard(...)], n)`，每张卡固定 md 字号，不会一大一小；一组指标要共用一张卡时用 `Card([Grid([Stat(...)], n)], "soft", 12)`。
23. **并排同质内容优先 `Grid`**：不要连续写多个单元素 `Col`/`Row`；`Row`/`Col` 的第二个参数是间距不是列数。
24. **`SvgText` 不要紧贴 `Line` 上方**：看起来像文字下划线；价格标尺用 `Circle` + 文字，或让线与文字至少留 12px。
24. **`SvgText` 不要紧贴 `Line` 上方**：看起来会像下划线；标尺用 `Circle` + 文字，或让线与文字至少留 12px 间距。

## 调试

正常生成流程**不要**打开预览页或浏览器验收；把 DSL 发送出去即可。只有用户明确反馈渲染问题时，才使用：

- 预览页：`http://127.0.0.1:<apiPort>/minimal/plugins/builtin/builtin-history/genui/preview.html`，粘贴 DSL 查看渲染结果。
- 运行时入口：`window.PurrCatGenUI.mount(el, source, options)`；纯 HTML 输出用 `window.PurrCatGenUI.renderHTML(source, state)`。
- 渲染报错会显示为 `.gui-error` 卡片，提示「组件名: 错误信息」；未知组件会降级为灰色占位，不会中断整张卡片。
