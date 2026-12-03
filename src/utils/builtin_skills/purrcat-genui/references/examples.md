# 完整示例

## 1. 数据看板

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

## 2. 表单收集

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

## 3. 行程地图

第 1–2 天在 Paris（卢浮宫、塞纳河夜游），第 3 天去 Versailles（宫堡与花园）。点击地图标记可切换当前地点。

```genui
$spot = "Paris"
root = Map([
  MapMarker("Paris", 48.8566, 2.3522, "第 1-2 天", "city"),
  MapMarker("Versailles", 48.8049, 2.1204, "第 3 天", "palace")
], true, $spot, 280)
```

## 4. 测验闪卡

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

## 5. SVG 示意图

```genui
root = Svg([
  Rect(20, 40, 90, 44, 10, "chart2"),
  SvgText("Client", 65, 67, 13, "ink", "middle"),
  Line(110, 62, 190, 62, "muted", 2),
  Rect(190, 40, 90, 44, 10, "chart3"),
  SvgText("API", 235, 67, 13, "ink", "middle")
], 300, 120)
```

## 6. 行情看板（拖拽联动 + 视图切换）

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
root = Col([
  Tabs($tab, [
    {value: "trend", label: "涨跌分布", content: Col([
      Badge("显示 " + @Count(rows) + " / " + n + " 个区间，拖动两端改变柱子数量", "info"),
      ComboChart(rows, "k", ["涨跌幅"], ["上涨占比"], 260),
      RangeSlider($lo, $hi, 0, 100, 1, "区间窗口", "%")
    ], 3)},
    {value: "line", label: "走势", content: Col([
      Badge("滚轮缩放，拖动滑条双向同步", "info"),
      Chart("line", $candles, "d", ["c"], "number", null, false, 240, $lo, $hi),
      RangeSlider($lo, $hi, 0, 100, 1, "缩放窗口", "%")
    ], 3)},
    {value: "kline", label: "日K线", content: Col([
      Grid([Stat("最新", "30.71", "-2.20%", "success", "lg", "danger"), Stat("高", "31.39", null, "success"), Stat("低", "30.24", null, "success")], 3),
      CandleChart($candles, "d", "o", "h", "l", "c", [5], 260, $lo, $hi)
    ], 3)}
  ], "pill", true)
], 3)
```

## 7. 并排指标卡

```genui
root = Grid([
  StatCard("营收", "128 万", "+12%", "ink", "success"),
  StatCard("毛利", "46 万", "+8%", "ink", "success")
], 2, 220)
```
