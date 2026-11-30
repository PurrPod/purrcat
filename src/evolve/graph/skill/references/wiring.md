# 连边与上下文交接

## 边（Edge）映射

```json
{ "source": "nd_input", "target": "nd_tpl", "sourceHandle": "prompt", "targetHandle": "prompt" }
```

| 字段 | 说明 |
| --- | --- |
| `source` / `target` | 上游 / 下游节点 `id`（都必须存在，校验器会拦）|
| `sourceHandle` | 上游输出端口名（不写默认 `"default"`）|
| `targetHandle` | 下游输入端口名（不写默认 `"default"`）|

## 编排建议

- **引用技能 / MCP 前必须先用 `Search` 工具查证，严禁瞎编**：`skill_info.skills_list` 里只能写宿主机上**真实存在**的技能名，
  `mcp_info.mcp_servers` 里只能写**真实配置过**的 MCP 服务器名。动笔前先调用 `Search` 工具确认：
  `Search(route="skill", query="<技能名或用途>")`、`Search(route="mcp", query="<服务器名或工具名>")`，
  或用 `Search(route="local", query="<用途>")` 一次混合搜索技能库与 MCP 工具。
  **搜不到就不写**——宁可不给推荐、或改让 Agent 自行处理，也绝不捏造一个不存在的技能 / MCP 服务器名。
- **不通用就别单独建 AgentLoop**：若这段 Agent 逻辑只是本图专用、没有复用价值，就不必单独做一个 `agentloop` 范式，
  直接把提示词写在 `string`（自定义输入）节点里，接到 `agent_loop` 的 `messages` 输入即可；
  只有通用、可被多处复用的逻辑才值得沉淀成独立范式。
- **复杂任务拆多个 Agent**：一个 `agent_loop` 只承担单一职责，复杂任务应拆成多个 `agent_loop` 节点，
  让每个节点的提示词保持聚焦、不臃肿。
- **独立子任务并行**：彼此独立的子任务拆成并行分支，让多个 `agent_loop` 同时推进，提高整体效率。
- **上下文交接分两种**：前后环节相关性高的，把上游 `messages` 接到下游 `messages`，用**共享上下文**无缝交接；
  相关性不高的，只接上游 `summary` 传递摘要即可，避免把无关历史灌给下游。
  **判据、接线与 KV Cache 注意事项见下文；但多路分支汇合一律走 `summary`。**

## agent_loop 上下文交接：什么时候直连 `messages`，什么时候用 `summary`

**唯一判据是前后环节的关联强度**：前后信息关联度大 → 直连 `messages`；关联度小 → 只传 `summary`。

> ⚠️ **直连 `messages` 仅限「单条串行链」**（A → B → C，一路往下传）。**两路及以上分支汇合时必须改用 `summary`**。

### 强关联阶段：直连 `messages`（仅限串行链）

上游 `agent_loop` 的 `messages` 是它**完整的思考轨迹**（含每一步工具调用、工具原始返回、试错过程）。
把新阶段指令**直接拼接**到这条历史尾部再交给下一个 `agent_loop`，等于让下游 Agent 读到全部一手证据，
**信息丢失率最小**；而 `summary` 是上游自己写的压缩总结，字段、数值、失败经验在压缩传递过程中天然会损耗，
下游拿到的只是一个“转述版”——**所以只要前后阶段需要共享过程细节，就应该直连 `messages`，不要图省事用 `summary`。**

标准接线（三节点组合，`appender` 负责拼接）：

```json
[
  { "source": "loop_a", "target": "merge_ab", "sourceHandle": "messages", "targetHandle": "base_list" },
  { "source": "card_b", "target": "merge_ab", "sourceHandle": "message_list", "targetHandle": "append_list" },
  { "source": "merge_ab", "target": "loop_b", "sourceHandle": "merged_list", "targetHandle": "messages" }
]
```

- `loop_a` 是上游 `agent_loop`，`loop_b` 是下一个 `agent_loop`，`merge_ab` 是 `appender`，
  `card_b` 是 `message_card_builder`（内容来自 `string` 或 `template_renderer`），承载“进入下一阶段”的指令。
- 新阶段指令**必须用 `role=user`**，不要拿它当 `system` 覆盖：历史里出现第二个 system 会语义冲突，且破坏前缀缓存。
- 直连要“只加不改”：**不要**用 `template_renderer` 把整段历史拼成一段新文本重排后再传——那会把结构化历史压成一段散文，
  既丢结构，也让缓存前缀失效。

### 弱关联阶段：传 `summary`

仅当上游的过程细节对下游决策确实无用、且上下文预算紧张时，才用上游 `summary`
（可直接接下游 `messages`，或经 `template_renderer` 织入）。它省 token，但**有损**；
两个阶段越接近“各干各的”，越适合用 summary。

### 直连时必须保护 KV Cache

直连的优势一半来自信息完整，另一半来自**前缀缓存复用**：下游收到的消息是「上游历史 + 尾部追加一条 user 指令」，
前缀与上游逐字一致，云侧可直接命中 KV Cache，长图里时延与成本都明显更低。因此：

- ✅ **只在尾部追加**（`appender` 天然满足）。
- ✅ **graph 里从不构建 `system` 角色**：`agent_loop` 节点不会再把范式的 `on_build_system_prompt` 输出插到头部，
  而是把它包成一条 **role=user、type=system_input 的消息卡片**，且**只在「从零开始的会话」（该节点记忆尚为空）时追加到上游输入末尾**一次。
  所以角色提示词照旧写在范式里即可；下游直连 `messages` 时会原样沿用上游历史，节点不重排、也不会再插 system，
  会话中途绝不刷新系统提示。
- ❌ **不要在追加指令里追加 `role=system` 的消息**：历史中途插入 system 会让其后所有 token 的位置整体后移，
  **KV Cache 直接失效**（语义上也会出现第二个 system）。新阶段指令一律用 `role=user`。
- ❌ **不要改写 / 删除 / 前插已有消息**：把新指令插到历史前面、或重排历史，都会改变前缀，整段缓存作废。
- ✅ 同一张图尽量保持同一个 `core` 模型与同一把密钥；模型 / 密钥跳变会让已缓存的前缀失效。
- ✅ `agentloop` 的 hook 注入（`on_loop_start` 等）本身就是尾部追加的 `user` 消息，保持这种“只追加”的写法，不要在 hook 里改动历史。

### 多路汇合：必须用 `summary` 合并，严禁拼接多份完整上下文

直连只适用于**单条串行链**。当**两路及以上并行的 Agent 分支要汇合**时（如多位分析师并行跑完，再由一个决策 Agent 汇总）：

- **必须**在各支路上取 `summary`（接 `template_renderer` 织成一份汇总指令，或经 `message_card_builder` 转成 `user` 消息），
  统一**用 `summary` 传递合并**；
- **严禁**用 `appender` 把两份及以上的完整 `messages` 首尾拼起来汇合：N 路就是 N 份完整轨迹，
  上下文长度**线性膨胀**，严重损耗上下文窗口，还把大量与汇总无关的过程塞给下游；并且从第二份起历史里会再出现 system 消息，
  语义混乱、缓存前缀也会失效；
- 汇合点的 `string`/`template_renderer` 提示词要写清“以下是各支路提交的报告摘要”，让下游只基于摘要做汇总决策。
