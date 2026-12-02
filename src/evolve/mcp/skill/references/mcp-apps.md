# MCP Apps（进阶：交互卡片）

> 默认不要实现。只有用户明确要求“在聊天里显示可交互卡片/图表/表单/播放器”时才读本页。

MCP Apps 是 MCP 的可选扩展：工具返回的不只是文本，还可以声明一个 `ui://` HTML 资源，
宿主把它渲染在聊天的 iframe 里。它适合“要操作、要探索、要持续更新”的内容，不适合替代普通
文本结果。

## 什么时候用

- 复杂数据探索：地图、热力图、可下钻的图表；
- 多选项配置：一次性展示表单、默认值与校验；
- 富媒体查看：PDF、3D、图片预览；
- 实时监控：仪表盘、日志、状态持续刷新；
- 多步工作流：逐条审批、导航、操作按钮与跨交互状态。

纯文本或 `structuredContent` 能满足时，不要用 MCP Apps。

## PurrCat 的支持范围

- 工具定义里带 `_meta.ui.resourceUri`（指向 `ui://...`）时，调用成功后宿主读取该 UI 资源，
  按 `tool_call_id` 落盘为 HTML 与调用载荷两份旁路文件。
- 聊天历史把该工具消息渲染为 iframe，并完成最小桥接：
  `ui/initialize` / `initialized` / `tool-input` / `tool-result` / `size-changed` / `tools/call`。
- App 发起的工具调用只允许命中**该 App 所属 MCP Server** 的工具，由
  `POST /api/mcp/apps/{app_id}/call` 代理。
- 不做资源订阅、Host 端 UI 权限提示、多 App 通信。

## 最小实现步骤

1. 先按普通工具写好功能与 evals；确认没有交互卡片也能完成任务。
2. 准备单文件 HTML（内联 JS/CSS），只加载 `_meta.ui.csp` 允许的外部来源。
3. 在工具定义中声明 `_meta.ui.resourceUri`，指向一个 `ui://` 资源；具体装饰器写法以当前
   SDK 文档为准，不要手改协议字段名。
4. App 通过 postMessage 桥接读取 `tool-input` / `tool-result`，需要新数据时发 `tools/call`。
5. 用真实宿主验证：卡片能渲染、能调用同 Server 工具、尺寸变化正常、无控制台报错。

## 安全与边界

- App 运行在宿主控制的 sandbox iframe 中，不能访问父页面 DOM、Cookie 或 LocalStorage。
- 不要把密钥写进 HTML；App 侧只拿调用载荷，不直接读服务端 env。
- 默认只做单文件 HTML，不引入构建链；需要框架时再和用户确认。

官方文档：<https://modelcontextprotocol.io/extensions/apps/overview>
