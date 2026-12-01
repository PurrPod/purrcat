# 运行时模型与 YAML 结构

## 运行时模型

- Agent 每轮循环依次触发若干**阶段（stage）**；每个阶段可挂若干 **hook**，按声明顺序执行。
- hook 三种典型作用：**注入**内容、**检查**并决定循环能否结束、**反馈**（通过/失败提示词）。
- 命中 `on_loop_end` 的检查不满足时，若未达 `loop_end_max_retry` 上限，本轮回打重试。
- 范式支持**会话级热切换**，且切换前后系统提示前缀保持一致（不破坏 KV Cache）。

## YAML 结构

```yaml
name: <name>                      # 安装标识，必须与本文件名一致
description: 一句话中文描述
enable: main                       # main（聊天范式）/ worker（后台派发），可为数组
model: openai:deepseek-v4-flash    # 可选：worker 派发时使用的 task 段模型
path: agent_vm                     # 执行环境标识（保持默认即可）
loop_end_max_retry: 3              # on_loop_end 检查未通过时的最大重试轮数（可选）
hooks:                             # 阶段 → hook 列表（必填、非空）
  on_build_system_prompt:
    - injection: { content: "@RULES" }
  on_input_received:
    - keyword_check:                 # in检查：只看本批输入，命中/未命中都靠提示词生效
        keyword: "周报"
        type: user                    # 只看真实用户消息（留空则不限类型）
        successed_prompt: "用户要写周报：先列出数据来源与周期，再按模板生成。"
        failed_prompt: "本次输入与周报无关，不要生成周报，按用户真实诉求处理。"
  on_loop_start:
    - skill_info: { skills: ["my-skill"], failed_prompt: "缺少技能，请先获取。" }
  on_loop_end:
    - tool_use_check:
        name: "Memo"                   # 必须是宿主机原生工具名
        parameter_check:               # 检查项列表：任一项匹配即算「用了且满足条件」
          - action: "add"              # 一项内多个键需同时满足（精确相等）
        successed_prompt: "记忆已更新。"
        failed_prompt: "结束前请先用 Memo 记录本轮经验。"
```

## 顶层字段

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 安装标识，与文件名一致 |
| `description` | 建议 | 一句话描述 |
| `enable` | 否 | `main` / `worker`，可为数组（如 `[main, worker]`），缺省 `main` |
| `model` | 否 | Worker 派发时使用的模型名，须存在于 `model.json` 的 task 段；缺省用 task 段默认模型 |
| `path` | 建议 | 执行环境，保持 `agent_vm` |
| `loop_end_max_retry` | 否 | `on_loop_end` 检查未通过时的最大重试轮数 |
| `hooks` | 是 | 阶段 → hook 列表的映射，非空 |

- `enable` 含 `main`：出现在主聊天范式列表，可被会话热切换。
- `enable` 含 `worker`：可作为后台任务被派发（`executor` = 本文件名，`worker_kind=worker`），
  但不出现在聊天范式列表、也不能被切换为聊天范式。
- 两者都写即两用；仅写 `worker` 适用于专职后台单元。
