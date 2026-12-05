# SPEC-068：skill CLI 工具静态检查与使用审查

## 背景

skill 的 `scripts/` 目前只被当作可复用脚本，测试流水线没有检查脚本是否提供可读的 CLI 用法和参数说明。
进化工厂因此无法像 MCP 工具注册大盘一样，展示 skill 提供了哪些 CLI 工具。

MCP 工厂下线后，本地确定性工具改由 skill scripts 承载。需要把“工具是否有用法说明”放进 l2
静态检查，把“工具能否正常使用、描述是否对得上”留给 l3 内容审查员，把“实际任务里有没有用起来”
留给 l3 QA 裁判，三者职责分开。

## 行为

- skill 可选地提供 `scripts/tools.json`；没有 `scripts/` 或注册表时 l2 跳过且不报错。
- l2 只运行注册脚本的无参数 `--help`：
  - `--help` 必须无依赖可运行，用于输出 usage、简短说明和参数列表；
  - l2 不运行 `--json` / `--description`，不安装依赖，不执行真实任务，不检查结果；
  - 缺少 usage 或参数只记 warning；脚本缺失或 `--help` 无法运行才失败并终止流水线。
- l3 的内容审查员仍然只审技能文件，但会运行注册脚本的 `--help`：
  - 检查脚本能否启动、usage/参数是否正常；
  - 把 `--help` 的用途、参数与 SKILL.md 中对这个工具的说明对照，判断描述是否一致；
  - 不运行真实任务，不比较源码；没有 scripts 时 `scripts.provided=false`，不扣分。
- l3 的 QA 裁判结合执行工人轨迹与实际产出，检查注册 CLI 工具是否被正确调用、是否真的可用，
  结果写入 `judge_result.json` 的 `tool_usability`；没有 scripts 时 `checked=false`，不扣分。
- 前端 l2 报告渲染 `--help` 静态检查矩阵；l3 报告渲染脚本可用性/描述一致性与工具实际使用情况。

## 验收标准

- [ ] AC-1：没有 `scripts/` 或 `scripts/tools.json` 时 l2 `skipped=true`、`passed=true`，后续 l3 照常运行。
- [ ] AC-2：注册脚本 `--help` 输出 usage 与参数时，l2 记录 `describe_ok=true`、`schema_ok=true`、`params`。
- [ ] AC-3：`--help` 只有 usage 没有参数时，l2 `passed=true`、`schema_ok=false`，并记录 warning。
- [ ] AC-4：注册脚本缺失或 `--help` 无法运行时，l2 `passed=false` 并终止在 l2。
- [ ] AC-5：l2 结果写入 `l2.json`，阶段文件集合为 `l0/l1/l2/l3`。
- [ ] AC-6：skill 指南教授可选 `scripts/tools.json`、`--help` 契约与 l2 流程。
- [ ] AC-7：l3 内容审查员提示词包含 `scripts/tools.json`、`--help`、`description_matches`；
      QA 裁判提示词包含 `tool_usability`。
- [ ] AC-8：前端能按 l2 的 `tools[]` 渲染帮助检查矩阵，并按 l3 的
      `skill_review.scripts` 与 `judge.tool_usability` 渲染使用情况。

## 非目标

- 不执行脚本真实任务或 smoke，不验证业务输出。
- 不比较源码与描述是否一致；源码扫描只作为后续可选的安全检查。
- 不修改 MCP 运行时或存量 MCP 工件。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_evolve_skill_runner.py` | AC-1 ~ AC-5 |
| L0 | `tests/l0/test_evolve_prompts.py` | AC-6 |
| L0 | `tests/l0/test_builtin_graphs.py` | AC-7 |
| L3 | `tests/l3/`（静态契约） | AC-5、AC-7 |

## 风险与回滚

- l2 与 l3 审查员都会在技能目录运行 `--help`。要求 `--help` 在导入重依赖前返回，
  并用 10 秒超时与 `python -B` 限制副作用。
- 回滚只需移除 l2 阶段、还原 `skill_eval` 模板与前端 l2 报告；不影响现有 skill 与 MCP 运行时。
