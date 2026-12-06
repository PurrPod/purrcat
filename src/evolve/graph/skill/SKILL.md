---
name: purrcat-graph
description: 开发 PurrCat Graph（任务图）：用节点与边描述多步骤工作流，配置节点端口、串联 agent_loop、处理上下文交接与 KV Cache；跑过校验脚本后合并。KernelUpgrade 创建/升级 graph 时本手册会拷进沙盒根目录的 guide/。
version: 1.0.0
---

# Graph 开发手册

本目录由 `KernelUpgrade(action="create"|"upgrade", type="graph")` 拷贝到沙盒根目录的 `guide/`，
不参与运行。图本体在沙盒的 `<name>/` 文件夹（`graph.json` + 可选 `asset/`），
自测脚本是 `<name>/evals/validate.py`。

## 你负责什么

Graph（任务图 / 工作流）是任务编排中枢：用**节点（Node）+ 边（Edge）**描述一条多步骤工作流，
由运行时引擎按拓扑顺序执行。

不适用：单轮循环注入/检查 → AgentLoop；外部事件注入 → Sensor；给 Agent 增加本地工具 → Skill 的 `scripts/` CLI 工具。

Graph 里的 `agent_loop` 节点除非有特殊需求，直接采用内置 `default_worker` 即可——它是最通用的 AgentLoop，能胜任 99% 的任务；需要追加固定指令时，用上下文追加节点把指令拼接在提示词后面，不需要改动 AgentLoop。

## 动手顺序（SOP）

1. **读骨架**：`<name>/graph.json` 已是最小可用示例（输入 → 模板 → 消息 → agent_loop → 输出）。
2. **先查证再写名字**：`skill_info.skills_list` / `mcp_info.mcp_servers` 里的名字必须先用
   `Search(route="skill")` / `Search(route="mcp")`（或 `Search(route="local")`）确认存在；搜不到就不写。
3. **写节点**：节点对象、端口语义、`type` 白名单与 `config` 字段见 `references/schema.md`。
4. **连边与编排**：边字段、上下文交接（`messages` vs `summary`）、多路汇合与 KV Cache 见 `references/wiring.md`。
5. **自测**：在沙盒根目录执行 `uv run <name>/evals/validate.py`，结论写入
   `<name>/evals/outputs/validation.json`。
6. **体检/合并**：`KernelUpgrade(action="test", type="graph", target="<uuid>/<name>")` 全绿后，
   再 `KernelUpgrade(action="merge", ...)` 申请审批。

## 铁律

- **文件夹名 = `graph.json` 的 `name`**，两者必须严格一致。
- 节点 `type` 只能取白名单；已废弃类型（`preview` / `if_else_router` / `python_runner` 等）会被校验器判错。
- `config` 只给确实需要的节点填；`—` 类节点（`message_card_builder` / `appender` / `human_intervention` /
  `file_reader` / `file_writer` / `agent_loop`）不要臆造字段。
- 边的 `source` / `target` 必须指向已定义节点；孤立节点（无连边且无 trigger）开局不会执行。
- 单条串行链才直连 `messages`；**两路及以上汇合必须用 `summary`**，严禁用 `appender` 拼接多份完整上下文。
- 历史**只追加**：新阶段指令用 `role=user`，禁止插入 `system`、改写、删除或前插已有消息（会破坏 KV Cache）。
- 技能 / MCP 名字必须真实存在；有 ❌ 项一律不许合并，合并时宿主会重跑同一套校验。

## 什么时候必须写 Skill

注入的提示词为了节省成本只包含必要的元信息，关于系统或任务的说明可以写成一个专用 skill。

在有较长的固定 SOP 和固定化流程时必须要写成 skill 来配合后台任务，skill 的内容可以是 SOP 文档，也可以是一套专用工具脚本与说明，skill 的积淀是一个非常非常重要的过程，也是帮助优化系统、节省时间和 token 成本的手段，所以务必要重视。skill 的创建请使用 KernelUpgrade 工具实现并走完完整的测试流程。

## 参考索引

| 要实现 / 要查 | 读 |
| --- | --- |
| 目录约定、顶层字段、节点对象与端口、节点白名单、`config` 字段 | `references/schema.md` |
| 边映射、编排建议、`messages`/`summary` 交接、多路汇合、KV Cache | `references/wiring.md` |
| `validate.py` 三重校验判据与合并流程 | `references/validation.md` |

## 自检清单

- [ ] 文件夹名与 `graph.json.name` 一致，`description` 非空，JSON 可解析。
- [ ] 所有节点 `type` 在白名单内，`id` 唯一。
- [ ] 只有需要的节点填了 `config`，字段名与手册一致。
- [ ] 所有边指向存在的节点，端口名与类型匹配。
- [ ] 没有孤立节点（要么有连边，要么有 trigger 端口）。
- [ ] 串行直连 `messages`；多路汇合走 `summary`；未插入 `system` 或重排历史。
- [ ] 技能名 / MCP 名已用 `Search` 查证存在。
- [ ] `uv run <name>/evals/validate.py` 无 error；改完代码后重跑体检再合并。
