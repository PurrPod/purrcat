# 图表、地图与媒体

| 组件 | 参数 |
| --- | --- |
| `Icon` | `(name, size="sm" / "md" / "lg" / 像素数, color)` |
| `Image` | `(url, alt, aspectRatio, fit="cover" / "contain", radius)`；只在卡片内需要固定比例/裁切时用，普通图片直接 `![]()` |
| `SearchImage` | `(query, aspectRatio=1.4)`；按描述生成图片 |
| `Audio` | `(src, title?, subtitle?)`；本地路径自动转预览地址 |
| `Video` | `(src, poster?, title?, aspectRatio?)` |
| `Chart` | `(type, rows, xKey, series[], format, currency, stacked, height, $lo, $hi)`；`$lo` / `$hi` 可选，传入后图表按百分比窗口截取数据 |
| `ComboChart` | `(rows, xKey, barSeries[], lineSeries[], height, $lo, $hi)`；左轴柱状 + 右轴折线，柱体带弹簧动画 |
| `CandleChart` | `(rows, xKey, openKey="open", highKey="high", lowKey="low", closeKey="close", maPeriods[], height, $lo, $hi)`；蜡烛图 + 均线 |
| `Map` | `(markers, route, selectedBinding, height)` |
| `MapMarker` | `(label, lat, lng, description, category)`，只能放在 `Map` 的 markers 里 |
| `YouTube` | `(urlOrId, title)` |

## 图表

- `Chart` 的 `type`：`bar` `line` `area` `pie` `donut` `scatter`；`format`：`number` `currency` `compact` `percent`。
- 鼠标悬浮在折线 / 柱状 / 散点图上会显示竖向参考线和提示卡，包含当前 `xKey` 以及各系列数值；饼图 / 环形图悬浮扇区会高亮，并显示类别、数值和占比（饼图不涉及横向缩放，滚轮不生效）。
- 鼠标滚轮在图表上缩放：传入 `$lo` / `$hi` 时写回这两个状态，`RangeSlider` 会自动跟随；不传时使用图表内部缩放状态。
- `ComboChart` / `CandleChart` 同样支持悬浮参考线与滚轮缩放：`ComboChart` 的窗口参数在 `height` 之后，`CandleChart` 的窗口参数在 `maPeriods` / `height` 之后。
- `Chart` 的 `rows` 必须是对象数组，`xKey` 是横轴字段，`series` 是数值字段名数组。
- 柱状图在数据变化时会从上一帧高度弹性过渡；配合 `RangeSlider` 可获得拖拽重排效果。
- 把 `RangeSlider` 区间换算成索引后用 `@Slice` 截取 rows，再传给 `line` / `area`，即按选区缩放：X 轴只显示选中段，Y 轴按可见数据重算。
- `ComboChart` 的柱、线系列分别用左右两个数值轴，字段名直接作为图例文字。
- `CandleChart` 的 `maPeriods` 是均线周期数组（如 `[5, 20, 60]`），自动按收盘价计算。
- `ComboChart` / `CandleChart` 的 rows 必须是对象数组；字段名可以用中文（建议加引号），会直接显示为图例。
- 图表高度一般 200–300；并排图表用 `Grid([...], 2, 220)`。

## 地图

- `markers` 可直接写对象数组 `{label, lat, lng, description, category}`，也可写 `MapMarker(...)`。
- `route=true` 按 markers 顺序绘制虚线路线。
- 第 3 个参数是 `$selected` 绑定，点击任意标记（圆点或文字）会写入该变量，并在图下展示所选标记的 `label`、`category`、`description` 提示卡。
- 地图高度默认 300；地点较多时标签会自动省略，只保留圆点。

```genui
$spot = "天安门广场"
root = Map([
  MapMarker("天安门广场", 39.9087, 116.3975, "08:30 看升旗", "起点"),
  MapMarker("故宫博物院", 39.9163, 116.3972, "提前 7 天预约，周一闭馆", "必约"),
  MapMarker("景山公园", 39.9264, 116.3967, "登万春亭俯瞰故宫全景", "¥2")
], true, $spot, 300)
```

## 图标

常用图标名：`pin` `map-pin` `clock` `search` `check` `check-circle` `x` `star` `heart` `user` `users` `settings` `calendar` `file` `folder` `download` `upload` `play` `pause` `plus` `minus` `arrow-right/left/up/down` `chevron-down/up/right/left` `info` `alert-circle` `sun` `moon` `home` `mail` `phone` `link` `external-link` `refresh` `trash` `edit` `globe` `image` `code` `database` `cpu` `zap` `activity` `trending-up` `trending-down` `dollar`。未知名字回退为 info 图标。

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
- 卡片内部要固定比例或裁切时再用 `Image` / `Video` 组件。
