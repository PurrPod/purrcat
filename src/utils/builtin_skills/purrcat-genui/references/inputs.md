# 输入、表单与动作

| 组件 | 参数 |
| --- | --- |
| `Button` | `(label, action, variant="solid" / "soft" / "outline" / "ghost", color, size="sm" / "md" / "lg", icon, disabled, block)` |
| `IconButton` | `(icon, action, label, variant="ghost")` |
| `Pressable` | `(children, action, selected, padding, background, radius)` |
| `Input` | `($bind, label, type="text" / "number", placeholder)` |
| `TextArea` | `($bind, label, placeholder, rows)` |
| `Select` | `($bind, options, label, placeholder)` |
| `SegmentedControl` | `($bind, options, block, variant="pill" / "plain")`；pill 有滑动高亮块，标签不换行，窄容器横向滚动 |
| `Tabs` | `($bind, items, variant="pill" / "plain", block)`；items = `[{value, label, icon?, content}]`，只渲染当前项 |
| `Slider` | `($bind, min, max, step, label, unit)` |
| `RangeSlider` | `($start, $end, min, max, step, label, unit)`；双滑块区间，拖动时实时回写两个状态 |
| `Checkbox` | `($bind, label, _, lineThrough)` |
| `RadioGroup` | `($bind, options, label, variant)` |
| `DatePicker` | `($bind, label, min, max)` |
| `Timer` | `($bind, label)`；`$bind` 为总秒数 |
| `Form` | `(children)`；内部绑定会在按钮动作里汇总为 `values` |

- `options` 可写字符串数组，或 `{value, label, description}` 对象数组。
- 输入类组件第一个参数必须是 `$变量`，用户改动会写回状态并重渲染。
- `Form` 里的 `Button` 触发动作时，自动把表单内所有绑定作为 `values` 一起回传。
- `RangeSlider` 两个参数都必须是 `$变量`，否则拖动只改变视觉、不回写状态；两个值会自动夹紧为 `start <= end`。
- `Tabs` 只渲染当前项的内容，未选中项的 `content` 不会出现在 DOM 中。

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

```genui
Button("提交", Action([@ToAssistant("已提交：", {source: "form"})]), "solid", "primary")
```

多个动作必须包在 `Action([...])` 里，直接写多个 `@...` 只会取第一个。

## 表单示例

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

## 区间联动

`RangeSlider` 写回两个百分比状态；把它直接传给 `Chart` 的第 9、10 个参数，图表就会按窗口截取数据，数量和缩放范围随拖拽实时变化：

```genui
$lo = 20
$hi = 80
$bars = [/* ... */]
root = Col([
  Chart("bar", $bars, "k", ["涨跌幅"], "number", null, false, 240, $lo, $hi),
  RangeSlider($lo, $hi, 0, 100, 1, "区间窗口", "%")
], 3)
```

`Chart` 直接接收 `$lo` / `$hi` 后会自己按窗口截取数据；鼠标滚轮缩放也会写回这两个绑定，所以滑条会同步移动。只有 `ComboChart` / `CandleChart` 这类没有内置窗口参数的图表，才需要先用 `@Slice` 派生可见数据。
