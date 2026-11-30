# SPEC-055 Sensor / MCP 开发手册（渐进式 Skill）

## 背景

`KernelUpgrade(action="create"|"upgrade")` 原先在沙盒根目录内联生成一整篇 `GUIDE.md`
（sensor 约 663 行、mcp 约 81 行），内容与代码耦合、篇幅长且无法按需取用。UI 插件已按
SPEC-054 改为「静态手册目录随沙盒拷贝、`SKILL.md` 只写 SOP、`references/` 按模块取用」。
本 SPEC 把 sensor 与 mcp 迁到同一模式；agentloop / graph 留待后续，validator 维持现状。

## 行为

- 手册源目录：
  - `src/evolve/sensor/skill/`：`SKILL.md`（职责、动手顺序、红线、参考索引、自检）与
    `references/{protocol,config,testing,research}.md`。
  - `src/evolve/mcp/skill/`：`SKILL.md`（架构、工具规范、流水线、红线、参考索引、自检）、
    `references/{architecture,testing,config}.md`，以及 `templates/{evaluation.py,evals.json}`。
- `sensor_factory_init` / `mcp_improve_init` / `mcp_upgrade_init`：
  - 把整个手册目录拷到 `<workplace_root>/guide/`（已存在则整目录覆盖）；
  - 只落盘 `GOAL.md`，不再写 `GUIDE.md`；
  - 返回文本给出沙盒路径与 `guide/SKILL.md`，不内联长文。
- mcp 工厂仍生成 `scripts/evaluation.py` 与 `evals/evals.json`，但内容改从
  `skill/templates/` 读取（`evals.json` 的 `__MCP_NAME__` 由工厂替换），保证手册模板与产物一致。
- sensor 骨架、`sensor_config.json`、`evals/gateway_probe.py` 仍由工厂生成，手册只引用。
- 删除 `src/evolve/sensor/guide_generator.py`、`src/evolve/mcp/guide_generator.py`、
  `src/evolve/mcp/prompts.py`；`src/evolve/sensor/prompts.py` 只保留骨架、配置模板与网关夹具。
- `KernelUpgrade` schema、合并/请求错误文案、`docs/plugins/sensor.md`、
  `docs/api/evolve.md`、`CHANGELOG.md` 同步指向 `guide/`。

## 验收标准

- [ ] AC-1：sensor create 后沙盒根含 `guide/SKILL.md` 与 4 个 `references/*.md`，
      插件包、`sensor_config.json`、`evals/gateway_probe.py` 仍齐备，`GOAL.md` 含目标，
      返回文本含 `guide` 与 `SKILL.md`。
- [ ] AC-2：mcp create 后沙盒根含 `guide/SKILL.md`、3 个 references 与
      `templates/{evaluation.py,evals.json}`，`GOAL.md` 含目标，返回文本含 `guide` 与 `SKILL.md`。
- [ ] AC-3：mcp upgrade 把正式源码拷进沙盒后同样补齐 `guide/`。
- [ ] AC-4：两个 `SKILL.md` 索引里出现的每个 `references/*.md` 都真实存在。
- [ ] AC-5：`tests/l0/test_evolve_prompts.py` 不再依赖 sensor/mcp 的动态指南。
- [ ] AC-6：入口文案、docs 与 CHANGELOG 同步。

## 非目标

- 不改 agentloop / graph 的手册（下一批处理）。
- 不拆分 validator，不新增 scripts 校验脚本。
- 不改 `common/templates.py` 的 `write_goal_and_guide`（skill / agentloop / graph 仍在用）。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_evolve_skill_guides.py` | AC-1 ~ AC-4 |
| L0 | `tests/l0/test_evolve_prompts.py` | AC-5 |

## 风险与回滚

- 手册与 docs 可能漂移：手册只写流程与红线，契约细节以 references 与 docs 为准。
- `guide/` 随沙盒存在，不参与运行；交付前可删除。
- 回滚：删除两个 `skill/` 目录，恢复 `guide_generator.py` / `prompts.py` 与工厂内联指南，
  还原测试与文档。
