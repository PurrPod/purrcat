# 记忆 `/api/memory`

> 源码：`src/server/api/memory.py` ｜ 前缀：`/api/memory` ｜ 端点：11 个

记忆系统接口：事件与用户画像的读取、更新与删除（`memory.db` SQLite + FTS5），事件检索，以及 Dreaming 记忆管理员的开关与触发。

---

## GET `/api/memory/events`

分页读取事件记忆，按创建时间倒序。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| offset | query | integer | 否 | 起始偏移，默认 0 |
| limit | query | integer | 否 | 每页条数，默认 20，范围 1–200 |

**响应**

```json
{
  "items": [
    {
      "event_id": "evt_a1b2c3",
      "content": "示例事件内容",
      "remark": "来源于 session_abc",
      "created_at": "2026-10-14T10:00:00",
      "reuse_score": 0.6,
      "reuse_updated_at": "2026-10-14T10:00:00"
    }
  ],
  "total": 1,
  "offset": 0,
  "limit": 20
}
```

读取异常时返回空列表与 `total: 0`。

**示例**

```bash
curl 'http://127.0.0.1:8000/api/memory/events?offset=0&limit=20'
```

---

## GET `/api/memory/profiles`

分页读取用户画像，按创建时间倒序。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| offset | query | integer | 否 | 起始偏移，默认 0 |
| limit | query | integer | 否 | 每页条数，默认 20，范围 1–200 |

**响应**

```json
{
  "items": [
    {
      "profile_id": "prf_a1b2c3",
      "content": "用户喜欢蓝色",
      "remark": "来源于 session_abc",
      "created_at": "2026-10-14T10:00:00"
    }
  ],
  "total": 1,
  "offset": 0,
  "limit": 20
}
```

---

## PUT `/api/memory/events/{event_id}`

更新事件正文；ID、来源与创建时间保持不变。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| event_id | path | string | 是 | 事件 ID |
| content | body | string | 是 | 新正文 |

**响应**

```json
{ "status": "success", "item": { "event_id": "evt_a1b2c3", "content": "新正文" } }
```

内容为空或与其它事件重复返回 400，事件不存在返回 404。

---

## PUT `/api/memory/profiles/{profile_id}`

更新画像正文；ID、来源与创建时间保持不变。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| profile_id | path | string | 是 | 画像 ID |
| content | body | string | 是 | 新正文 |

**响应**

```json
{ "status": "success", "item": { "profile_id": "prf_a1b2c3", "content": "新正文" } }
```

---

## GET `/api/memory/search`

按关键词检索事件。`q` 为空时直接返回空结果；搜索异常时以文本形式返回失败原因。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| q | query | string | 否 | 搜索关键词；为空时返回 `{"result": ""}` |
| mode | query | string | 否 | 检索方式，默认 `hybrid`：`hybrid`（向量 + FTS 融合）、`semantic`（仅向量）、`bm25`（仅关键词）、`regex`（`q` 作为正则表达式）、`date`（`q` 作为 `YYYY-MM-DD` 或 `YYYY-MM-DD HH:MM`，列出当天截至该分钟的事件）；非法值回退 `hybrid` |

**响应**

```json
{ "result": "命中的记忆文本……" }
```

搜索失败时 `result` 为 `搜索失败: <原因>`。

**示例**

```bash
curl 'http://127.0.0.1:8000/api/memory/search?q=项目配置'
curl 'http://127.0.0.1:8000/api/memory/search?q=端口|失败&mode=regex'
curl 'http://127.0.0.1:8000/api/memory/search?q=2026-12-02&mode=date'
```

---

## DELETE `/api/memory/profiles/{profile_id}`

删除一条用户画像（SQLite 硬删除）。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| profile_id | path | string | 是 | 画像 ID |

**响应**

```json
{ "status": "success", "message": "画像已删除" }
```

画像不存在返回 404，其它异常返回 500。

---

## DELETE `/api/memory/events/{event_id}`

删除一条事件（SQLite + FTS5），并登记向量删除由索引器异步清理。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| event_id | path | string | 是 | 事件 ID |

**响应**

```json
{ "status": "success", "message": "事件已删除" }
```

事件不存在返回 404，其它异常返回 500。

---

## GET / PUT `/api/memory/dreaming`

读取 Dreaming 开关、运行状态与上次执行结果，或切换每日自动整理。

**请求**

PUT 请求体：

```json
{ "enabled": true }
```

**响应**

```json
{
  "enabled": true,
  "running": false,
  "cancelling": false,
  "last_dreaming_at": "2026-11-30T10:00:00",
  "last_summary": "检查 3 条，修改 1 条。",
  "next_due_at": "2026-12-01T10:00:00"
}
```

`enabled` 非法类型返回 400。

**示例**

```bash
curl 'http://127.0.0.1:8000/api/memory/dreaming'

curl -X PUT 'http://127.0.0.1:8000/api/memory/dreaming' \
  -H 'Content-Type: application/json' \
  -d '{"enabled": true}'
```

---

## POST `/api/memory/dreaming/run`

手动触发一次 Dreaming，关闭自动开关时也可用。正在运行时返回 409。

**响应**

```json
{ "started": true }
```

**示例**

```bash
curl -X POST 'http://127.0.0.1:8000/api/memory/dreaming/run'
```

---

## POST `/api/memory/dreaming/cancel`

请求中止正在运行的 Dreaming。未运行或已经进入停止流程时返回 409。

**响应**

```json
{ "cancelled": true }
```

**示例**

```bash
curl -X POST 'http://127.0.0.1:8000/api/memory/dreaming/cancel'
```
