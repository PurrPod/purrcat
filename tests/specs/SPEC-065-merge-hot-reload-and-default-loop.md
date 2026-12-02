# SPEC-065：合并热重载一致性与默认范式提示调整

## 背景

插件合并后各类型的生效路径不一致：Skill 只拷贝文件、没有重建内存索引，Agent 会误以为必须重启后端；
默认范式只注入短期记忆，且打回时额外注入“已自动打回”污染上下文。Bash 的 Docker 报错也不够明确。

## 行为

- Skill 合并后调用 `reload_skill_index()` 与后台向量重建，与 MCP/Sensor 一样无需重启。
- 各类型合并结果明确说明生效方式：Skill/MCP/Sensor 热更新、Graph 落盘即读、AgentLoop 新会话生效、UI 插件 `Ctrl+R`。
- 默认范式 `on_build_system_prompt` 使用 `@MEMO5`；`on_loop_start` 注入任务启动提示；Memo 检查的 `failed_prompt` 增加 project 记忆整理建议。
- 移除短命的 `@MEMOFULL`：`@MEMO` 已同时注入 `short_term` 与事件，覆盖该场景。
- 移除 `on_loop_end` 未通过时注入的“未满足结束循环条件，已自动打回”消息，静默重试。
- Bash 在 Docker 未安装/未启动时返回“检测到Docker沙盒没启动，请提醒用户安装或启动桌面版Docker”；
  镜像/容器缺失时返回“检测到镜像/沙盒容器不存在，请提醒用户部署沙盒”。

## 验收标准

- [ ] AC-1：`@MEMO` / `@MEMOn` 展开 memo.json 的 `short_term` 与 `event`（兼容字符串或列表），缓存无事件时回退事件库最近 n 条，`@MEMOFULL` 不再被识别。
- [ ] AC-2：memo.json 已有 `event` 时直接注入，不再查询事件库。
- [ ] AC-3：Skill 合并成功后调用索引重载与后台向量重建。
- [ ] AC-4：默认范式模板与用户首启模板使用 `@MEMO5`，并包含新的 `on_loop_start` 提示。
- [ ] AC-5：打回路径不再注入“已自动打回”消息。
- [ ] AC-6：Bash 的 Docker 未启动与镜像缺失报错包含指定文案。

## 非目标

- 不改变当前会话已加载的范式；AgentLoop 仍是新会话生效。
- 不改变 MCP/Sensor/Graph/UI 插件既有的生效机制，只校准文案。
- 不改变 `@MEMO` 的默认条数与夹紧范围。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_hook_refs.py` | AC-1、AC-2 |
| L0 | `tests/l0/test_evolve_skill_runner.py` | AC-3 |
| L0 | `tests/l0/test_initial.py` / `test_hook_search.py` | AC-4 |
| L0 | `tests/l0/test_bash_docker_env.py` | AC-6 |
| L3 | 静态红线 | 文档同步 |

## 风险与回滚

- `@MEMO5` 会增加单次注入体积，条数上限仍为 30，避免上下文膨胀。
- 回滚需同时恢复默认范式模板、hook 引用解析与 Bash 文案。
