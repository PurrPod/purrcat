# SPEC-050 Dreaming 记忆管理员

- **状态**：实现中
- **日期**：2026-11-30
- **范围**：`src/memory/dreaming.py`、`src/memory/settings.py`、`src/server/api/memory.py`、`src/server/app.py`、`src/memory/purrmemo/client.py`、`ui/web-minimal/plugins/builtin/builtin-memory/index.html`
- **关联**：SPEC-049（events / profiles 存储）

## 1. 背景

旧记忆系统由后台 `MemoryAgent` 每 5 秒扫描 pending 目录，把 JSON 文件转换为事件、经验与图谱。
新存储改为 SQLite 的 `events` / `profiles` 后，pending 目录与常驻扫描不再需要。

新的后台整理入口是 Dreaming：由记忆管理员读取全量用户画像，按需查找会话证据，
对冲突、过时、冗余的画像做精简合并。自动执行每天最多一次，也可以由用户手动触发。

## 2. 行为

### 2.1 配置与状态

- `~/.purrcat/memory.json` 新增 `dreaming_enabled`，默认 `false`。
- 运行时状态继续写入 `_state`：
  - `last_dreaming_at`：最近一次成功完成的时间。
  - `last_dreaming_summary`：最近一次结果摘要。
- 开启自动 Dreaming 时，如果从未执行过，把当前时间写入 `last_dreaming_at` 作为每日周期起点。
- 调度器每 5 分钟检查一次；距上次执行超过 24 小时且当前未运行则触发。

### 2.2 管理员输入

- 全量注入 `profiles`，每条包含 `profile_id`、`content`、`remark`、`created_at`。
- 同时注入复用度 `< 0.1` 的事件（见 SPEC-051）。
- 告知会话根目录与结构：`session_xxx/main.json`、`meta.json`、`archives/`、`sub_*.json`。
- 告知 `remark` 中的 `session_xxx` 与目录对应。
- 只提供两个工具：
  - `FileSystem`：仅 `list`、`read`、`search`、`glob`。
  - `Memo`：仅 `add`、`update`、`delete`，且只允许操作 `profiles`。
- `Memo` 在 Dreaming 侧额外暴露 `remark` 参数，用于记录证据来源（如 `session_xxx` 或原文摘录）；
  主 Agent 及其它调用方看到的 `MEMO_TOOL_SCHEMA` 不包含该参数。
- 画像 `add/update` 必须携带 `remark`；缺失时拒绝写入。事件 `update` 仍写默认备注。
- `Memo update` 保留原 `profile_id` 与 `created_at`。
- 没有画像且没有低复用度事件时不创建模型、不调用 LLM。
- 工具调用统一走 `src.tool.utils.route.dispatch_tool`，复用输出上限与超长落盘；
  单次工具结果再限制为 6000 token，管理员总上下文预算 300k token。

### 2.3 API

- `GET /api/memory/dreaming`：返回 `enabled`、`running`、`cancelling`、`last_dreaming_at`、`last_summary`、`next_due_at`。
- `PUT /api/memory/dreaming`：`{"enabled": true|false}`。
- `POST /api/memory/dreaming/run`：手动触发；运行中返回 409。
- `POST /api/memory/dreaming/cancel`：请求中止当前运行；未运行时返回 409。
- 自动开关关闭时，手动触发仍然可用。

### 2.4 中止运行

- 每次运行创建独立 `threading.Event`；`cancel` 只置位当前事件，不杀死线程。
- 管理员在每轮模型调用前、每次工具执行前检查取消信号，命中后立即结束循环。
- `model.chat` 按签名决定是否传入 `cancel_event`，兼容不支持该参数的测试替身；
  真实模型在重试退避中收到信号会抛 `InterruptedError`，同样按取消处理。
- 取消后写入 `last_dreaming_at` 与 `last_dreaming_summary="Dreaming 已取消"`，
  避免调度器立即重试；状态同时把 `running` 置回 false。

### 2.5 旧轮询下线

- `PurrMemoClient` 不再启动 `MemoryAgent`，pending 目录的五秒扫描停止。
- 旧 `MemoryAgent` 类与既有测试保留，用于兼容，但不再由客户端自动启动。

## 3. 验收

- AC-1：`dreaming_enabled` 默认为 false，非法类型被拒绝。
- AC-2：提示词包含全部画像 id / content / remark 与会话根目录。
- AC-3：管理员只拿到受限的 FileSystem 与 Memo schema。
- AC-4：管理员可通过 Memo 更新画像，保留 id 与 created_at，remark 为 `dreaming 整理`。
- AC-5：无画像时不调用模型，仍记录 last_dreaming_at。
- AC-6：`PurrMemoClient(auto_start=True)` 不再启动后台扫描线程。
- AC-7：取消后不再执行后续工具调用，摘要为 `Dreaming 已取消`。
- AC-8：取消事件已置位时，管理员不调用模型直接返回。
- AC-9：`remark` 只出现在 Dreaming 的 Memo schema；画像 add/update 会把它写入备注。
