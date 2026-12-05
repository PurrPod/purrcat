# SPEC-055 Sensor / AgentLoop / Graph 开发手册（渐进式 Skill）

## 背景

`KernelUpgrade(action="create"|"upgrade")` 原先在沙盒根目录内联生成一整篇 `GUIDE.md`，
内容与代码耦合、篇幅长且无法按需取用。现行实现改为「静态手册目录随沙盒拷贝、`SKILL.md`
只写 SOP、`references/` 按模块取用」。

## 行为

- 手册源目录：
  - `src/evolve/sensor/skill/`：`SKILL.md` 与
    `references/{protocol,config,testing,research}.md`。
  - `src/evolve/agentloop/skill/` 与 `src/evolve/graph/skill/`：各自的 `SKILL.md` 与
    `references/*.md`。
- `sensor_factory_init` / `agentloop_factory_init` / `graph_factory_init`：
  - 把整个手册目录拷到 `<workplace_root>/guide/`（已存在则整目录覆盖）；
  - 只落盘 `GOAL.md`，不再写 `GUIDE.md`；
  - 返回文本给出沙盒路径与 `guide/SKILL.md`，不内联长文。
- sensor 骨架、`sensor_config.json`、`evals/gateway_probe.py` 仍由工厂生成，手册只引用。
- `KernelUpgrade` schema、合并/请求错误文案、`docs/plugins/sensor.md`、
  `docs/api/evolve.md`、`CHANGELOG.md` 同步指向 `guide/`。

## 验收标准

- [ ] AC-1：sensor create 后沙盒根含 `guide/SKILL.md` 与 4 个 `references/*.md`，
      插件包、`sensor_config.json`、`evals/gateway_probe.py` 仍齐备，`GOAL.md` 含目标，
      返回文本含 `guide` 与 `SKILL.md`。
- [ ] AC-2：agentloop / graph create 后沙盒根含 `guide/SKILL.md` 与对应 references，
      `GOAL.md` 含目标，返回文本含 `guide` 与 `SKILL.md`。
- [ ] AC-3：两个 `SKILL.md` 索引里出现的每个 `references/*.md` 都真实存在。
- [ ] AC-4：入口文案、docs 与 CHANGELOG 同步。

## 非目标

- 不拆分 validator，不新增 scripts 校验脚本。
- 不改 `common/templates.py` 的 `write_goal_and_guide`（skill 仍在用）。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_evolve_skill_guides.py` | AC-1 ~ AC-3 |
| L0 | `tests/l0/test_evolve_prompts.py` | AC-4 |

## 风险与回滚

- 手册与 docs 可能漂移：手册只写流程与红线，契约细节以 references 与 docs 为准。
- `guide/` 随沙盒存在，不参与运行；交付前可删除。
- 回滚：恢复 `guide_generator.py` / `prompts.py` 与工厂内联指南，还原测试与文档。
