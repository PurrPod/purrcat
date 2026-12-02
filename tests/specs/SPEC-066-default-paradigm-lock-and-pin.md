# SPEC-066：默认范式系统接管与 AgentLoop 固定项

## 背景

`default.yaml` 是系统行为基线，但此前允许用户/进化工厂改写，升级后模板无法保证一致；
聊天输入框的 AgentLoop 菜单也只能逐会话切换，无法为后续新建会话指定优先范式。

## 行为

- `default.yaml` 由系统维护：后端启动时与 `src/agent/system_rules/default.yaml` 不一致就覆盖。
- `POST /api/paradigms/{name}` 拒绝保存 `default`（旧名 `paradigm` 同样拒绝）。
- 前端 Agent Loop 页把 `default` 标记为「系统内置」，禁用保存，不再提供「恢复默认」。
- 进化工厂拒绝创建/升级/合并名为 `default` 的 AgentLoop。
- AgentLoop 菜单每项悬浮显示大头针：点击固定，再次点击取消；同一时刻只固定一个。
- 固定项写入 `~/.purrcat/paradigms/.pinned`，`GET /api/paradigms` 返回 `pinned`；
  新建会话未显式指定范式时优先使用固定项，固定项被删除后自动失效。

## 验收标准

- [ ] AC-1：启动同步会覆盖被改动的 `default.yaml`。
- [ ] AC-2：保存 `default` 返回 400，前端保存按钮禁用。
- [ ] AC-3：进化工厂不能 create/upgrade/merge `default`。
- [ ] AC-4：固定项可设置、取消、落盘，并在列表中以 `pinned` 回传。
- [ ] AC-5：新建会话未指定范式时使用固定项；固定项不存在时回退 `default`。
- [ ] AC-6：聊天 AgentLoop 菜单悬浮显示大头针，固定项保持高亮。

## 非目标

- 不改变显式 `paradigm` 参数的优先级：显式指定始终覆盖固定项。
- 不改变 Worker 范式的独立列表与校验。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L1 | `tests/l1/test_api_paradigms_reset.py` | AC-1、AC-2、AC-4 |
| L0 | 进化工厂校验用例 | AC-3 |
| L3 | 静态红线 | 文档同步 |
