# SPEC-059：检索方式参数（mode）

## 背景

记忆检索（事件库）与本地能力检索（Skill / MCP）目前都写死一种混合策略：
记忆侧是向量 + FTS5 的加权 RRF，能力侧是 dense + log1p(BM25) 的分数加权求和。
调用方无法按场景选择召回方式：排查关键词命中、只做语义召回、按正则精确筛选时，
只能接受混合结果，评测与调试也缺少可切换的对照组。

## 行为

两处检索入口统一接受 `mode` 参数。记忆侧取值为
`hybrid` / `semantic` / `bm25` / `regex` / `date`，能力侧为前四个；
默认 `hybrid`（保持现有行为）。非法值回退 `hybrid`。

- `hybrid`：记忆侧维持加权 RRF（向量权重 0.5、k=10），对外 `score` 仍是向量余弦；
  能力侧维持 dense + log1p(BM25) * 0.03。默认路径与改动前逐条一致。
- `semantic`：只用向量召回。记忆侧没有向量能力时返回空，不静默回退 FTS；
  能力侧只返回 dense 分数。
- `bm25`：只用文本召回。记忆侧走 FTS5（AND 零结果时 OR 降级），`score` 为 `None`；
  能力侧返回 BM25 原始分。该模式下 `min_score` 不生效。
- `regex`：查询词按 Python 正则解释，忽略大小写。记忆侧扫描最近 `1000` 条事件，
  匹配 `content` 或 `remark`，`score` 为 `None`；
  能力侧匹配检索语料的文档文本，`score` 固定为 `1.0`，结果顺序保持语料顺序。
  正则非法或长度超过 `200` 时不抛异常：记忆侧返回空，能力侧返回 warning。
  `min_score` 在正则模式下不生效。
- `date`（仅记忆侧）：把查询词当作日期（`YYYY-MM-DD`）或日期+分钟
  （`YYYY-MM-DD HH:MM`，也接受 `T` 分隔），列出当天截至该分钟（含该分钟）的事件。
  日期非法时返回空；`min_score` 不生效。原 `query.date` 字段取消，统一由
  `mode=date` + `prompt=日期` 表达。

`Memo` 工具的 `query` 与 `Search` 工具新增 `mode` 字段，`GET /api/memory/search`
新增 `mode` 查询参数；web 路由忽略 `mode`。

## 验收标准

- [ ] AC-1：记忆检索 `mode=hybrid`（含省略参数）的候选、顺序、`score` 与改动前一致。
- [ ] AC-2：记忆检索 `mode=semantic` 只返回向量命中；无向量能力时返回空且不回落 FTS。
- [ ] AC-3：记忆检索 `mode=bm25` 只返回 FTS 命中，`score is None`，`min_score` 被忽略。
- [ ] AC-4：记忆检索 `mode=regex` 按正则匹配正文/备注；非法或超长正则返回空。
- [ ] AC-5：能力检索 `mode=semantic` 只用 dense，`mode=bm25` 只用 BM25，两者结果可区分。
- [ ] AC-6：能力检索 `mode=regex` 按正则过滤且 `score=1.0`；bm25/regex 不应用 `min_score`；
      非法正则返回 warning 而非异常；web 路由忽略 `mode`。
- [ ] AC-7：`Memo.query.mode` 暴露五个枚举值、`Search.mode` 暴露四个枚举值且默认 `hybrid`；
      `GET /api/memory/search` 接受 `mode`，openapi 生成物同步。
- [ ] AC-8：非法 `mode` 回退 `hybrid`，不抛异常。
- [ ] AC-9：记忆检索 `mode=date` 把 `prompt` 当日期（可精确到分钟）并只返回当天截至该分钟的事件；非法日期返回空。

## 非目标

- 不调整 RRF 权重、BM25 分词、候选池大小与嵌入模型。
- 不给图谱库新增 BM25 索引；图谱检索不参与本次 mode 切换。
- 不把能力侧的加权求和改成 RRF（阈值 0.30 需另做评测）。
- 不引入 `regex` 等第三方库做正则超时；仅做长度上限与异常兜底。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L1 | `tests/l1/test_memory_search_modes.py` | AC-1 ~ AC-4、AC-8、AC-9 |
| L0 | `tests/l0/test_retrieval_mode.py` | AC-5、AC-6、AC-8 |
| L0 | `tests/l0/test_memo_contract.py` | AC-7 |
| L0 | `tests/l0/test_search_min_score.py` | AC-6、AC-7 |
| L1 | `tests/l1/test_api_routes_contract.py` | AC-7 |
| L3 | `scripts/check_api_docs.py` | AC-7 |

## 风险与回滚

- 默认路径必须与改动前完全一致，避免影响记忆召回与技能触发；用既有用例回归。
- 正则模式没有回溯超时，只能靠 200 字符上限和 1000 条扫描上限约束开销；
  若后续出现卡顿，优先下调扫描上限或只在评测入口开放。
- 回滚：删除 `mode` 分支即回到单一混合策略，调用方传参会被忽略。
