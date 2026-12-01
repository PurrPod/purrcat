# SPEC-057：Task 派发单元统一为 executor（worker / worker-team）

## 背景

`Task` 只能用 `graph_name` 派发，agentloop 只是聊天范式，无法作为后台单元直接派发。内置 `default` 图本质上是「一个 agent_loop 节点 + 输入输出」的壳，和 agentloop 表达同一件事却要维护两套写法；同时 `Task.__init__` 先按图名读 `GRAPHS_DIR`，内存合成的图无法续跑（会在 reload 时出现「有图无节点」并被误判为完成）。

本 spec 把派发层统一为 `executor`：既可以是 graph（`worker-team`），也可以是 agentloop（`worker`）。执行引擎仍是现有 DAG 引擎，只在「解析图定义」处按 kind 分流。

## 行为

### 1. AgentLoop 配置字段

- 顶层新增 `enable`：取值 `main` / `worker`，可以是单值或数组（如 `[main, worker]`）；缺省按 `main` 处理。
- 顶层新增 `model`：可选模型名，须存在于 task 段模型清单；缺省使用 task 段默认模型。
- `/api/paradigms` 与会话热切换只列出 `enable` 含 `main` 的 YAML。
- `Task` 的 worker 列表只列出 `enable` 含 `worker` 的 YAML。
- `enable: worker` 的 agentloop 不出现在主聊天范式列表，也无法被会话切换选中。

### 2. Task 工具契约

- 参数 `graph_name` 更名为 `executor`，可传 graph 名或 agentloop 名。
- 新增 `worker_kind`：`worker`（agentloop）或 `worker-team`（graph）。
- `action="list_graphs"` 更名为 `list_workers`，返回两类来源的合并列表；展示标签由 kind 派生：`[worker] name` / `[worker-team] name`，不落字段。
- `action="add"`：`executor` 省略时使用内置 `default_worker`；`inputs` 按解析出的 schema 校验，worker 只接受 `prompt`。
- executor 未知、或同名同时存在于两类且未指定 `worker_kind` 时，返回明确错误并列出可用项。

### 3. 解析与内存合成

- `worker-team`：从 `GRAPHS_DIR/<executor>/graph.json` 读取，行为与现状一致。
- `worker`：读取 `PARADIGMS_DIR/<executor>.yaml`，校验 `enable` 含 `worker`，在内存合成图：
  - `nd_worker_input`（`task_input`，`global_vars=[prompt: required]`）
  - `nd_worker_card`（`message_card_builder`）
  - `nd_worker_spec`（`string`，值为该 YAML 原文）
  - `nd_worker_agent`（`agent_loop`）
  - `nd_worker_out`（`task_output`，`target_vars=[reply]`）
  - 连线与现有 `default` 图一致；`global_schema` 只有 `prompt`；`core` 取 `model` 或 task 段默认模型。
- 合成图只存在于内存与任务快照，不在 `GRAPHS_DIR` 写任何文件。

### 4. 持久化与恢复

- `meta.json` 记录 `executor`、`worker_kind`、`core`，并继续保存解析后的完整 `graph`。
- 任务加载优先使用 `meta.json` 中的图快照；worker 不依赖 `GRAPHS_DIR` 文件存在。
- 从快照恢复后必须重建节点实例，保证续跑可用；节点记忆继续使用 `nodes/<node_id>/memory.jsonl`，合成图的节点 id 固定，续跑自然接上。
- 旧任务只有 `graph_name`：读取时视为 `executor`，`worker_kind` 回落 `worker-team`。

### 5. 内置内容收敛

- 新增内置 agentloop `default_worker`（`enable: worker`），承接现有 `default` 图的提示词契约（有 spec 按 spec 执行并回写进度，无 spec 直接执行，结束写 `summary.txt`）。
- 删除内置 `default` 图；`Task` 省略 `executor` 时使用 `default_worker`。
- `skill_eval` 图仍作为内置 `worker-team`，不受影响。

### 6. HTTP 与调用方

- `POST /api/tasks/run` 接收 `executor` 与 `worker_kind`；不再接收 `graph_name`。
- 新增 `GET /api/workers`：合并返回 `{kind, name, description, model, schema}`，供任务面板与 note 插件使用。
- 任务列表与状态返回 `executor`、`worker_kind`，并保留解析后的 `graph`。
- ACP `_purrcat/launch_task` 与 note 插件改为传 `executor` + `worker_kind`。

### 7. 展示

- 任务面板、任务列表与 Agent 工具输出用 kind 派生 `[worker]` / `[worker-team]` 标签。
- worker 任务可只展示进度、日志与总结；单节点图仍可渲染画布。

## 验收标准

- [ ] AC-1：`enable` 缺省为 `main`；聊天范式列表只含 `main`，`list_workers` 只含 `worker`，两类互不混入。
- [ ] AC-2：`list_workers` 合并 graph 与 agentloop，标签由 kind 派生，不写任何 label 字段。
- [ ] AC-3：worker 合成图的节点 id、连线、`global_schema`（仅 `prompt`）与上文一致，且不写入 `GRAPHS_DIR`。
- [ ] AC-4：`worker-team` 解析与原 graph 路径完全一致，既有图行为不变。
- [ ] AC-5：worker 的 `model` 解析为图 `core`；模型不存在时派发前报错；缺省使用 task 段默认模型。
- [ ] AC-6：worker 任务重启后可从 `meta.json` 快照恢复并重建节点实例，续跑复用原 `memory.jsonl`，不依赖 `GRAPHS_DIR`。
- [ ] AC-7：内置 `default` 图被 `default_worker` 取代；省略 `executor` 时派发到 `default_worker`；`skill_eval` 不受影响。
- [ ] AC-8：`/api/tasks/run`、`/api/workers`、ACP `launch_task` 与 note 插件使用 `executor` + `worker_kind`。
- [ ] AC-9：未知 executor、或跨类同名且未指定 `worker_kind` 时返回可读错误并列出可用项。
- [ ] AC-10：旧任务 `graph_name` 可正常加载，按 `worker-team` 处理。

## 非目标

- 不改 DAG 调度、节点类型、信封协议与 worker-team 内部语义。
- 不做进程重启后的自动续跑；仍需注入或重置触发引擎。
- 不恢复跨重启的排队 `force_push`，steer 仍只在进程存活期有效。
- 不把 graph 节点内联的 agentloop 全部改为引用 worker（可后续单独做）。
- 不新增图形化 worker 编辑器。
- 不在代码中保留 `graph_name` 入参别名分支（仅旧任务数据读取兼容）。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_worker_executor.py` | AC-1 ~ AC-5、AC-9 |
| L0 | `tests/l0/test_worker_resume.py` | AC-6 |
| L0 | `tests/l0/test_default_worker_agentloop.py` | AC-7 |
| L1 | `tests/l1/test_api_workers.py` | AC-8、AC-10 |
| L3 | `tests/l3/test_executor_contract.py` | 参数与路由契约静态校验 |

## 风险与回滚

- 改名波及 Task 工具、`/api/tasks/run`、ACP、note 插件、任务面板、文档与现有 graph/task 测试；`SPEC-027`、`SPEC-037`、`SPEC-040` 相关用例需同步改写。
- 旧任务只读兼容：读 `graph_name` 视作 `executor`，不回写旧字段；新任务只写新字段。
- 删除内置 `default` 图会影响其模板与守护测试，需同一次改动内替换为 `default_worker`。
- 回滚：切回主分支即可；用户目录中已生成的任务快照按新字段读取，不回滚数据。
