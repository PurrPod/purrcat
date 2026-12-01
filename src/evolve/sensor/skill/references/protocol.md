# Sensor 协议参考（JSON-RPC 2.0 over stdio）

## 会话规则

stdio sensor **固定当前活跃会话**：宿主 stdio 桥会在你发 `session/new` 时无条件改写 `_meta`
注入 follow 标记（网关本身的默认值是「新开会话」，别自己传这个标记）。你无需（也不应）
实现任何会话切换逻辑。

注入到会话的事件统一为 `type="user"`，并带 `source="sensor:<你的名字>"` 供前端显示来源；
正文仍会以 `[<你的名字>]` 开头，让 Agent 知道该往哪个渠道回复。这两项由网关写入，你无需处理。

## 出向（stdout → 网关）

握手（启动后立即顺序发出，id 1/2）：

```json
{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "<name>"}}}
{"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"clientInfo": {"name": "<name>"}}}
```

注入外部事件（sessionId 用 session/new 响应回传的值）：

```json
{"jsonrpc": "2.0", "id": 3, "method": "session/prompt", "params": {"sessionId": "<sid>", "prompt": [{"type": "text", "text": "[<name> 收到用户消息] 你好"}]}}
```

prompt 响应不会立即返回——Agent 跑完当前轮次后网关才回 `{"stopReason": "end_turn"}`。
连发多条 prompt 无需自行排队——网关按序处理，stopReason 也会按 FIFO 逐条回填，
因此**不要在等 stopReason 的同时阻塞你的事件监听**（prompt 全部 fire-and-forget 即可）。

取消当前轮次（用户说「停下」等场景；通知无 id，网关不回响应）：

```json
{"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": "<sid>"}}
```

被取消的 prompt 会收到 `{"stopReason": "cancelled"}`。

触发后台任务图谱（时钟类 sensor 专用，无需等 Agent 应答的自动化触发；
available 检查 initialize 响应的 `agentCapabilities._meta.purrcat.dev.launch_task`）：

```json
{"jsonrpc": "2.0", "id": 4, "method": "_purrcat/launch_task", "params": {"executor": "my_graph", "worker_kind": "worker-team", "inputs": {"key": "value"}, "title": "任务标题"}}
```

上传文件给 Agent（content_b64 为 base64 编码的原始字节，单文件 ≤ 20MB；
网关落盘到 `/agent_vm/sensor/files/<name>/` 并在响应中返回沙盒路径，
**拿到路径后请再用 session/prompt 告知 Agent**，如
`[<name> Sensor 收到文件] {path} ({mime}, {size})`）：

```json
{"jsonrpc": "2.0", "id": 4, "method": "_purrcat/upload_file", "params": {"name": "photo.jpg", "mime": "image/jpeg", "content_b64": "..."}}
```

## 入向（stdin ← 网关）

Agent 文本回复（agent_message_chunk 逐条到达；消息级粒度——
一条事件即一条完整 assistant 消息，一个轮次可能有多条；
messageId 每条唯一，变化即新消息边界）：

```json
{"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "<sid>", "update": {"sessionUpdate": "agent_message_chunk", "messageId": "msg_1", "content": {"type": "text", "text": "回复内容"}}}}
```

其他 update 类型见下方词汇总表（受 tool_detail 配置控制是否下发）。

Agent 发的文件（Agent 消息里含本地文件链接时网关自动追加）：

```json
{"jsonrpc": "2.0", "method": "_purrcat/file", "params": {"name": "a.png", "mime": "image/png", "size": 11, "content_b64": "..."}}
```

你需 base64 解码后自行发送到外部渠道。若渠道 API 是「先上传换 key 再发消息」两段式（如飞书），
请在后台线程完成，**严禁阻塞 stdin 读取循环**。

还有 request 的响应（`{"id": ..., "result": ...}`）——按 id 匹配你发出的请求。

## 词汇总表

**sessionUpdate 值**（`session/update` 的 `update.sessionUpdate` 字段）——ACP 标准词汇：

| 词汇 | 说明 | tool_detail=false 时 |
| --- | --- | --- |
| `agent_message_chunk` | Agent 文本回复。**消息级粒度**：一条事件即一条完整 assistant 消息，每条一个唯一 messageId（id 变化即新消息边界），一个轮次可能有多条。消费端建议同时容忍旧拼写 `agent_message` | ✅ 下发（唯一总是下发的词汇） |
| `agent_thought_chunk` | Agent 思考过程文本 | ❌ 过滤 |
| `tool_call` | 工具调用开始（status=pending；含 `toolCallId`/`title`/`kind`，文件类工具带 `locations`，参数对象带 `rawInput`） | ❌ 过滤 |
| `tool_call_update` | 工具状态流转（in_progress → completed/failed），content 带截断后的结果文本 | ❌ 过滤 |
| `usage_update` | token 用量（`used`=窗口已用，`size`=模型上限） | ❌ 过滤 |
| `session_info_update` | 会话元数据（updatedAt），每轮结束前同步 | ❌ 过滤 |
| `user_message_chunk` | 历史回放专用（编辑器 session/load 场景），stdio sensor 不会收到 | — |

**PurrCat 扩展词汇**（`_purrcat/` 前缀）：

| 词汇 | 方向 | 说明 |
| --- | --- | --- |
| `_purrcat/upload_file` | sensor → 网关（方法） | 上传文件给 Agent（base64，单文件 ≤ 20MB；见上方出向示例） |
| `_purrcat/launch_task` | sensor → 网关（方法） | 触发后台任务（executor：graph 或 worker agentloop；时钟类 sensor 专用，无需等 Agent 应答） |
| `_purrcat/file` | 网关 → sensor（通知） | Agent 消息提及本地文件时网关自动追加（base64，解码后自行发送到外部渠道） |
| `_purrcat/turn_end` | 网关 → sensor（通知） | 轮次终结标记（params 带 stopReason）；不消费则忽略 |
