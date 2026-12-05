---
name: purrcat-agentloop
description: 开发 PurrCat AgentLoop（主循环范式）：用 YAML 声明阶段与 hook，控制 Agent 每轮注入、检查与反馈；跑过校验脚本后合并。KernelUpgrade 创建/升级 agentloop 时本手册会拷进沙盒根目录的 guide/。
version: 1.0.0
---

# AgentLoop 开发手册

本目录由 `KernelUpgrade(action="create"|"upgrade", type="agentloop")` 拷贝到沙盒根目录的 `guide/`，
不参与运行。AgentLoop 本体是沙盒根目录的 `<name>.yaml`，自测脚本是 `evals/validate.py`。

## 你负责什么

用一份 YAML 声明**每一轮循环在哪些阶段注入什么内容、执行什么检查**，从而定制 Agent 的思考与行动流程。

不适用：多步工作流 → Graph；外部事件注入 → Sensor；给 Agent 增加本地工具 → Skill 的 `scripts/` CLI 工具。

## 动手顺序（SOP）

1. **读骨架**：`<name>.yaml` 已是最小可运行范式（合法且不改变默认行为），在其上增删 hooks。
2. **先查证再写名字**：要写进 `skill_info.skills` 的技能名、`mcp_info.mcp_servers` 的服务器名，
   或要经 `CallMCP` 检查的 MCP 工具名，必须先 `Search(route="skill", query=...)` /
   `Search(route="mcp", query=...)`（或 `Search(route="local", query=...)`）确认真实存在；**搜不到就不写**。
3. **写结构**：顶层字段与 hooks 写法见 `references/runtime.md`。
4. **选阶段与动作**：阶段白名单、action 参数、检查语义、`@引用` 见 `references/stages.md`。
5. **自测**：在沙盒根目录执行 `uv run evals/validate.py`，结论写入 `evals/outputs/validation.json`。
6. **体检/合并**：`KernelUpgrade(action="test", type="agentloop", target="<uuid>/<name>")` 全绿后，
   再 `KernelUpgrade(action="merge", ...)` 申请审批。

## 铁律

- 每个 hook 是**单键对象**：`<action>` 为键，值为参数对象。
- 检查类动作**不写提示词等于白写**：不通过时没有反馈注入给模型。
- 检查类动作统一**期望成功**：通过放行，不通过注入 `failed_prompt` 并打回；没有 `expect`。
- `max_count` 只在 `on_loop_end` 的检查类动作上可写（默认 1）：一轮内最多允许不通过几次，超过即放弃拦截。
- `tool_use_check` 在 `on_tools_executed` 只配 `successed_prompt`（使用提示），不写 `failed_prompt` / `max_count`；
  `on_loop_end` 的 `tool_use_check` 才配 `failed_prompt`，看的是整轮累计。
- `@TASKSPACE` 只能用于 `enable` 含 `worker` 的范式；含 `main`（或省略）时直接判 error。
- `on_loop_epoch` 的 `injection` 必须写 `interval` 或 `delay`，**禁止每轮注入**；两者只能二选一。
- `tool_use_check.name` 只能填原生工具白名单；检查 MCP 工具必须检查 `CallMCP` 的入参。
- `skill_info` / `mcp_info` 的 `type` 只允许 `info`（描述 / 工具名）或 `full`（SKILL.md 全文 / 工具详情）；
  省略时按 `info` 处理。整份 SKILL.md 会显著占用上下文，非必要不要用 `full`。
- `skill_info.skills` / `mcp_info.mcp_servers` / `search(route='mcp')` / `CallMCP` 检查里的名字必须真实存在，写前先 `Search`。
- 有 ❌（error）项一律不许合并；合并时宿主会**重跑同一套校验**防篡改。

## 参考索引

| 要实现 / 要查 | 读 |
| --- | --- |
| 运行时模型、YAML 顶层字段、最小结构 | `references/runtime.md` |
| 阶段清单、action 清单、检查语义、`keyword_check`/`tool_use_check`、`@引用` | `references/stages.md` |
| `validate.py` 三重校验判据与合并流程 | `references/validation.md` |

## 自检清单

- [ ] `name` 与文件名一致，`hooks` 非空，顶层字段合法。
- [ ] 每个阶段、每个 action 都在白名单内，必填参数齐备。
- [ ] 检查类动作都写了 `failed_prompt`（纯放行闸门除外）。
- [ ] `on_loop_epoch` 的 injection 都带 `interval` 或 `delay`。
- [ ] `tool_use_check.name` 是原生工具；MCP 走 `CallMCP` 参数检查。
- [ ] 技能名 / MCP 名已用 `Search` 查证存在。
- [ ] `uv run evals/validate.py` 无 error；改完代码后重跑体检再合并。
