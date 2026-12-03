---
name: purrcat-genui
description: 用 PurrCat 内建 GenUI DSL 生成聊天内可交互界面卡片。图表、指标、地图、输入与交互优先用 GenUI；卡片内部也可以混排文本、表格、列表等 Markdown 等价组件。输出 genui 围栏、genui-inline 内联小组件或 .genui 文件即可渲染，无需浏览器验收；大界面优先落文件，零碎小组件才用 genui-inline。
version: 1.1.0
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

## 什么时候用

- **优先用 GenUI**：图表、指标/徽章、地图、表单与输入、Tabs/轮播、可点击动作、闪卡、SVG 绘图、音视频播放器。
- **纯正文回答**：普通段落、表格、列表直接写 Markdown，更省 token，也方便用户复制。
- **卡片内混排**：一张卡片里需要同时放说明、指标、表格和图表时，可以直接用 `Text` / `Title` / `Table` / `List` 等组件，见 [文本与 Markdown](references/markdown.md)。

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

更多布局细节见 [布局与排版](references/layout.md)。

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

## 参考索引

需要细节时按需读取，不要一次全部加载：

| 需要做什么 | 读这个 |
| --- | --- |
| 文本、标题、列表、表格、代码、引用、公式 | [references/markdown.md](references/markdown.md) |
| 行列、Grid、Card、Carousel、水平排版 | [references/layout.md](references/layout.md) |
| 按钮、输入、表单与动作 | [references/inputs.md](references/inputs.md) |
| 图表、地图、图标与媒体 | [references/charts.md](references/charts.md) |
| SVG 绘图、闪卡、彩带、HtmlView | [references/drawing.md](references/drawing.md) |
| 聚合、日期、格式化函数 | [references/functions.md](references/functions.md) |
| 完整示例（看板 / 表单 / 地图 / 闪卡 / K 线） | [references/examples.md](references/examples.md) |
| 常见坑与调试 | [references/pitfalls.md](references/pitfalls.md) |

## 最小示例

```genui
$rows = [{d: "周一", uv: 120}, {d: "周二", uv: 180}, {d: "周三", uv: 150}]
root = Col([
  Row([Badge("实时", "success"), Spacer()], 2, "center"),
  Grid([
    StatCard("今日 UV", "450"),
    StatCard("峰值", @Max(@Each($rows, "r", r.uv)))
  ], 2),
  Chart("area", $rows, "d", ["uv"], "number", null, false, 220)
], 3)
```
