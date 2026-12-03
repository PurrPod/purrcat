# 函数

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

## 使用要点

- `@Each` 的模板不要加引号：`@Each($rows, "r", r.name)`。
- 聚合函数接受数组：`@Sum(@Each($rows, "r", r.uv))`。
- `@Slice(list, from, to)` 的 `to` 不含在结果里；先用 `@Min` / `@Max` 夹紧索引。
- 日期函数返回可用于 `FormatDate` 的值，`Now()` / `Today()` 不需要参数。
