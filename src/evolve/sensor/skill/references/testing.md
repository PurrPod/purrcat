# 测试与验收

## 沙盒自测：真网关夹具

沙盒根目录已内置 `evals/gateway_probe.py`，它会扮演网关拉起你的 sensor（凭证留空，逼出失败上报路径），
自动核对握手顺序、失败上报、sessionId 回填、stdout 纯净、空转存活：

```bash
cd /agent_vm/sensor_workplace/<uuid>
uv run evals/gateway_probe.py
```

失败项的排查线索在 `evals/probe_stderr.log`（sensor 的 stderr 全量日志）。

## 单条下发手测

需要观察单条下发消息的处理时，可以直接用 echo 手测（在插件包目录内）：

```bash
cd /agent_vm/sensor_workplace/<uuid>/<name>
echo '{"jsonrpc":"2.0","method":"session/update","params":{"update":{"sessionUpdate":"agent_message_chunk","content":{"type":"text","text":"hello"}}}}' | uv run <name>.py
```

## 宿主协议体检

提交 `KernelUpgrade(action="test", type="sensor", target="<uuid>/<name>")` 后，宿主会**亲自扮演网关**
实跑你的 sensor（L0 静态契约 + L1 协议夹具）。判据：

| # | 判据 | 说明 |
| --- | --- | --- |
| 1 | 协议纯净 | stdout 只有合法 JSON-RPC，日志全在 stderr |
| 2 | 永不退出 | 空转与异常输入下进程都存活 |
| 3 | 契约自述 | sensor_config.json 合法，代码读的 env 键全部已声明 |
| 4 | 依赖可装 | `uv run` 能建成环境并完成握手（PEP 723 有效） |
| 5 | 握手时序 | 先 `initialize`(id=1) 再 `session/new`(id=2) |
| 6 | 失败上报 | 缺凭证/连接失败时上报失败详情（含凭证名）；连接成功时静默，不发成功调试信息 |
| 7 | sessionId 回填 | 用 session/new 响应回传的 sessionId 发所有 prompt（回填错会让注入静默失效） |
| 8 | 故障可见 | 异常不崩溃，关键路径日志可读 |

体检产物落在 `iteration-N/`：`report.html`（体检报告）、`benchmark.json`、`handshake.json`
（全量抓包）、`sensor_stderr.log`。

## 未覆盖项

**外部渠道未被 mock**，所以「Agent 回复在渠道里长什么样」「幂等去重」「游标续传」这类真实链路行为
不在自动体检范围内，报告会显式列在「未覆盖项」里——别把它们当成已验证。

体检不通过**不再硬性拦截合并**，只会让合并结果带上一条提醒；但改代码后务必重跑，避免带病上线。
