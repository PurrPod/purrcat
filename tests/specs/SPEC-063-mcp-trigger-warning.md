# SPEC-063：MCP Trigger 正反例分级

## 背景

MCP 盲测报告把“正例未唤醒”和“反例被误唤醒”都标成失败，无法区分致命问题与可接受的语义噪声。
正例失败说明工具根本不会被路由到，必须修；反例误唤醒只是边界不够收敛，应记录但不阻断。

## 行为

- 正例 `expected_tool` 非空且未唤醒：状态 `fail`，报告红色失败。
- 反例 `expected_tool` 为 `null` 且被唤醒：状态 `warn`，报告黄色告警，提示“仅告警，不阻断”。
- 统计卡显示 `Trigger 通过 X/Y`；存在告警时额外显示 `Warning N`。
- 其余执行用例判定不变。

## 验收标准

- [ ] AC-1：正例未唤醒在阶段结果中标记为 `fail`。
- [ ] AC-2：反例被唤醒标记为 `warn`，文案包含“仅告警”。
- [ ] AC-3：告警会计入 `Warning` 统计，但不计为通过。
- [ ] AC-4：guide 的 `testing.md` 说明正例 error / 反例 warning。

## 非目标

- 不改变 `MCPSearcher.simulate_trigger` 的检索阈值与排名逻辑。
- 不改变 execution 用例的 pass/fail 判定。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_evolve_eval.py` | AC-1、AC-2、AC-3 |
| L3 | 静态红线 | AC-4 |

## 风险与回滚

- 仅报告状态与统计变化，不改变合并门禁；回滚只需恢复 `fail` 分支与 `Trigger 唤醒率` 文案。
