# 内置浏览器

原生视图，仅 Electron 主窗口可用。插件 iframe 卸载时宿主会自动 `browser.closeAll`，但自己主动清理更稳妥。

| actionId | payload | data |
| --- | --- | --- |
| `browser.available` | 无 | `{available: boolean}` |
| `browser.newTab` | `{url}` | `{tabId}` |
| `browser.closeTab` | `{tabId, nextTabId?}` | `{status:"ok"}` |
| `browser.switchTab` | `{tabId}` | `{status:"ok"}` |
| `browser.navigate` | `{tabId, url}` | `{status:"ok"}` |
| `browser.reload` / `browser.goBack` / `browser.goForward` | `{tabId}` | `{status:"ok"}` |
| `browser.bounds` | `{x, y, w, h, abs?}`（`abs=1` 时 x/y 为窗口绝对坐标，否则相对插件 iframe） | `{status:"ok"}`；被滚出内容区时按剩余可见宽度截断，完全不可见或无法换算来源时隐藏并返回 `{status:"hidden"}` |
| `browser.hide` | 无 | `{status:"ok"}` |
| `browser.closeAll` | 无 | `{status:"ok"}`（关闭全部标签） |
| `browser.pickStart` | `{tabId}` | `{imageDataUrl, width, height, viewportCssWidth, viewportCssHeight}` |
| `browser.pickEnd` | `{tabId}` | `{status:"ok"}` |
| `browser.locate` | `{tabId, x, y}` | 元素定位结果；不可用 → `null` |
| `browser.pickElement` | `{tabId, x, y}` | `{outerHTML, innerText, attributes, cssSelector, rect}`；不可用 → `null` |
| `browser.openExternal` | `{url}` | `{status:"ok"}`（系统浏览器打开） |
| `browser.openUrl` | `{url}` | 统一链接路由结果（http → 内置浏览器） |

注意：

- 不要用 iframe 加载宿主自身页面（`/api/*` 除外），会递归嵌套。
- 收到 `host.nativeCover` 时隐藏自绘浮层，给原生视图让位。
