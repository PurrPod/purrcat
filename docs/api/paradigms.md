# 范式 `/api/paradigms`

> 源码：`src/server/api/paradigms.py` ｜ 前缀：`/api/paradigms` ｜ 端点：6 个

AgentLoop（paradigm）配置文件管理接口。所有配置存放于 `~/.purrcat/paradigms/` 下，一个文件一个 loop：`default.yaml` 为系统默认 Agent Loop（启动时自动与随包模板同步，不允许修改），其它文件为可切换编辑的备选 loop。

**约定**

- `{name}` 均为不带 `.yaml` 后缀的文件名。
- `POST` 会整体覆盖写回，天然承担「新建」与「保存」两种语义；`default` 除外。
- `.pinned` 记录新建会话优先使用的 AgentLoop，仅后端读写。

---

## GET `/api/paradigms`

列出 paradigms 目录下可作为聊天范式的文件（`enable` 含 `main`；缺省视为 `main`）。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |

**响应**

```json
{
  "default": "default",
  "pinned": "coding",
  "files": [
    { "name": "default", "is_default": true, "pinned": false, "description": "default system loop" },
    { "name": "coding", "is_default": false, "pinned": true, "description": "代码任务专用循环" }
  ]
}
```

`default` 为默认范式的 base 名；`pinned` 为新建会话优先使用的范式（未设置时为空串）；`files` 默认列出目录下 `enable` 含 `main` 的 `.yaml` 文件（默认文件排在首位）；`description` 取 YAML 顶层字段，缺省为空串。列出前会确保默认 `default.yaml` 与随包模板一致。

**查询参数**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| include_workers | query | bool | 否 | 为 `true` 时额外列出 `enable` 仅含 `worker` 的后台 AgentLoop（如内置 `default_worker`、`visual_worker`），供插件管理编辑；聊天范式选择保持默认过滤 |

**示例**

```bash
curl 'http://127.0.0.1:8000/api/paradigms'
curl 'http://127.0.0.1:8000/api/paradigms?include_workers=true'
```

---

## POST `/api/paradigms/pin`

固定/取消固定新建会话优先使用的 AgentLoop。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| name | body | string | 是 | 要固定的范式名；空串或 `default` 表示取消固定 |

**响应**

```json
{ "ok": true, "pinned": "coding" }
```

`pinned` 为当前固定项，取消后为空串。范式不存在返回 `400`。

**示例**

```bash
curl -X POST 'http://127.0.0.1:8000/api/paradigms/pin' \
  -H 'Content-Type: application/json' -d '{"name": "coding"}'
```

---

## POST `/api/paradigms/reset`

把默认 `default.yaml` 覆盖为随包模板 `src/agent/system_rules/default.yaml`，用于「恢复默认」。同目录下其它自定义 loop 不受影响。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |

**响应**

```json
{
  "ok": true,
  "name": "default",
  "path": "/abs/path/paradigms/default.yaml"
}
```

**示例**

```bash
curl -X POST 'http://127.0.0.1:8000/api/paradigms/reset'
```

---

## GET `/api/paradigms/{name}`

读取某个 paradigm 的完整结构化内容（含 hooks）。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| name | path | string | 是 | paradigm 名称（不含 `.yaml`） |

**响应**

```json
{
  "name": "default",
  "data": {}
}
```

`data` 为该 YAML 解析后的完整 dict（顶层元信息 + `hooks`）。文件不存在返回 `404`；名称不合法或 YAML 解析失败返回 `400`。

**示例**

```bash
curl 'http://127.0.0.1:8000/api/paradigms/default'
```

---

## POST `/api/paradigms/{name}`

整体写回（新建 / 保存同一接口）。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| name | path | string | 是 | paradigm 名称（不含 `.yaml`） |
| data | body | object | 是 | 要写入的 YAML 对象，需置于 `{ "data": {...} }` 中 |

**响应**

```json
{
  "ok": true,
  "name": "coding",
  "path": "/abs/path/paradigms/coding.yaml"
}
```

`data` 非对象或名称不合法时返回 `400`；保存 `default` 返回 `400`（系统维护，启动时自动同步模板）。写出采用 `sort_keys=False` 以保留键顺序。

**示例**

```bash
curl -X POST 'http://127.0.0.1:8000/api/paradigms/coding' \
  -H 'Content-Type: application/json' \
  -d '{"data": {"name": "coding", "hooks": {}}}'
```

---

## DELETE `/api/paradigms/{name}`

删除指定 paradigm（默认 `default.yaml` 除外）。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| name | path | string | 是 | paradigm 名称（不含 `.yaml`） |

**响应**

```json
{
  "ok": true,
  "name": "coding"
}
```

尝试删除默认 `default`（旧名 `PARADIGM` 仍受保护）或名称不合法时返回 `400`。

**示例**

```bash
curl -X DELETE 'http://127.0.0.1:8000/api/paradigms/coding'
```
