# SPEC-036 应用级弹窗

## 背景

UI 插件有时需要在宿主层面弹出一个提醒或选择框（例如定时事项到点、需要用户确认），
但插件 iframe 不能直接覆盖原生视图，也不应该各自实现一套模态。

## 目标

1. 宿主向所有插件暴露应用级弹窗 API。
2. 弹窗出现时正确处理原生视图遮挡。

## 验收标准

- [ ] AC-1：插件调用 `dialog.message`（`{title, description?, options?, dismissible?}`）弹出应用级弹窗；
  返回 `{option}` 为被选中的选项 id，取消 / Esc / 点遮罩返回 `{option: null}`。
- [ ] AC-2：弹窗是宿主级 DOM 遮罩，任何插件都能看到；出现时触发 `host.nativeCover`，
  关闭后恢复，原生视图不会被遮罩压住。

## 非目标

- 不做系统级通知（Electron Notification）与声音提醒。
- 不做提醒的稍后重发 / 自定义延后时间。
