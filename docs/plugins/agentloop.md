# AgentLoop 开发指南（主循环范式）

> 落地目录：`~/.purrcat/paradigms/` ｜ 市场仓库：`PurrPod/agentloops` ｜ 相关接口：[../api/paradigms.md](../api/paradigms.md)
>
> Agent 侧执行手册：`KernelUpgrade(action="create"|"upgrade", type="agentloop")` 会把开发手册整体拷到
> 沙盒根目录的 `guide/`（`SKILL.md` + 按模块拆分的 `references/`）；本文仍是权威参考。

AgentLoop（范式 / PARADIGM）用一份 YAML 声明**每轮循环在各阶段（stage）注入什么、执行什么检查**，定制 Agent 的思考与行动流程。

---

## 1. 运行时模型

- Agent 每轮循环依次触发若干**阶段（stage）**；每个阶段可挂若干个 **hook**，hook 按声明顺序执行。
- hook 三种典型作用：**注入**内容到系统提示/上下文、**执行检查**并决定循环能否结束、**产生反馈**（通过/失败提示词）。
- 命中 `on_loop_end` 的检查不满足时，若未达 `loop_end_max_retry` 上限，本轮回打重试。
- 范式可**会话级热切换**，且设计上**不破坏 KV Cache**（切换前后系统提示前缀保持一致）。

---

## 2. YAML 结构

```yaml
name: my-paradigm
description: 中文一句话描述
enable: main                   # main（聊天范式）/ worker（后台 Worker），可为数组
model: m_default  # 可选：Worker 派发时使用的模型 id
loop_end_max_retry: 1         # on_loop_end 检查未通过时的最大重试轮数（默认 1）
hooks:
  on_build_system_prompt:
    - injection: { content: "你是一个严谨的助手。" }
  on_input_received:
    - keyword_check: { keyword: "周报", type: user, successed_prompt: "用户要写周报：先列出数据来源与周期，再按模板生成。", failed_prompt: "本次输入与周报无关，不要生成周报。" }
  on_loop_start:
    - skill_info: { skills: ["my-skill"], failed_prompt: "缺少技能，请先获取。" }
  on_loop_end:
    - tool_use_check: { name: "finish_task", parameter_check: "summary", failed_prompt: "你必须调用 finish_task 并给出 summary 才能结束。" }
```

> 上面 `keyword_check` 里的 `failed_prompt` **只是为了展示「未命中」分支**。`on_input_received` 每轮用户输入都会执行，写了 `failed_prompt` 就意味着每次未命中都要注入一条消息、持续消耗 token。实际使用中除非这条「无关提示」确有价值，否则**不必设置 `failed_prompt`**（未命中时什么也不注入）。

### 顶层字段

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 安装标识，与文件名一致 |
| `description` | 建议 | 一句话描述 |
| `enable` | 否 | `main` / `worker`，可为数组（如 `[main, worker]`），缺省 `main` |
| `model` | 否 | Worker 派发时使用的模型 `id`，须存在于 `model.json` 的 `models` 列表；缺省用列表默认模型 |
| `loop_end_max_retry` | 否 | `on_loop_end` 检查未通过时的最大重试轮数，默认 1，须 `>= 0` |
| `hooks` | 是 | 阶段 → hook 列表的映射 |

`enable` 含 `main` 的 YAML 出现在主聊天范式列表、可被会话热切换；含 `worker` 的可作为后台任务派发（`executor` + `worker_kind=worker`），但不出现在聊天范式选择里（插件管理的 AgentLoop 列表会带上它们，便于查看与编辑）。内置 `default_worker` 即 `enable: worker`，提示词与 `default` 同构（去掉后台不可用的 `@SOUL` 与 `purrcat-genui` 技能），省略 `executor` 时任务默认派发给它；另有内置 `visual_worker`，自带 chrome-devtools MCP 工具名注入，用于真实浏览器里的视觉验收。内置 worker 与 `default.yaml` 一样由系统维护，启动时与随包模板不一致会直接覆盖。

进化工厂的 AgentLoop 编辑页右下角有一张设置卡片，可直接编辑 `model`、`enable`（多选）和 `description`；其余顶层字段保持原样。

---

## 3. 阶段（stage）清单（专有词汇表 · 阶段）

`hooks` 的键即阶段名，全部可选、按需声明：

| 阶段 | 时机 | 典型 hook |
| --- | --- | --- |
| `on_build_system_prompt` | 构建系统提示时 | `injection`、`skill_info`、`mcp_info` |
| `on_input_received` | 收到用户输入时（携带本批 `received_messages`） | `keyword_check`、`injection`、`search` |
| `on_loop_start` | 本轮用户输入落盘后、主循环开始前 | `injection`、`skill_info`、`file_operation` |
| `on_loop_epoch` | 循环内每一 epoch（每次模型调用）前 | `injection`、`file_operation`、`command_run` |
| `on_tools_executed` | 本批工具执行完成后 | `tool_use_check`、`injection` |
| `on_loop_end` | 一轮循环结束判定时 | `tool_use_check`、`file_operation` |

