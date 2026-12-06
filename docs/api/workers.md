# Worker `/api/workers`

> 源码：`src/server/api/workers.py` ｜ 前缀：`/api/workers` ｜ 端点：1 个

任务派发单元（executor）列表：合并 graph（`worker-team`）与 `enable: worker` 的 agentloop（`worker`），供任务面板、note 插件与主 Agent 的 `Task(action="list_workers")` 使用。展示标签由 `kind` 派生（`[worker]` / `[worker-team]`），不单独维护字段。

---

## GET `/api/workers`

返回当前所有可用 Worker。

**请求**

无请求参数。

**响应**

```json
[
  {
    "kind": "worker",
    "name": "default_worker",
    "description": "默认后台 Worker（与 default 同构）",
    "model": "openai:deepseek-v4-flash",
    "schema": {
      "prompt": {
        "type": "string",
        "required": true,
        "description": "任务简报：必须自包含，写清目标与验收要点"
      }
    }
  },
  {
    "kind": "worker-team",
    "name": "skill_eval",
    "description": "技能盲测多 Agent 协作图",
    "model": "openai:deepseek-v4-flash",
    "schema": {}
  }
]
```

- `kind`：`worker`（agentloop，单 Agent）或 `worker-team`（graph，多 Agent）。
- `name`：派发时传给 `/api/tasks/run` 的 `executor`。
- `model`：worker 取 agentloop 的 `model`（缺省为模型列表默认模型）；worker-team 取 graph 的 `core`。两者都是 `model.json` 中的模型 `id`。
- `schema`：`inputs` 校验用的参数表；worker 固定只有 `prompt`。

**示例**

```bash
curl 'http://127.0.0.1:8000/api/workers'
```
