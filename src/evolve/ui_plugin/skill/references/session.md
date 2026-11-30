# 会话 / 对话 / 项目

先读根目录 `SKILL.md` 的通信信封；本文只列 `actionId` 的 payload 与返回值。

## 消息

| actionId | payload | data |
| --- | --- | --- |
| `state.get` | 无 | 宿主群状态副本 `{activeSessionId, sessions, draft, draftParadigm, activeBranchId, ...}`（`plugins` 为 `undefined`） |
| `chat.send` | `{session_id?, message}` | 后端 `/api/chat` 的 JSON body（含 `processed_message`）；草稿会话首条消息触发系统提示词构建，并把前 10 个字作为会话名 |
| `chat.sendBatch` | `{session_id?, events: [...]}` | 后端 `/api/chat/batch` 的 JSON body（含 `processed_events`）；草稿会话按批次首条用户文本命名 |
| `chat.interrupt` | `{session_id?}` | 后端 `/api/chat/interrupt` 的 JSON body |
| `chat.traceToSkill` | `{session_id?, name, goal, is_upgrade?}` | `{status:"ok"}`（`name` / `goal` 为空会抛错） |

> 插件发起的 `chat.send` / `chat.sendBatch` 会由宿主自动附加 `source: "ui:<plugin_id>"`（取自调用方 iframe，插件无需也不能自报）。
> 事件仍以 `type:"user"` 落库（输入钩子照常触发），聊天里会显示 `ui:<plugin_id>` 来源标记；任务派发同样记录该前缀。

## 会话

| actionId | payload | data |
| --- | --- | --- |
| `sessions.list` | 无 | 会话数组（含 `project_id`、`draft`；`project_id` 空串表示未分类，`draft:true` 表示未发送草稿） |
| `sessions.new` | `{project_id?}` | `{status:"ok", draft:true, session_id}`；已落盘并进入草稿态；Agent 忙碌时 `{status:"busy"}`；`project_id` 非空表示在项目内新建并注入项目文档库位置 |
| `session.switch` | `{session_id}` | `{status:"ok"}`；忙碌且切到别的会话时 `{status:"busy"}` |
| `session.rename` | `{session_id, alias}` | `{status:"ok", alias}` |
| `session.delete` | `{session_id}` | `{status:"ok"}` |
| `session.branch` | `{session_id?, alias?}` | 后端返回的会话对象（含 `id`）；忙碌时 `{status:"busy"}` |
| `session.setDraftParadigm` | `{paradigm}` | `{status:"ok", paradigm}`；非草稿态 `{status:"noop"}` |
| `branch.select` | `{branch_id?}`（默认 `main`） | `{status:"ok"}` |

## 项目

| actionId | payload | data |
| --- | --- | --- |
| `projects.list` | 无 | 项目数组（含 `session_count`、`repo_path`） |
| `projects.create` | `{name}` | 后端创建的项目对象 |
| `projects.update` | `{project_id, name?}` | 后端返回的项目对象 |
| `projects.delete` | `{project_id, delete_sessions?}` | `{status:"ok", deleted_sessions}` |

## 待审批请求

| actionId | payload | data |
| --- | --- | --- |
| `requests.list` | 无 | 待审批请求数组 |
| `requests.resolve` | `{request_id, approved, feedback?, ignore?, duration?}` | 后端请求 JSON |
