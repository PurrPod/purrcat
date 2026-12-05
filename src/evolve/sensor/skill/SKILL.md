---
name: purrcat-sensor
description: 开发 PurrCat Sensor（把外部事件注入当前会话的常驻子进程）：写 ACP/JSON-RPC 协议、从 env 读凭证、失败上报、跑协议体检后合并。KernelUpgrade 创建/升级 sensor 时本手册会拷进沙盒根目录的 guide/。
version: 1.0.0
---

# Sensor 开发手册

本目录由 `KernelUpgrade(action="create"|"upgrade", type="sensor")` 拷贝到沙盒根目录的 `guide/`，
不参与运行。插件包在 `<uuid>/<name>/`（`<name>.py` + `sensor_config.json`）。

## 你负责什么

Sensor 是一个独立常驻子进程，由宿主 SensorManager 用 `uv run <name>.py` 拉起，通过 stdin/stdout
的单行 JSON-RPC（ACP 方言）与网关通信：外部事件经 `session/prompt` 注入当前活跃会话，
Agent 回复经 `session/update` 交给你转发到外部渠道。

不适用：给 Agent 增加本地工具 → Skill 的 `scripts/` CLI 工具；界面 → UI 插件；多步编排 → Graph。

## 动手顺序（SOP）

1. **读骨架**：`<name>/<name>.py` 已生成可运行的握手、凭证校验、事件线程与 update 消费循环，
   按 TODO 注释替换真实外部服务逻辑。
2. **查协议**：动手前读 `references/protocol.md`（握手、注入、取消、文件、词汇表）。
3. **核对上游文档**：外部平台接口以官方开发者文档为准，不确定时读 `references/research.md`。
4. **写凭证**：把所需凭证名写进 `<name>/sensor_config.json` 的 `env`（见 `references/config.md`）；
   凭证必须在申请合并前由用户提供并填成真实值。
5. **实现**：网络调用放后台线程；游标/登录态落盘到脚本同目录 state 文件；失败才上报，成功保持静默。
6. **自测**：`cd <uuid> && uv run evals/gateway_probe.py`，失败看 `evals/probe_stderr.log`
   （详见 `references/testing.md`）。
7. **体检**：`KernelUpgrade(action="test", type="sensor", target="<uuid>/<name>")`，全绿后再合并。
8. **合并**：`KernelUpgrade(action="merge", type="sensor", target="<uuid>/<name>")` 申请审批。

## 铁律

- stdout 只能输出协议 JSON-RPC（一行一条）；调试 print 必须走 stderr（`sys.stdout = sys.stderr`）。
- 严禁退出主进程；连接崩溃无限重连，主线程只跑 stdin 读取。
- 凭证一律从环境变量读取，禁止硬编码；代码读到的每个 env 键都必须在 `sensor_config.json` 声明。
- 连接成功保持静默；只有失败（缺凭证、连不上、异常）才用 `session/prompt` 上报详情并带凭证名。
- 有游标/会话状态的必须持久化到脚本同目录 state 文件（sensor 会被热重启）。
- 外部网络调用放后台线程，严禁阻塞 stdin 循环。
- 合并前必须走协议体检；改代码后要重跑。

## 参考索引

| 要实现 / 要查 | 读 |
| --- | --- |
| 握手、注入事件、取消、上传文件、收文件、sessionUpdate 词汇 | `references/protocol.md` |
| `sensor_config.json`、env 凭证、tool_detail、source、合并规则 | `references/config.md` |
| gateway_probe、echo 手测、8 条验收判据、体检产物与未覆盖项 | `references/testing.md` |
| 官方文档核对与开源实现借鉴 | `references/research.md` |

## 自检清单

- [ ] 握手顺序 `initialize`(id=1) → `session/new`(id=2)，所有 prompt 都用回填的 sessionId。
- [ ] stdout 纯净；所有日志在 stderr。
- [ ] 缺凭证/连不上时上报失败详情（含凭证名），进程保持存活。
- [ ] 连上成功不推送任何调试信息。
- [ ] 代码读到的每个 env 键都在 `sensor_config.json` 声明，且已是真实值。
- [ ] 游标/登录态已落盘。
- [ ] `uv run evals/gateway_probe.py` 全绿；改代码后重跑 `KernelUpgrade(action="test", ...)`。
