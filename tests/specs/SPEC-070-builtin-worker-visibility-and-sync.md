# SPEC-070：内置 Worker 在插件管理可见并随包同步

## 背景

SPEC-057 起，`enable` 仅含 `worker` 的 AgentLoop 不出现在 `/api/paradigms` 列表里，避免后台
worker 混入聊天范式选择。但「插件管理 → Agent Loop」复用了同一接口，导致内置
`default_worker` / `visual_worker` 无法查看、编辑。同时内置 worker 只在缺失时播种，升级后
用户目录里的旧模板不会更新，实际生效内容与仓库模板不一致。

## 行为

- `GET /api/paradigms` 增加可选查询参数 `include_workers`（默认 `false`）：
  - 默认仍只返回 `enable` 含 `main` 的聊天范式；
  - `include_workers=true` 时追加 `enable` 仅含 `worker` 的 AgentLoop。
- 插件管理（builtin-evolve）的 AgentLoop 列表请求 `include_workers=1`；聊天栏的范式切换保持
  默认过滤。
- 内置 worker（`default_worker`、`visual_worker`）由系统维护：启动时与随包模板不一致直接覆盖，
  与 `default.yaml` 行为一致。自定义 worker 请使用其它文件名。

## 验收标准

- [ ] AC-1：`GET /api/paradigms` 不含 `default_worker` / `visual_worker`；
  `?include_workers=true` 时包含两者。
- [ ] AC-2：插件管理 AgentLoop 列表能展示并可打开两个内置 worker；聊天范式切换仍不展示。
- [ ] AC-3：用户目录中的内置 worker 被改写后，再次启动 `ensure_builtin_worker_paradigms`
  恢复为模板内容。
- [ ] AC-4：`list_paradigms()` 的默认行为、排序、`description` / `pinned` 字段不变。

## 非目标

- 不改聊天入口的 `assert_chat_paradigm` 校验，worker 仍不能作为聊天范式。
- 不改变 worker 模板内容与 `visual_worker` 的 MCP 注入。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_default_worker_agentloop.py` | AC-1、AC-3、AC-4 |
| L0 | `tests/l0/test_visual_worker_agentloop.py` | AC-3 |
| L1 | `tests/l1/test_api_paradigms_reset.py` | AC-1 |

## 风险与回滚

- 用户若手动定制过内置 worker 文件，升级时会被覆盖；需要保留请另存为其它名字。
- 回滚：移除 `include_workers` 参数与前端传参，并恢复“缺失才播种”的写入策略。
