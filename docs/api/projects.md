# 项目（会话分类器）

> 源码：`src/server/api/projects.py`、`src/agent/project_store.py` ｜ 前缀：`/api` ｜ 端点：4 个

项目是会话的归类容器：把若干会话收进同一个「文件夹」，便于按项目分组浏览。
每个项目在 `agent_vm/project_memory/<project_id>/` 下拥有一个独立的 git 文档库，新建项目时自动创建 `README.md`、`notes/`、`assets/` 与 `.gitignore` 并完成首次提交。**只有在该项目内新建会话时**，才会把文档库位置与项目记忆维护规范追加进系统提示；会话的归属在创建时确定，之后不可更改。

**README 规范**：README 是索引页，固定包含「当前进度 / 当前状态 / 踩过的坑 / 经验 / 文档索引」，
不得超过 200 行。文字内容按主题写入 `notes/` 的子文件夹，并在 README 的文档索引中登记；
图片与附件放入 `assets/`，该目录已写入 `.gitignore`，不提交。

存储位置（`data_root` 默认 `~/.purrcat`）：

```
data/projects/index.json                              项目索引（id / name / created_at / updated_at）
agent_vm/project_memory/<project_id>/                 项目记忆库（独立 git 仓库）
  README.md                                           索引页（五段结构，≤ 200 行）
  notes/                                              计划、Spec、设计、笔记等文本
  assets/                                             图片、附件等资源（gitignore）
```

会话归属写在会话自身 `meta.json` 与全局会话索引的 `project_id` 字段；缺省表示「未分类」。
默认区创建的会话永远保持未分类，项目内创建的会话也不能再移到其它项目。

---

## GET `/api/projects`

返回全部项目（按创建时间升序），附带会话数量与文档库路径。

**响应**

```json
[
  {
    "id": "project_xxx",
    "name": "网站改版",
    "created_at": "2026-11-06 10:00:00",
    "updated_at": "2026-11-06 10:05:00",
    "session_count": 3,
    "repo_path": "/home/me/.purrcat/agent_vm/project_memory/project_xxx"
  }
]
```

`repo_path` 为该项目的文档库绝对路径（前端只展示位置，不读取正文）。

**示例**

```bash
curl 'http://127.0.0.1:8000/api/projects'
```

---

## POST `/api/projects`

新建项目：在 `agent_vm/project_memory/<project_id>/` 下创建索引式 `README.md`（五段结构，≤ 200 行）、`notes/`、`assets/` 与 `.gitignore`，初始化 git 仓库并提交初始版本，然后写入索引。

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `name` | body | string | 是 | 项目名称（去空白后不能为空） |

**响应**

```json
{
  "id": "project_xxx",
  "name": "网站改版",
  "created_at": "2026-11-06 10:00:00",
  "updated_at": "2026-11-06 10:00:00",
  "session_count": 0
}
```

名称为空时返回 `400`。未安装 git 时目录照常创建，仅跳过仓库初始化。

**示例**

```bash
curl -X POST 'http://127.0.0.1:8000/api/projects' -H 'Content-Type: application/json' -d '{"name":"网站改版"}'
```

---

## PUT `/api/projects/{project_id}`

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `project_id` | path | string | 是 | 项目 id |
| `name` | body | string | 否 | 新项目名称（不能为空） |

**响应**

```json
{
  "id": "project_xxx",
  "name": "网站改版",
  "created_at": "2026-11-06 10:00:00",
  "updated_at": "2026-11-06 10:06:00",
  "session_count": 3,
  "repo_path": "/home/me/.purrcat/agent_vm/project_memory/project_xxx"
}
```

项目不存在返回 `404`；名称为空返回 `400`。

**示例**

```bash
curl -X PUT 'http://127.0.0.1:8000/api/projects/project_xxx' -H 'Content-Type: application/json' -d '{"name":"网站改版"}'
```

---

## DELETE `/api/projects/{project_id}`

删除项目。删除时由调用方选择如何处理项目内会话：

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| `project_id` | path | string | 是 | 项目 id |
| `delete_sessions` | query | boolean | 否 | 默认 `false` |

- `delete_sessions=false`：会话保留，仅解除归属（回到「未分类」），`deleted_sessions` 为 `0`。
- `delete_sessions=true`：连同项目内全部会话一起删除。若其中包含 Agent 当前活跃会话，返回 `400`，需先切换到其它会话；个别会话删除失败时返回 `500` 且项目保留（可重试）。

两种方式都会同时删除项目的文档库目录。

**响应**

```json
{ "status": "ok", "deleted_sessions": 3 }
```

项目不存在返回 `404`。

**示例**

```bash
curl -X DELETE 'http://127.0.0.1:8000/api/projects/project_xxx'
curl -X DELETE 'http://127.0.0.1:8000/api/projects/project_xxx?delete_sessions=true'
```
