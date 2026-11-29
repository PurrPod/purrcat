// 网页链接路由到内置浏览器面板
import { broadcast } from './bus.js';
import { tileMode } from './layout.js';
import { openPanelTab, panelState, thirdPartyContainerPlugin } from './panel.js';
import { HOST, frames, groupState } from './state.js';
import type { PluginDescriptor, PluginFrame } from './types.js';

// panel.ts 的 panelState 尚未标注类型（被推断为 null），这里按其在 panel.ts 中的真实结构
// 做模块内类型收窄：面板插件描述（p）在归一化后必然带 slot，帧表来自 mountFrame
interface PanelPluginRef extends PluginDescriptor {
  slot: string;
}
interface PanelEntry {
  p: PanelPluginRef;
  [key: string]: unknown;
}
interface PanelStateView {
  plugins: PanelEntry[];
  activeId?: string;
  frames?: Record<string, PluginFrame | undefined>;
  [key: string]: unknown;
}

export let pendingBrowserUrl: string | null = null;   // 待打开的内置浏览器链接（由动作分发/链接路由写入）
export let pendingPreviewFile: string | null = null;  // 待打开的本地文件（交给声明 filePreview 的面板插件）
export let pendingPreviewFolder: string | null = null;  // 待打开的本地文件夹（同一插件，按目录展开）

  // ---- 网页链接路由 ----
  // 聊天历史等插件里的网页链接（target=_blank / window.open）由主进程
  // setWindowOpenHandler 拦下，经 purrcat:open-url 回传到宿主，这里统一交给
  // 「声明了 openUrl 能力的 panel 插件」（内置浏览器）打开，与完整模式同一规则。
  // 宿主不硬编码插件 id：能力由插件在自己的 plugin.json 里声明。
  export function browserPanel(): PanelEntry | null {
    const st = panelState as unknown as PanelStateView | null;
    if (st) return st.plugins.find((x) => (x.p || {}).openUrl) || null;
    // 平铺模式没有容器 state：直接从插件表里找声明了 openUrl 能力的 panel 插件
    if (!tileMode()) return null;
    const p = groupState.plugins.find((x) => (x.slotDef || {}).type === 'panel' && (x as any).openUrl);
    return p ? { p: p as PanelPluginRef } : null;
  }
  export function deliverPendingBrowserUrl() {
    if (!pendingBrowserUrl) return;
    const hit = browserPanel();
    if (!hit) return;
    const st = panelState as unknown as PanelStateView | null;
    const inTile = !st && tileMode();
    if (!inTile && (!st || st.activeId !== hit.p.id)) return;
    const fr = inTile
      ? (frames['panel'] || []).find((f) => f.pluginId === hit.p.id)
      : (st && st.frames && st.frames[hit.p.id]);
    if (!fr || !fr.loaded) return;   // 浏览器帧未加载完：等其 load 回调再投
    const url = pendingBrowserUrl;
    pendingBrowserUrl = null;
    broadcast(inTile ? 'panel' : hit.p.slot, 'browser.openUrl', { url: url });
  }
  export function openUrlInBrowserPanel(url: string) {
    const u = String(url || '').trim();
    // purrcat:// 是本应用自造的虚拟协议，只有后端 envelope.parse_uri 能解析成真实文件；
    // 原样交给 Chromium/系统会被委托给操作系统外壳，Windows 便弹「找不到能打开此链接的应用」。
    // 按既有约定（完整模式 TaskPage / builtin-task）翻译成后端产物端点，再进内置浏览器打开。
    if (/^purrcat:\/\//i.test(u)) {
      const tid = (/^purrcat:\/\/task\/([^/]+)\/node\//i.exec(u) || [])[1];
      const art = '/api/tasks/' + encodeURIComponent(tid || '_unknown') +
        '/artifact?uri=' + encodeURIComponent(u);
      return openUrlInBrowserPanel(new URL(art, location.origin).href);
    }
    const pc = HOST.purrcat;
    const hit = browserPanel();
    // 中栏容器由插件入驻时宿主内置容器已让位（panelState 为空），此时把地址广播给
    // 该容器插件，由它转交给自己的内置浏览器子插件——与内置容器同样在应用内打开。
    // 平铺模式没有容器实体，第三方容器插件不参与链接转交
    const hostCont = (hit || tileMode()) ? null : thirdPartyContainerPlugin();
    // 非网页（mailto:/tel:/file: 等）或面板里没有可用内置浏览器 → 退回系统处理
    if (!/^https?:\/\//i.test(u) || (!hit && !hostCont) || !pc || !pc.browserNewTab) {
      if (pc && pc.openExternal && u) pc.openExternal(u);
      return { status: 'external' };
    }
    if (hostCont) {
      broadcast('panel-container', 'browser.openUrl', { url: u });
      return { status: 'ok' };
    }
    // 浏览器面板未开为标签页则先打开，再激活并投递地址（已打开则仅聚焦）
    // 前置分支已保证：走到这里时要么 hit 存在，要么 hostCont 已在上方 return，故 hit 必不为空
    openPanelTab(hit!.p.id);
    pendingBrowserUrl = u;
    deliverPendingBrowserUrl();
    return { status: 'ok' };
  }

  // ---- 本地文件预览路由 ----
  // 聊天历史里的文件链接交给声明了 filePreview 能力的面板插件；与网页链接同一套
  // 「先开标签页、等帧加载完成再投递」流程，避免页面尚未就绪时事件丢失。
  export function filePreviewPanel(): PanelEntry | null {
    const st = panelState as unknown as PanelStateView | null;
    if (st) return st.plugins.find((x) => (x.p || {}).filePreview) || null;
    if (!tileMode()) return null;
    const p = groupState.plugins.find((x) => (x.slotDef || {}).type === 'panel' && (x as any).filePreview);
    return p ? { p: p as PanelPluginRef } : null;
  }
  let previewRetryTimer: number | null = null;
  let previewRetryCount = 0;
  const PREVIEW_RETRY_MS = 160;
  const PREVIEW_RETRY_MAX = 40;

  function schedulePreviewRetry() {
    if (previewRetryTimer !== null || previewRetryCount >= PREVIEW_RETRY_MAX) return;
    previewRetryCount += 1;
    previewRetryTimer = window.setTimeout(() => {
      previewRetryTimer = null;
      deliverPendingPreviewFile();
    }, PREVIEW_RETRY_MS);
  }

  export function deliverPendingPreviewFile() {
    if (!pendingPreviewFile && !pendingPreviewFolder) return;
    const hit = filePreviewPanel();
    if (!hit) { schedulePreviewRetry(); return; }
    const st = panelState as unknown as PanelStateView | null;
    const inTile = !st && tileMode();
    const fr = inTile
      ? (frames['panel'] || []).find((f) => f.pluginId === hit.p.id)
      : (st && st.frames && st.frames[hit.p.id]);
    // 面板关闭/重开时旧帧可能仍标记 loaded，但已经从 DOM 断开；此时等新帧就绪再投递
    const ready = !!(fr && fr.loaded && fr.el && fr.el.isConnected && fr.iframe && fr.iframe.isConnected);
    if (!ready) { schedulePreviewRetry(); return; }
    // 直接发给刚校验过的帧：frames['panel'] 可能指向被重新挂载前的旧帧，广播会悄悄丢消息
    const target = fr!.iframe!.contentWindow;
    if (!target) { schedulePreviewRetry(); return; }
    const folder = pendingPreviewFolder;
    const path = folder || pendingPreviewFile;
    pendingPreviewFile = null;
    pendingPreviewFolder = null;
    previewRetryCount = 0;
    if (previewRetryTimer !== null) {
      window.clearTimeout(previewRetryTimer);
      previewRetryTimer = null;
    }
    target.postMessage(
      { type: 'event', event: folder ? 'preview.openFolder' : 'preview.openFile', data: { path: path } },
      '*',
    );
  }
  export function takePendingPreviewFile(): string {
    const path = pendingPreviewFile || '';
    pendingPreviewFile = null;
    previewRetryCount = 0;
    if (previewRetryTimer !== null) {
      window.clearTimeout(previewRetryTimer);
      previewRetryTimer = null;
    }
    return path;
  }
  export function takePendingPreviewFolder(): string {
    const path = pendingPreviewFolder || '';
    pendingPreviewFolder = null;
    return path;
  }

  export async function openFileInPreviewPanel(path: string) {
    const p = String(path || '').trim();
    if (!p) return { status: 'noop' };
    // 先用 stat 完成「沙盒 → 宿主机」路径映射，并让后端判定目录/文件。
    // 不能按扩展名猜：Dockerfile、Makefile 没有后缀但仍是文件。
    let real = p;
    let isDir = false;
    try {
      const res = await fetch('/api/filesystem/stat?path=' + encodeURIComponent(p), { cache: 'no-store' });
      if (res.ok) {
        const info = await res.json();
        real = (info && info.real_path) || p;
        isDir = !!(info && info.is_dir);
      }
    } catch (_) { /* 网络异常按文件处理，保持原有行为 */ }
    const hit = filePreviewPanel();
    if (isDir) {
      if (!hit) return { status: 'noop' };
      openPanelTab(hit.p.id);
      pendingPreviewFolder = real;
      pendingPreviewFile = null;
      previewRetryCount = 0;
      deliverPendingPreviewFile();
      return { status: 'ok', folder: real };
    }
    // HTML 走网页通道：交给内置浏览器，不在文件管理插件里当文件预览
    if (/\.html?$/i.test(real)) {
      const url = new URL('/api/filesystem/preview?path=' + encodeURIComponent(real), location.origin).href;
      return openUrlInBrowserPanel(url);
    }
    // 没有文件预览插件时退回内置浏览器直接打开后端预览端点（至少能看到内容）
    if (!hit) {
      const url = new URL('/api/filesystem/preview?path=' + encodeURIComponent(real), location.origin).href;
      return openUrlInBrowserPanel(url);
    }
    openPanelTab(hit.p.id);
    pendingPreviewFile = real;
    pendingPreviewFolder = null;
    previewRetryCount = 0;
    deliverPendingPreviewFile();
    return { status: 'ok' };
  }

