# 文件 / 数据

宿主、插件前端、插件后端**同机运行**，不需要「上传」文件：

- 拿路径：`dialog.files` / `dialog.folder` 返回绝对路径数组。
- 读内容：把路径放进 `plugin.rpc` 的 payload，后端直接用 `fs` 读；不要前端读成 base64 再塞进 RPC。
- 交给 Agent 读：**直接把绝对路径写进发给 Agent 的消息**（如 `请读取 /path/to/report.pdf`），Agent 会自行读取；
  不需要先上传，也不需要 base64。
- `plugin.rpc` 是单行 JSON stdio，不适合传文件内容，一律传路径。

## 动作

图名称列表直接调用 `GET /api/graphs`；下表只保留需要宿主能力的 action。

| actionId | payload | data |
| --- | --- | --- |
| `dialog.files` | 无 | 绝对路径字符串数组；取消 → `[]`（Electron 外调用抛错） |
| `dialog.folder` | 无 | 文件夹的绝对路径数组；取消 → `[]` |
| `dialog.resolveFiles` | `{files: [File]}`（`<input type=file>` 选好的 File） | `{paths: [...]}` |
| `dialog.pickWallpaper` | 无 | 上传后的后端 JSON；取消 → `null` |
| `dialog.message` | `{title, description?, options?: [{id, label, kind?}], dismissible?}` | `{option: string \| null}`，返回选中项 `id`；取消/关闭 → `null` |
| `preview.openFile` | `{path}` | `{status:"ok"}`（目录 → `preview.openFolder`；文件 → 声明 `filePreview` 的面板插件） |
| `preview.takePendingFile` | `{}` | `{path}`（取走并清空待预览文件） |
| `preview.takePendingFolder` | `{}` | `{path}`（取走并清空待打开文件夹） |

## 拖拽到聊天

文件管理插件的文件行支持拖到聊天输入框：drag payload 使用 `application/x-purrcat-file`
（JSON：`{ path, name, isDir }`），聊天插件读取后以 `file-quote` 引用入输入区。
