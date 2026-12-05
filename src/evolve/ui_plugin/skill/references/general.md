# 常用接口

80% 的插件只会用到这一页。参数细节按需查同目录的 `api-params.md` 等文件。

```js
const res = await callAction('chat.send', { message: '你好' });
if (!res || !res.ok) throw new Error((res && res.error) || '调用失败');
```

宿主能力走 `callAction`；业务数据直接 `fetch('/api/*')`。

## 发消息给 Agent

```js
await callAction('chat.send', { message: '把这份记录整理一下' });
```

- `session_id` 可省略，默认当前会话。
- 返回只代表消息已受理，不代表 Agent 处理完。
- 中断：`POST /api/chat/interrupt`。
- 需要处理结果时轮询 `GET /api/sessions/{id}/status`，并加超时。

## 派发后台任务

```js
const res = await fetch('/api/tasks/run', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    task_name: 'weekly-report',
    executor: 'default_worker',
    inputs: { prompt: '整理本周事项' },
    plugin_id: 'my-plugin'
  })
});
```

`executor` 可省略；`plugin_id` 用于把来源记为 `ui:<id>`。

## 任务列表与状态

| 目的 | 接口 |
| --- | --- |
| 列表 | `GET /api/tasks` |
| 状态 | `GET /api/tasks/{id}/state` |
| 日志 | `GET /api/tasks/{id}/log` |
| 耗时 | `GET /api/tasks/{id}/elapsed` |
| 停止 | `POST /api/tasks/{id}/stop` |
| 删除 | `DELETE /api/tasks/{id}` |
| 产物 | `GET /api/tasks/{id}/artifact?uri=<uri>&mime=<mime>` |

没有任务事件推送，轮询时做退避和超时。

## 蓝色链接

| 链接 | 调用 |
| --- | --- |
| http / https | `callAction('browser.openUrl', { url })` |
| 本地文件 | `callAction('preview.openFile', { path })` |
| 外部浏览器 | `callAction('browser.openExternal', { url })` |

渲染 Markdown 时拦截 `<a>` 点击，按协议走上面三个；目前没有“在系统资源管理器中显示”的动作。

## 文件路径

```js
const paths = await callAction('dialog.files');       // 多选文件
const dirs  = await callAction('dialog.folder');      // 文件夹
const got   = await callAction('dialog.resolveFiles', { files: fileList });
```

- 返回绝对路径；后端、Agent、插件同机，**不要**上传或转 base64。
- 把路径直接写进消息即可交给 Agent。
- 拖到聊天输入框用 `application/x-purrcat-file`，payload 为 `{ path, name, isDir }`。

## 配置与设置

- 读：`callAction('config.get', { plugin_id: '自己的id' })`
- 写：`callAction('config.set', { plugin_id, config })`
- 变更：监听 `configApply`
- 打开设置：`callAction('settings.open', { tab: 'plugins' })`

配置读写只用自己的 `plugin_id`。

## 自带后端与生命周期

- 调后端：`callAction('plugin.rpc', { plugin_id, handler, payload })`
- 卸载：收到 `host.unmount` 后清定时器、断轮询。
- 原生视图：收到 `host.nativeCover` 且 `covered` 为真时隐藏自绘浮层。
