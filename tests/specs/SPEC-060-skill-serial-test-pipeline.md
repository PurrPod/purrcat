# SPEC-060 Skill 串行测试流水线（l0 → l1 → l2 → l3）

## 背景

Skill 工厂原有测试分为「Trigger 激发（免审）」与「后台盲测（审批）」两段，产物是
`iteration-N/report.html` 等报告文件，迭代目录放在工作区根目录。需要改为严格串行的四段测试，
失败即终止，并以结构化 JSON 作为唯一结论产物。

## 目标

- l0：校验 `SKILL.md` 格式。`name` / `description` 必须存在且格式、长度合理；正文行数与 token
  数不得超限。任一项不通过则流程终止。
- l1：按 `evals.json` 的 `triggers` 逐条执行激发测试并统计；正例必须全部唤醒才算通过，反例被唤醒只记 warning 且不阻断后续阶段。
- l2：读取 `scripts/tools.json`，对每个注册脚本运行无参数 `--help`，
  检查脚本能否启动、是否输出 usage 与参数说明；缺少 usage 或参数只记 warning。
  没有 `scripts/` 或没有注册表时跳过且不报错；有注册表但脚本缺失或 `--help` 无法运行时失败并终止。
- l3：调用内置 `skill_eval` 图执行盲测。派发前检查 Docker CLI、daemon 与沙盒镜像，不可用时跳过并写明原因。
  l3 不设置通过/失败门禁，跑完即结束流程。
- `skill_eval` 图内三个 Agent 串行协作：执行工人完整执行并导出 `trace.md` + `summary.txt`；
  内容审查员不看运行结果、只审技能文件，并运行注册脚本的 `--help` 检查可用性与 SKILL.md 描述一致性，产出 `skill_review.json`；
  QA 裁判结合轨迹与产出核对断言、判断成功率与技能误导性，并检查 CLI 工具实际使用情况（`tool_usability`），产出 `judge_result.json`。
- 三个 Agent 的 `on_loop_end` 都用 `file_operation` 的 `exist_check` 确认交付文件后才允许退出。
- 测试用例 `evals[]` 增加可选 `remark`，用于提示裁判可用哪些工具/skill 或测试文件观察效果。
- 四段严格串行；前一段失败时不再创建后续阶段的 JSON。
- 每次测试创建一个 `iteration-<n>` 目录，位于 `技能目录/evals/iterations/iteration-<n>/`。
- 迭代目录内不再生成 `report.html`、`trigger_result.json`、`eval_result.json`、`benchmark.json`，
  改为每个测试单元一个 JSON：`l0.json`、`l1.json`、`l2.json`、`l3.json`，包含该阶段的全部输入摘要与结果。
- 技能合并时，`evals/iterations/` 随整个技能目录一起合并到正式库。
- 不再生成 `GOAL.md`；构建目标写入 `技能目录/evals/trace_to_skill.json`（原 `trace_meta.json`
  改名并迁入 `evals/`），trace2skill 的 Token 快照同样合并进该文件。

## 非目标

- 不改变 `agent_loop` 节点本身：轨迹由运行器在任务结束后导出，
  不给通用节点新增导出字段，图内也不使用 `command_run`。
- 不改变其他工厂（mcp / sensor / agentloop / graph）的测试与报告流程。
- 不改变技能 `SKILL.md` 的编写规范，只把已有规范变成 l0 硬校验。

## 验收标准

- [ ] AC-1：合法 `SKILL.md` 通过 l0；缺 `name`、`name` 格式错误、`name` 与目录名不一致、
      缺 `description`、description 超长、正文超行数/超 token 时 l0 失败并给出具体检查项。
- [ ] AC-2：l1 按 `triggers` 统计，正例全部唤醒才通过；反例被唤醒记 `warn` 且不阻断 l3；结果写入 `l1.json`。
- [ ] AC-3：l0 失败时迭代目录只有 `l0.json`；l1 失败时只有 `l0.json` 与 `l1.json`；
      l2 失败时只有 `l0.json`、`l1.json` 与 `l2.json`。
- [ ] AC-4：l0、l1、l2 通过后才运行 l3；l3 结果写入 `l3.json`，不产生 report / benchmark 文件。
- [ ] AC-9：Docker 不可用时不派发 l3 任务，`l3.json` 的 `status` 为 `skipped` 并写明原因。
- [ ] AC-10：`skill_eval` 图含执行工人、内容审查员、QA 裁判三个 `agent_loop`，三者都以 `exist_check` 收尾；
      轨迹由运行器在任务结束后提取为 `iteration-N/trace.md`，并把原始快照复制为同目录 `executor_memory.jsonl`；
      审查员与裁判分别把 `skill_review.json` / `judge_result.json` 写入同一 `iteration-N/` 目录。
      图通过 `iteration` 入参动态拼接提示词与产物路径，节点本身不提供 `export_trace` / `summary_file`，
      图内不使用 `command_run`。
- [ ] AC-11：`evals[]` 的 `remark` 传入裁判提示词；`l3.json` 内嵌 `judge` 与 `skill_review`。
- [ ] AC-5：迭代目录位于 `<skill>/evals/iterations/iteration-N/`，编号连续；合并技能时一并复制。
- [ ] AC-6：技能工厂不再生成 `GOAL.md`，`evals/trace_to_skill.json` 含构建目标；
      沙盒列表的描述回退读取该文件。
- [ ] AC-7：`KernelUpgrade(test, skill)` 提交后先跑 l0 + l1 + l2；失败则请求标记失败并结束；
      通过且存在 `skill_eval` 图时等待用户批准 l3；无图时记录跳过 l3。
- [ ] AC-8：极简 UI 的「新建测试」新开一代并串行跑完 l0 → l1 → l2 → l3，左侧以测试记录卡片展示批次与通过状态，右侧按 l0 / l1 / l2 / l3 分段查看由阶段 JSON 拼装的报告。
- [ ] AC-12：l3 尚未产出 JSON 时，右侧展示本轮三个 agent 节点（执行工人 / 内容审查员 / QA 裁判）的 RUN / DONE / ERR / KILL 状态，并自动轮询；点击任一节点打开后台任务插件并定位到对应的评测任务。
- [ ] AC-13：Task 在累计总 token / 总耗时之外，按 node_id 记录独立的 tokens、execution_time 与 runs；l3 用例统计只取执行工人 `nd_agent_exec`，不混入审查员与裁判。
- [ ] AC-14：l2 在没有 `scripts/` 或 `scripts/tools.json` 时跳过且 `passed=true`；
      注册脚本缺失或 `--help` 无法运行时 `passed=false`；
      `l2.json` 的 `tools[]` 包含 name、description、help_text、usage_ok、params、describe_ok、schema_ok、issues 与 warnings。
