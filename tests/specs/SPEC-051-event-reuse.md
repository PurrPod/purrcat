# SPEC-051 事件复用度

- **状态**：实现中
- **日期**：2026-11-30
- **范围**：`src/memory/reuse.py`、`src/memory/store.py`、`src/memory/search.py`、`src/memory/dreaming.py`
- **关联**：SPEC-049（事件/画像存储）、SPEC-050（Dreaming）

## 1. 背景

事件需要一条可衰减的“复用度”：新事件初始 0.6，被检索命中后提升；
长期无人检索时逐渐衰减，约 90 天归零。Dreaming 管理员据此清理低价值事件。

## 2. 行为

### 2.1 存储

- `events` 新增：
  - `reuse_score REAL NOT NULL DEFAULT 0.6`：最近一次结算后的复用度基线。
  - `reuse_updated_at TEXT`：基线锚点；新事件等于 `created_at`。
- 旧库启动时自动 `ALTER TABLE` 补列，并用 `created_at` 回填锚点。
- API 返回的 `reuse_score` 是当前有效值，不是数据库基线。

### 2.2 曲线

- 有效复用度：`base * (1 - days / 90) ** 2`，`days` 从 `reuse_updated_at` 起算。
- 第 0 天为 `base`，第 45 天为 `base / 4`，第 90 天为 0；曲线先快后慢。
- 被检索命中：先按曲线结算，再加 `0.1`，上限 1.0，锚点更新为当前时间。
- 检索命中包括 `search_events` 返回的最终结果；最近事件列表不算检索。

### 2.3 Dreaming

- 管理员输入除全量画像外，还注入有效复用度 `< 0.1` 的事件，最多 100 条，按复用度升序。
- 事件无保留价值时 `Memo(action="delete", record_id="evt_xxx")`。
- 事件仍有价值时改写 `content`：
  `Memo(action="update", record_id="evt_xxx", content="...")`；
  复用度重置为 0.6，`created_at` 不变，`remark` 写为 `dreaming 整理`。
- 管理员仍只持有 FileSystem（只读）与 Memo（add/update/delete）两个工具。

## 3. 验收

- AC-1：新事件复用度为 0.6，90 天未命中为 0。
- AC-2：曲线在前段下降更快，且单调不增。
- AC-3：检索命中后复用度增加并重置锚点。
- AC-4：Dreaming 能更新低复用度事件并重置为 0.6。
- AC-5：画像与低复用度事件都为空时不加载模型。
