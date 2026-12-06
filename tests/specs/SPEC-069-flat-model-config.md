# SPEC-069：平铺模型配置与 id 身份

## 背景

`model.json` 原先按 `main / task / vision` 三段、以 `sdk:model` 字符串为键。该结构无法表达同名模型的不同配置，且主 Agent、后台任务、视觉顾问各自维护一份配置。改为单一平铺 `models` 列表，以 `id` 作为唯一身份。

## 行为

- 配置结构：
  ```json
  {"main": "m_default", "vision": "m_default", "models": [{"id": "m_default", "sdk": "openai", "model": "deepseek-flash", "api_keys": [""], "base_url": "https://api.deepseek.com", "rpm": 60, "tpm": 1000000, "concurrency": 3, "max_token": 500000, "vision": true}]}
  ```
- 不做旧结构迁移；旧 `main/task/vision` 配置不再读取。
- `main` / `vision` 顶层字段锁定模型 `id`：`main` 为主 Agent 与后台任务的默认模型，`vision` 为视觉顾问。指向失效时自动回退并在日志提示：`main` → 列表第一项，`vision` → 第一个可用的 `vision=true` 模型。
- 列表顺序只用于展示，不再隐式决定主模型或视觉顾问。
- `id` 在配置内唯一；允许不同 `id` 使用相同 `model`。`model` 是实际发给 API 的裸模型名。
- 视觉顾问必须指向 `vision=true`、`api_keys` 与 `base_url` 齐备的模型；没有可用项时抛 `ImageReadError("模型列表无可用的视觉模型")`。
- 任务/图的 `core`、agentloop 的 `model`、主 Agent 与后台模型查找、用量账本与日志均使用 `id`。
- API Key 分配器不变：它按真实 key 做会话级绑定，`id` 不参与 key 分配。
- 安装器首次写入与配置中心编辑均产出上述结构。

## 验收标准

- [ ] AC-1：`model_config_dict()` 含 `main` / `vision` 锁定 id 与 `models`，首项 `id=m_default`。
- [ ] AC-2：`get_models` / `get_model_entry` / `get_agent_model` / `get_vision_model_id` / `get_model_max_token` 按 id 读取，失效时按约定回退。
- [ ] AC-3：`Model` 与 `AgentModel` 以 id 查条目，`model_name` 取条目的 `model`；同名不同 id 可区分。
- [ ] AC-4：后台任务、worker、executor 的默认模型与校验均按 id。
- [ ] AC-5：视觉顾问优先取顶层 `vision`，失效时回退第一个可用视觉模型；无可用项报指定错误。
- [ ] AC-6：配置中心提供 `main` / `vision` 锁定下拉，安装器读写平铺结构；构建产物与源码同步。

## 非目标

- 不做旧配置迁移。
- 不改变 API Key 分配策略。
- 不新增模型排序/拖拽 UI。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_initial.py` | AC-1 |
| L0 | `tests/l0/test_config_model_accessors.py` | AC-2, AC-5 |
| L0 | `tests/l0/test_agent_model_config.py` | AC-3 |
| L0 | `tests/l0/test_model_concurrency_config.py` | AC-3 |
| L0 | `tests/l0/test_worker_executor.py` | AC-4 |
| L3 | `npm run typecheck && npm run build:ui` | AC-6 |