> `on_build_system_prompt` 的**作用域**：主 Agent 会话里它是 system 头部；但在 **graph（任务图）的 `agent_loop` 节点**里，它的输出会被包成一条 **role=user、type=system_input 的消息卡片**、只在「从零开始的会话」时追加到上游输入末尾（不占 system 位、不破坏 KV Cache）。两个场景都照常写这个阶段即可，无需为 graph 改写范式。

---

## 4. hook 类型（专有词汇表 · 动作）

每个 hook 是一个「单键对象」：`<action>` 为键，值为该 action 的参数对象。

### 4.1 注入类

| action | 参数 | 说明 |
| --- | --- | --- |
| `injection` | `content` | 直接注入提示文本；`content` 支持 `@引用`（`@MEMO` / `@MEMO3` 注入最近 n 条短期记忆与事件，默认 5） |

### 4.2 知识包/检索类

| action | 参数 | 说明 |
| --- | --- | --- |
| `skill_info` | `skills`、`type`、`failed_prompt` | 拼装指定技能的知识；`type: info`（默认）只给名称与描述，`type: full` 注入整份 SKILL.md；缺失时给 `failed_prompt` |
| `mcp_info` | `mcp_servers`、`type`、`failed_prompt` | 拼装指定 MCP 服务器的工具知识；`type: info`（默认）只给工具名，`type: full` 额外给描述与参数 schema；缺失时给 `failed_prompt` |
| `search` | `query`、`route`、`limit`、`min_score` | 调 Search 工具检索并注入结果；`route` ∈ `skill` / `mcp` / `memory` / `local`（技能+MCP）/ `web` / `all`（并行搜 `local` 与 `memory` 后合并），默认 `local`；`limit` 为每条路由返回条数（默认 5，范围 1–15）；`min_score` 为置信度阈值（默认 0.30，范围 0–1，对全部路由生效；`memory` 会按事件向量相似度过滤） |

### 4.3 检查/反馈类

| action | 参数 | 说明 |
| --- | --- | --- |
| `tool_use_check` | 见下方分阶段说明 | 检查本轮是否调用了工具 `name`（可要求特定参数 `parameter_check`）；`on_tools_executed` 只配 `successed_prompt`（使用提示），`on_loop_end` 只配 `failed_prompt` 与 `max_count` |
| `keyword_check` | `keyword`、`type`、`successed_prompt`、`failed_prompt` | in检查：看本批输入里有没有 `keyword`，`type` 只检查该类型的消息（留空不限）；只做提示注入、不拦截输入（见下方「in检查的语义」）|
| `file_operation` | `action`、`path`、`content`、`failed_prompt` | 文件检查/操作，`action` ∈ `read` / `exist_check` / `write_in` / `add_in` / `delete` |
| `command_run` | `command`、`args` | 把 `command` + `args` 交给常驻终端执行（与「文件管理」终端共用同一个 shell）；不截获输出、不参与通过/不通过判断，也不注入任何提示（`on_loop_epoch` 常用）|

> `tool_use_check` 在 `on_tools_executed` 只看当前这批工具调用，只配 `successed_prompt`（使用提示）：
> 命中时注入「已检测到工具调用：X」，未命中时静默放行；该阶段不写 `failed_prompt` / `max_count`。
> 在 `on_loop_end` 看整轮累计，只配 `failed_prompt` 与 `max_count`（通过时提示会被清空，`successed_prompt` 不生效）。

### 4.4 其它通用参数

- `delay`：仅在第 `delay` 个 epoch 执行一次，适合“开局交底”。
- `interval`：每 `interval` 个 epoch 执行一次，适合周期性提醒。
- `delay` 与 `interval` **只能二选一**；同时写会被校验器判 error。
- `max_count`：仅 `on_loop_end` 的检查类动作，表示一轮内允许不通过的最大次数，
  默认 `1`；超过后放弃拦截，避免同一条件无限反复报错。其它阶段不提供该参数。

### 4.5 检查类动作的通用语义（重点：提示词才是它的产出）

