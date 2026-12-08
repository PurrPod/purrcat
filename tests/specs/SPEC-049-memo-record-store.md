# SPEC-049 Memo 事件/画像存储与工具契约

- **状态**：实现中
- **日期**：2026-11-30
- **范围**：`src/memory/store.py`、`src/memory/search.py`、`src/memory/__init__.py`、`src/tool/memo/`、`src/agent/memory_ops.py`、`src/agent/compression.py`
- **关联**：SPEC-050（Dreaming 管理员）

## 1. 背景

旧 Memo 的 `add` 依赖模型填写 `memo_data`，包含 `time`、`event`、`work_exp`、`user_profile`、`cognition`，
经 pending JSON 与后台 worker 间接落库。字段、来源、去重与检索通道都不统一。

新设计把长期记忆收敛为两类记录：

- `events`：客观事件，参与 FTS + 向量检索。
- `profiles`：用户画像，只做全量读取，不建 FTS、不进向量、不参与检索。

Memo 的职责变成：只接收 `type` 与 `content`，其余字段全部由系统生成。

## 2. 行为

### 2.1 存储

- 新 SQLite 文件 `~/.purrcat/data/memory/memory.db`（旧 `events.db` / `experiences.db` 不读写）。
- `events(event_id, content UNIQUE, content_hash UNIQUE, remark, created_at)`；
  `events_fts(event_id UNINDEXED, tokens, tokenize='unicode61')`。
  （`reuse_score` / `reuse_updated_at` 见 SPEC-051。）
- `profiles(profile_id, content UNIQUE, content_hash UNIQUE, remark, created_at)`，无 FTS、无向量。
- `event_id = evt_<md5(content)>`，`profile_id = prf_<md5(content)>`。
- `remark = 来源于 session_<session_id>`；无 session 时为 `来源于 session_unknown`。
- `created_at` 为写入时刻。
- 重复 `content` / `content_hash` 直接跳过，不新增、不覆盖已有 `remark`。
- 事件写入同一事务写主表、FTS 与 `index_outbox(upsert)`；删除写 `index_outbox(delete)`。

### 2.2 检索

- `search_events` 只检索 `events`。
- FTS 使用 jieba 分词；有向量能力时与 Chroma 事件向量做 RRF，结果回 SQLite 取正文，SQLite 不存在的 id 丢弃。
- FTS 命中优先：即使该事件向量分数偏低或尚未索引，也不因向量阈值被丢弃；阈值只过滤向量独有结果。
- `date` 过滤按 `created_at` 落在当天。
- 无向量能力或查询编码失败时退回 FTS。

### 2.3 Memo 工具

- `action` 仅允许 `add`、`search`、`delete`、`compact`、`get_budget`。
- `add` 必填 `type`（`event` / `user_profile` / `short_term`）与 `content`；
  `content` 支持单条字符串或字符串数组，数组按顺序逐条处理。
- `short_term` 不写长期库，仅确认；由 Agent 缓存到上下文。
- `event` 除写入长期库外，也追加到 `memo.json` 滚动缓存，供 `@MEMO` 直接注入。
- `search` 无 `query` 时返回最近三次缓存；有 `query` 时只搜事件。
- `delete` 必填 `record_id`，按 `evt_` / `prf_` 前缀删除。
- 用户在界面上修改正文后，`remark` 自动改为 `用户手动修改`，`record_id` 与 `created_at` 不变。
- 旧 `memo_data`、`experience_id`、`reinforce`、`replace` 不再接受。

## 3. 验收标准

- [ ] AC-1：`event` / `user_profile` 写入后系统生成 id、content_hash、remark、created_at。
- [ ] AC-2：重复 content 跳过，已有 remark 不被覆盖。
- [ ] AC-3：`search` 只返回 events；profiles 内容不会出现在检索结果。
- [ ] AC-4：`delete` 可按 record_id 删除 events 与 profiles。
- [ ] AC-5：`short_term` 不写入 events / profiles。
- [ ] AC-6：`compact` 与 `get_budget` 行为不变。
- [ ] AC-7：旧 action 与 `memo_data` 参数被拒绝并给出明确错误。
- [ ] AC-8：profiles 全量按 created_at 升序拼接，供 `@MEMORY` 使用。
- [ ] AC-9：events 中文 FTS 可命中，且写入 outbox。
- [ ] AC-10：`maybe_update_memo` 把 `type=short_term` 与 `type=event` 都写入缓存（字符串或列表原样保存）。
- [ ] AC-11：FTS 明确命中、但向量分数低于默认拒识阈值时，该事件仍出现在结果中。
- [ ] AC-11：`content` 可传字符串数组，逐条写入并汇总新增/跳过数量。

## 4. 非目标

- ~~`@MEMORY` 钩子改为读取 profiles~~（已完成）。
- ~~删除旧经验库、图谱、MEMORY.md 与旧 API/UI~~（已完成）。
- project_memory 规则与 dreaming 管理员。

## 5. 测试矩阵

| 层级 | 位置 | 覆盖 |
| --- | --- | --- |
| L0 | `tests/l0/test_memo_contract.py` | AC-5、AC-6、AC-7、AC-10 |
| L1 | `tests/l1/test_memo_record_store.py` | AC-1 ~ AC-4、AC-8、AC-9 |
| L0 | `tests/l0/test_agent_tool_calls.py` | Memo 注入 session_id |
| L0 | `tests/l0/test_agent_compression.py` | short_term / event 缓存与压缩指令 |

## 6. 风险与回滚

- 新库文件独立，回滚只需删除 `memory.db` 并恢复旧代码；旧库不受影响。
- 向量索引延迟由 outbox 兜底；FTS 保证无向量时仍可检索。
- profiles 不进检索通道，避免画像内容污染事件结果。
