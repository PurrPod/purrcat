# SPEC-048：后台任务派发来源字段

## 背景

后台 `Task` 只记录名称、图与输入，无法区分任务由谁派发。前端面板、Agent 工具、Sensor、技能评测都会创建任务，排查与展示时只能靠任务名猜测来源。

## 行为

- `Task` 新增 `source` 字段，取值为 `user` / `ui:<plugin_id>` / `agent` / `sensor` / `evolve` / `system`。
- 各派发入口写入对应来源：
  - `POST /api/tasks/run` 未传 `plugin_id` → `user`
  - `POST /api/tasks/run` 传 `plugin_id=<id>`（UI 插件）→ `ui:<id>`
  - Task 工具 `add` → `agent`
  - Sensor 经 ACP `_purrcat/launch_task` → `sensor`
  - 技能评测 / 进化 → `evolve`
  - 内部兜底与旧任务 → `system`
- `source` 写入 checkpoint `meta.json`；任务从磁盘复活时沿用原值。
- `GET /api/tasks` 的列表项新增 `source` 字段；旧格式与旧 meta 缺失该字段时返回 `system`。

## 验收标准

- [ ] AC-1：`Task` 保存 meta 时写入 `source`，空值或未传时回落到 `system`。
- [ ] AC-2：任务列表（活跃与休眠）返回 `source`；旧任务回落到 `system`。
- [ ] AC-3：四类派发入口分别显式写入 `user` / `agent` / `sensor` / `evolve`。
- [ ] AC-4：UI 插件经 `/api/tasks/run` 传 `plugin_id` 时来源记为 `ui:<plugin_id>`，不传时回落 `user`。
- [ ] AC-4：从 checkpoint 复活任务时保留原 `source`。

## 非目标

- 不新增按来源过滤的列表接口参数。
- 前台后台任务列表暂不展示来源标签。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_harness_process_flow.py` | AC-1、AC-4 |
| L0 | `tests/l0/test_task_store.py` | AC-2 |
| L3 | `tests/l3/test_task_source_contract.py` | AC-3 |

## 风险与回滚

- 旧任务 meta 无 `source`，读取侧统一回落 `system`，不影响加载。
- 回滚：删除字段与写入点，列表项不再返回该键。