- 检查类动作——`tool_use_check`、`keyword_check`、`file_operation` 的 `read` / `exist_check` / `delete`、`skill_info`、`mcp_info`——负责判断通过 / 不通过，并在需要时注入提示。`file_operation` 只使用 `failed_prompt`；`tool_use_check` 在 `on_tools_executed` 只用 `successed_prompt`、在 `on_loop_end` 只用 `failed_prompt`；`keyword_check` 可用 `successed_prompt`。`command_run` 不属于检查类，只负责执行。
- 因此**不写提示词的检查等于白写**：条件不通过时既没有回打理由，也没有任何内容注入给模型。除「纯放行的闸门」和 `on_tools_executed` 的 `tool_use_check` 外，都应写出 `failed_prompt`。
- 各阶段「不通过」的后果不同：

  | 阶段 | 不通过时的后果 | 提示词效果 |
  | --- | --- | --- |
  | `on_tools_executed` | 工具已经执行完；失败只追加提示并继续循环，不能撤销本次调用 | 其它检查注入 `failed_prompt`；`tool_use_check` 未命中时静默放行 |
  | `on_loop_end` | 未达 `loop_end_max_retry` 上限时整轮打回重试（系统另附一条通用打回提示）| 注入 `failed_prompt`；通过时静默放行 |
  | `on_input_received` | **不拦不挡，只做提示**（不决定循环能否结束）| 命中注入 `successed_prompt`，未命中注入 `failed_prompt` |

### 4.6 in检查（`keyword_check`）的语义（重点）

- 它检查的是**输入侧**：本批 `type=user` 的输入消息里有没有 `keyword`——不检查模型输出，也不检查文件。
- 输入 = 真人 / 传感器等 `type=user` 的消息（每批 1 条或多条）；钩子自己注入的提示消息（`workflow_hint`）、`on_loop_end` 的打回提示等系统注入**不会触发本阶段**，无需再靠 `type: user` 去排除它们。
- 命中即通过、未命中即不通过，但它**不拦截输入、不阻塞流程、不影响循环能否结束**，唯一作用是往历史里追加一条提示，用来做**输入分诊**。
- 只在 `on_input_received` 上有意义：其他阶段拿不到本批输入，会**恒定判为「未命中」**并一直注入 `failed_prompt`。

```yaml
on_input_received:
  # 输入分诊：用户提到「周报」才引导周报流程；没提到也要明确告诉模型别乱走流程
  - keyword_check:
      keyword: "周报"
      type: user
      successed_prompt: "用户要写周报：先列出数据来源与周期，再按模板生成。"
      failed_prompt: "本次输入与周报无关，不要生成周报，按用户真实诉求处理。"
```

### 4.7 `@引用` 语法（`injection.content` 内可直接使用）

| 引用 | 含义 |
| --- | --- |
| `@RULES` | 系统规则 |
| `@SOUL` | 人格/灵魂设定 |
| `@MEMORY` | 用户画像（`memory.db` 的 profiles） |
| `@MEMO` / `@MEMOn` | 最近 n 条短期记忆与事件（优先 memo.json 的 `short_term` / `event`，缓存无事件时回退事件库），默认 5，最多 30 |
| `@SYS` | 系统提示 |
| `@USERQUERY` | 本轮用户输入 |
| `@TASKSPACE` | 任务空间（仅 `enable` 含 `worker` 的范式可用；`main` 会校验报错） |
| `@PLAN` | BrainStorm 总计划（每次调用 BrainStorm 刷新；无计划时返回「暂无 BrainStorm 计划」） |
| `@BUDGET` | 当前上下文占用率；低于 70% 时形如 `当前上下文占用率：38%`，达到 70% 时追加收尾与 `compact` 警告；无 agent 上下文时返回 `当前上下文占用率：0%` |

主 Agent、subagent 与后台 harness 任务在上下文达到模型窗口 90% 时，会在下一次模型请求前强制进入记忆总结，不依赖 `@BUDGET` 警告或 `Memo(add)`；压缩前的历史会原样归档，不会直接丢弃。

---

## 5. 完整示例（带重试的“必须调工具才能结束”）

```yaml
name: strict-finish
description: 强制 Agent 调用 finish_task 并提供 summary 才允许结束
loop_end_max_retry: 1
hooks:
  on_build_system_prompt:
    - injection: { content: "@RULES\n你必须在结束前调用 finish_task。" }
  on_loop_epoch:
    - injection:
        content: "当前进度：{{@TASKSPACE}}"
        interval: 3
  on_loop_end:
    - tool_use_check:
        name: "finish_task"
        parameter_check: "summary"
        failed_prompt: "尚未调用 finish_task 或缺少 summary 参数，请补齐后重试。"
```

---

## 6. 使用与接口

- 列出/读取/保存：`GET /api/paradigms`、`GET/POST /api/paradigms/{name}`。
- 会话热切换：`POST /api/sessions/{session_id}/paradigm`（切换后 KV Cache 前缀保持，冷启动更快）。
- 默认范式：`~/.purrcat/paradigms/default.yaml`；用户未提供时回退到内置 `src/agent/system_rules/default.yaml`。
  该文件同时是首启播种与「恢复默认」的唯一模板来源；进化工厂的 Agent Loop 页仅在默认 `default.yaml`
  页面显示「恢复默认」按钮，调用 `POST /api/paradigms/reset` 覆盖回模板，其它自定义 loop 不受影响。

