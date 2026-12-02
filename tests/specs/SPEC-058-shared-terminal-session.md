# SPEC-058：共享终端会话与命令执行

## 背景

`command_run` 过去在 Agent 进程内用 `subprocess.run` 执行 argv，输出要么丢弃、要么回传进上下文，
失败还依赖 `failed_prompt`；文件管理插件也没有终端。用户希望命令只负责“跑”，日志与手动操作
共用后端终端，像 IDE 一样可见。

## 行为

- 后端维护常驻 PTY 会话（默认 `main`），Agent 的 `command_run` 把 `command` + `args` 写进该 shell，
  不截获输出、不判断成功失败、不注入任何提示。
- 文件管理插件的标签栏新增终端按钮，打开 xterm.js 终端并附着 `/api/terminal/ws?session=main`；
  连上后先回放历史输出，断线自动重连，Agent 跑过的命令与手动输入出现在同一个终端。
- 不传 `session` 的旧 WebSocket 行为保持不变：临时 PTY，断开即销毁。
- `command_run` 的 `return_log` / `failed_prompt` / `successed_prompt` / `max_count` 不再有效，
  编辑器不再展示，校验器给出 warn。

## 验收标准

- [ ] AC-1：`command_run` 只把拼接后的命令行交给常驻会话，返回 `success=True` 且 `inject_prompt=""`。
- [ ] AC-2：会话在无 WebSocket 时仍读取并缓存输出，附着后可回放历史且继续接收实时输出。
- [ ] AC-3：文件管理终端通过 `session=main` 连接，与 `command_run` 共用同一个 shell。
- [ ] AC-4：旧字段出现在 YAML 中时校验器 warn，编辑器不再提供这些字段。

## 非目标

- 不实现多终端标签或多会话切换（固定 `main`）。
- 不把命令输出重新注入 Agent 上下文。
- 不改变 `on_loop_end` 其它检查动作的语义。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_hook_prompt_injection.py` | AC-1、AC-4 |
| L0 | `tests/l0/test_terminal_session.py` | AC-2 |
| L0 | `tests/l0/test_evolve_validators.py` | AC-4 |
| 手动 | 文件管理 → 终端按钮 | AC-3 |

## 风险与回滚

- 共用 shell 后，长时间运行的命令会占住终端；回滚方式是恢复 `command_run` 的 `subprocess` 分支并
  移除文件管理的终端入口。
- `xterm` / `xterm-addon-fit` 通过 `scripts/sync-vendor.mjs` 生成到 `shared/`，未安装依赖时插件无法加载终端。
