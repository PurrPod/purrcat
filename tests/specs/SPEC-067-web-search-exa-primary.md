# SPEC-067：Web 搜索改为 Exa 免费 MCP 为主、Bing 兜底

## 背景

`Search(route="web")` 目前只用 curl_cffi 抓取 Bing 结果页。Bing 对国内直连返回“国内”索引，
多实体查询会被塌缩为首个词的命中，结果质量不稳定。Exa 提供无需 API Key 的免费远程 MCP
（`web_search_exa`），返回带标题、URL、发布时间、作者与 highlights 的结构化文本，更适合作为默认检索源。

## 行为

`Search(route="web")` 先调用 Exa 免费 MCP；当 Exa 限流、网络不可达、协议异常或没有有效结果时，
再回退到现有 Bing 抓取。对外结果结构不变：`query` / `results[title,url,snippet]` / `hint`。

- Exa 请求使用 JSON-RPC `tools/call`，工具名 `web_search_exa`，参数 `query` 与 `numResults`。
- 响应按 SSE `data:` 行解析；工具返回 `isError` 或 JSON-RPC error 时视为失败并回退。
- Exa 文本中的 `Title:` / `URL:` 组成结果，`Highlights:` 段落作为 `snippet`；
  非 http(s) URL、空标题与重复 URL 会被丢弃，条数受 `topk` 限制。
- `snippet` 先压缩空白，再截断到约 160 字符，优先在句末断开；
  Exa 与 Bing 共用该规则，避免整段正文进入上下文。
- 两条路径都先直连，失败后经探测到的本地代理重试；代理探测逻辑保持不变。
- 只有 Exa 与 Bing 都失败时，才向调用方返回带 Exa 失败原因的 warning。

## 验收标准

- [ ] AC-1：`Search(route="web")` 的返回结构保持 `query` / `results[title,url,snippet]` / `hint`。
- [ ] AC-2：Exa 请求体为 `tools/call` + `web_search_exa` + `query` / `numResults`。
- [ ] AC-3：Exa SSE 文本可解析出 title/url，`Highlights` 进入 snippet；非法 URL 与重复 URL 被过滤，
      结果数不超过 `topk`；超长 snippet 截断到约 160 字符并在句末断开。
- [ ] AC-4：Exa 成功时不调用 Bing；Exa 失败或为空时回退 Bing，且不把 Exa 错误暴露为搜索失败。
- [ ] AC-5：Exa 与 Bing 都失败时返回 warning，错误信息包含 Exa 失败原因。
- [ ] AC-6：Exa 与 Bing 均按“先直连、后本地代理”的顺序尝试。

## 非目标

- 不引入 Exa API Key、Tavily、DeepSeek 等其他搜索提供方。
- 不新增搜索提供方配置项或设置页。
- 不改变 Fetch 工具的正文抓取实现。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_web_search_parse.py` | AC-2 ~ AC-6 |
| L0 | `tests/l0/test_search_min_score.py` | AC-1（web 路由返回结构） |

## 风险与回滚

- 免费 MCP 有速率限制，高峰期可能频繁回退 Bing；回退路径保留原有代理重试，可用性不受影响。
- Exa 与 Bing 均需访问境外服务，国内网络下可能需要本地代理，最坏情况会在两次超时后才返回。
- 回滚：删除 Exa 请求与解析分支，`web_search` 直接调用 `_bing_search` 即可恢复旧行为。
