# SPEC-056 AgentLoop / Graph 开发手册（渐进式 Skill）

## 背景

`KernelUpgrade(action="create"|"upgrade")` 原先把 agentloop / graph 的完整指南内联写成沙盒根目录的
`GUIDE.md`（agentloop 约 246 行、graph 约 231 行）。Sensor / MCP / UI 插件已按渐进式 skill 分发
（SPEC-054 / SPEC-055）。本 SPEC 把 agentloop 与 graph 也迁到同一模式，validator 仍由工厂拷贝，
不拆成 scripts。

## 行为

- 手册源目录：
  - `src/evolve/agentloop/skill/`：`SKILL.md`（职责、SOP、铁律、参考索引、自检）与
    `references/{runtime,stages,validation}.md`。
  - `src/evolve/graph/skill/`：`SKILL.md` 与 `references/{schema,wiring,validation}.md`。
- `agentloop_factory_init` / `graph_factory_init`：
  - 把整个手册目录拷到 `<workplace_root>/guide/`（已存在则整目录覆盖）；
  - 只落盘 `GOAL.md`，不再写 `GUIDE.md`；
  - 继续用 `write_sandbox_validator` 把 validator 拷贝为 `evals/validate.py`；
  - 返回文本给出沙盒路径、`guide/SKILL.md` 与自测脚本位置。
- 删除 `src/evolve/agentloop/{guide_generator,prompts}.py` 与
  `src/evolve/graph/{guide_generator,prompts}.py`。
- `KernelUpgrade` create 文案、`docs/plugins/{agentloop,graph}.md`、`CHANGELOG.md` 同步指向 `guide/`。

## 验收标准

- [ ] AC-1：agentloop create 后沙盒根含 `guide/SKILL.md` 与 3 个 references，
      `<name>.yaml`、`evals/validate.py`、`GOAL.md` 齐备，返回文本含 `guide` 与 `SKILL.md`。
- [ ] AC-2：graph create 后沙盒根含 `guide/SKILL.md` 与 3 个 references，
      `<name>/graph.json`、`<name>/evals/validate.py`、`GOAL.md` 齐备，返回文本含 `guide` 与 `SKILL.md`。
- [ ] AC-3：两个 `SKILL.md` 索引里出现的每个 `references/*.md` 都真实存在。
- [ ] AC-4：`tests/l0/test_evolve_prompts.py` 不再依赖 agentloop/graph 的动态指南。
- [ ] AC-5：入口文案、docs 与 CHANGELOG 同步。

## 非目标

- 不拆分 validator、不新增 scripts 校验脚本。
- 不改 `common/templates.py` 的 `write_goal_and_guide`（skill 工厂仍在用）。
- 不改图节点运行时与范式校验逻辑。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_evolve_skill_guides.py` | AC-1 ~ AC-3 |
| L0 | `tests/l0/test_evolve_prompts.py` | AC-4 |

## 风险与回滚

- 手册只写流程与红线，契约细节以 references 与 docs 为准；改契约时两处同时更新。
- `guide/` 随沙盒存在，不参与运行；交付前可删除。
- 回滚：删除两个 `skill/` 目录，恢复 `guide_generator.py` / `prompts.py` 与工厂内联指南，
  还原测试与文档。
