// electron/main.js
// PurrCat 主进程：主窗口 + Python 后端 sidecar + 多 Tab WebContentsView 内置浏览器
// 安全：contextIsolation=true，nodeIntegration=false，前端只能用 preload 暴露的 window.purrcat

const { app, BrowserWindow, Menu, dialog, ipcMain, WebContentsView, session, shell, clipboard } = require('electron');
const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');
const http = require('http');
const os = require('os');
const crypto = require('crypto');
const {
  DEFAULT_API_PORT,
  findAvailablePort,
  parsePort,
} = require('./api-port.cjs');

// 关掉 Chromium 的 HTTP→HTTPS 自动升级：后端跑明文 http://localhost，
// 升级会导致 ERR_SSL_PROTOCOL_ERROR。必须在 app ready 前设置。
app.commandLine.appendSwitch('disable-features', 'HttpsUpgrades');

// 🌟 开放本地 CDP 调试端口（仅回环地址）：让 chrome-devtools-mcp 通过
//    --browser-url=http://127.0.0.1:9222 连到本应用的内置浏览器 WebContentsView，
//    从而让 callmcp 操作的是应用内置浏览器，而不是另起一个外部 Chrome。
//    必须在 app ready 前设置。仅监听 127.0.0.1，不对外暴露。
app.commandLine.appendSwitch('remote-debugging-address', '127.0.0.1');
app.commandLine.appendSwitch('remote-debugging-port', '9222');

// 🌟 GPU 兼容防御：部分老旧/异常显卡驱动上 Chromium GPU 进程反复崩溃，
// 表现为主窗口大片空白/卡死（实测用户机器复现：顶部标题栏渲染、主体全白）。
// 检测到 GPU 进程崩溃时写入标记并自动重启，下次启动禁用硬件加速（软渲染）。
const GPU_FLAG = path.join(app.getPath('userData'), 'gpu-disabled.flag');
if (fs.existsSync(GPU_FLAG)) {
  app.disableHardwareAcceleration();
}

const IS_DEV = !!process.env.ELECTRON_DEV;
// 卸载模式：由开始菜单「卸载 PurrCat」或「应用和功能」以 PurrCat.exe --uninstall 拉起，
// 只显示卸载界面，不启动后端、不抢单实例锁
const IS_UNINSTALL = process.argv.includes('--uninstall');
const UNINSTALL_QUIET = IS_UNINSTALL && process.argv.includes('--yes');

let apiPort = DEFAULT_API_PORT;
let backendConfigError = null;

function getProdUrl() {
  return `http://127.0.0.1:${apiPort}`;
}

// 极简宿主（纯静态，后端托管）—— 随 apiPort 动态，端口 fallback 后仍指向正确后端
function getMinimalUrl() {
  return `${getProdUrl()}/minimal/`;
}

// ===== 单实例锁 =====
// 🌟 旧实例未退干净（退出被注入 DLL 卡死等）时用户再点图标会双开：
// 新后端绑不上 API 端口，前端实际连的是旧后端 —— 旧后端持有安装 uv/node 之前的
// 过期环境变量，MCP/Sensor 子进程全部拉不起来，用户只能重启电脑才恢复。
// 加锁后第二实例只聚焦已有窗口，不重复拉后端。
if (!IS_UNINSTALL && !app.requestSingleInstanceLock()) {
  app.quit();
}
app.on('second-instance', () => {
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  }
});

// 应用图标（exe/安装包已由 electron-builder 打上 app.ico，这里给窗口/任务栏用）
const APP_ICON = path.join(__dirname, 'app.ico');

let mainWindow = null;
let backendProcess = null;

// ===== 内置浏览器 Tab 状态 =====
// tabs: tabId -> { view: WebContentsView, url, title }
const tabs = new Map();
let activeTabId = null;
// 内置浏览器容器的 bounds（相对主窗口内容区的 CSS 像素），由前端 browserSetBounds 同步
let currentBounds = { x: 0, y: 0, width: 0, height: 0 };
let currentScale = 1; // 最近一次 browser:set-bounds 传来的 scale，showView 时配套恢复 zoomFactor
let _boundsInitialized = false; // 前端是否已发送过至少一次 browser:set-bounds
const OFFSCREEN = { x: -10000, y: 0, width: 1, height: 1 };
const _pickModeTabs = new Set();
const _inspectListeners = new Map(); // tabId -> cleanup function (CDP inspect mode)
let detachedWin = null;
let browserDetached = false;
let browserHidden = false; // 面板是否处于隐藏状态（browser:hide 置 true，set-bounds 重新可见时复位）
// 面板最近一次有效上报 bounds 的时间：作为可见性租约，插件/宿主失联后自动收起视图
let lastBoundsAt = 0;
const VIEW_LEASE_MS = 2500;

function getTargetWin() {
  return (browserDetached && detachedWin && !detachedWin.isDestroyed()) ? detachedWin : mainWindow;
}

function updateDetachedBounds() {
  if (!detachedWin || !activeTabId) return;
  const [w, h] = detachedWin.getContentSize();
  const HEADER_H = 48;
  const t = tabs.get(activeTabId);
  if (t) {
    // pick 模式下 view 已移到屏外，不要拉回（否则会盖住 overlay）
    if (_pickModeTabs.has(activeTabId)) return;
    t.view.setBounds({ x: 0, y: HEADER_H, width: w, height: h - HEADER_H });
    try { t.view.webContents.setZoomFactor(1); } catch (_) {}
  }
}

function reattachBrowser() {
  if (!detachedWin) return;
  // 先把所有 view 设为 OFFSCREEN，重置 zoomFactor，防止独立窗口的大 bounds 或 zoom 残留
  for (const [id, t] of tabs) {
    _pickModeTabs.delete(id); // 清理 pick 状态
    // 清理 CDP inspect 监听
    const cleanup = _inspectListeners.get(id);
    if (cleanup) { cleanup(); _inspectListeners.delete(id); }
    try { t.view.webContents.setZoomFactor(1); } catch (_) {}
    t.view.setBounds(OFFSCREEN);
    try { detachedWin.contentView.removeChildView(t.view); } catch (_) {}
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.contentView.addChildView(t.view);
      t.win = mainWindow;
    }
  }
  browserDetached = false;
  // 🌟 不再主动 showView：若用户当前不在聊天页（ChatPage 未挂载），
  //    没有面板会重新挂载来接管这个 view，它就会直接显示在主窗口盖住当前页面。
  //    改为标记 browserHidden=true：所有 view 保持屏外，
  //    前端收到 browser:reattached 重新挂载面板后，set-bounds 会用
  //    currentBounds + currentScale 恢复 bounds/zoom（跨窗口 DPI 重设逻辑不变）。
  browserHidden = true;
  // 通知前端恢复面板，前端会重新挂载 AgentBrowserPanel 并触发 sync 更新 bounds
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('browser:reattached');
  }
  const w = detachedWin;
  detachedWin = null;
  w.removeAllListeners('close');
  w.destroy();
}

function showView(tabId) {
  const t = tabs.get(tabId);
  if (!t) return;
  // 面板已隐藏（关闭容器 / 切到其它面板 / 卸载中）：任何迟到的显示请求都不能把视图拉回屏幕
  if (browserHidden && !browserDetached) return;
  if (browserDetached && detachedWin) {
    updateDetachedBounds();
  } else if (mainWindow && _boundsInitialized) {
    // 只有前端已发送过 browser:set-bounds 后才设置 bounds，
    // 否则 currentBounds 还是 {0,0,0,0}、currentScale 还是初始值 1，
    // 会导致 view 短暂以 100% 缩放显示在 (0,0) 位置——这就是"偶尔网页很大"的根因
    t.view.setBounds(currentBounds);
    try { t.view.webContents.setZoomFactor(currentScale || 1); } catch (_) {}
  }
  // 🌟 主动聚焦：Electron 31 的 WebContentsView 点击不会转移键盘焦点（宿主页面一直持有），
  //    页面 document.hasFocus()=false → requestPointerLock 抛 WrongDocumentError，
  //    表现为"游戏只能看不能玩"（FPS 视角锁不了鼠标）
  try { t.view.webContents.focus(); } catch (_) {}
}

function hideView(tabId) {
  const t = tabs.get(tabId);
  if (!t) return;
  // pick 模式下保持 1280x800，不要缩成 1x1（否则视口变化导致布局错乱，后续 locate 会偏）
  if (_pickModeTabs.has(tabId)) {
    t.view.setBounds({ x: -20000, y: -20000, width: 1280, height: 800 });
  } else {
    t.view.setBounds(OFFSCREEN);
  }
}

// 🌟 视图对账：强制收敛到唯一不变式——只有 activeTabId 对应的 view 在屏幕上，其余全部屏外。
//    tab 操作后调用，无论此前前后端状态如何错位（异常/竞态残留/幽灵 tab），都能自愈。
//    面板隐藏时保持全部屏外；pick 模式的 view 保持 1280x800 屏外截图布局。
function reconcileViews() {
  for (const id of tabs.keys()) {
    if (id !== activeTabId) hideView(id);
  }
  if (!activeTabId) return;
  if (browserHidden && !browserDetached) return; // 面板已隐藏：等重新挂载后的 set-bounds 恢复
  if (_pickModeTabs.has(activeTabId)) return;    // pick 模式：保持截图布局，不拉回屏幕
  showView(activeTabId);
}

// 可见性租约：面板只要还在显示，就会持续上报 bounds 续约。
// 快速切面板 / 关容器 / 宿主忙住导致 hide 指令丢失时，租约到期自动把视图移出屏幕，
// 避免原生视图永久盖在界面上且无入口关闭。
function enforceViewLease() {
  if (browserDetached || browserHidden || !activeTabId || !lastBoundsAt) return;
  if (Date.now() - lastBoundsAt <= VIEW_LEASE_MS) return;
  browserHidden = true;
  for (const id of tabs.keys()) hideView(id);
}
setInterval(enforceViewLease, 1000);

// 🌟 宿主整页刷新（Ctrl+R / F5 / 崩溃自愈重载）时的原生图层清场：
//    内置浏览器的 WebContentsView 是主进程的原生图层，不随宿主页面刷新而销毁。
//    刷新后宿主 DOM 全部重建、浏览器面板已不存在，但旧视图仍停留在刷新前的 bounds 上，
//    表现为「浏览器画面溢出、贴在/盖住前端页面」，且没人再引用这些 Tab（常驻内存泄漏）。
//    因此在主 frame 每次开始导航时立即销毁全部内置浏览器 Tab 并复位 bounds 状态，
//    刷新完成后由插件重新建 Tab、重新上报 bounds，界面自然恢复正常。
function resetBrowserForHostReload() {
  if (browserDetached) return; // 独立窗口内的视图归独立窗口维护，不受主窗口刷新影响
  browserHidden = true;
  _boundsInitialized = false;
  currentBounds = { x: 0, y: 0, width: 0, height: 0 };
  currentScale = 1;
  lastBoundsAt = 0;
  for (const [id, t] of tabs) {
    _pickModeTabs.delete(id);
    const cleanup = _inspectListeners.get(id);
    if (cleanup) { cleanup(); _inspectListeners.delete(id); }
    try {
      const win = getTargetWin();
      if (win && !win.isDestroyed()) win.contentView.removeChildView(t.view);
    } catch (_) {}
    try { t.view.webContents.destroy(); } catch (_) {}
  }
  tabs.clear();
  activeTabId = null;
}

function pushTabEvent(payload) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('browser:tab-event', payload);
  }
  if (detachedWin && !detachedWin.isDestroyed()) {
    detachedWin.webContents.send('browser:tab-event', payload);
  }
}

// ===== 后端 sidecar =====
async function createBackend() {
  // 开发模式后端由 `scripts/dev.mjs` 拉起，并通过环境变量共享最终 API 端口。
  if (IS_DEV) {
    try {
      apiPort = parsePort(process.env.PURRCAT_API_PORT) || DEFAULT_API_PORT;
    } catch (error) {
      backendConfigError = error;
    }
    return backendConfigError === null;
  }
  // 生产模式：PyInstaller --onedir 产物为 main.exe + _internal/，由 extraResources 带到 resources/backend/
  const exeName = process.platform === 'win32' ? 'main.exe' : 'main';
  const exe = path.join(process.resourcesPath, 'backend', exeName);
  if (!fs.existsSync(exe)) {
    console.warn('[PurrCat] 后端 sidecar 未找到:', exe, '（生产包需先 PyInstaller 打包到 dist/main/）');
    return false;
  }
  try {
    apiPort = await findAvailablePort(process.env.PURRCAT_API_PORT);
  } catch (error) {
    backendConfigError = error;
    console.error('[PurrCat] API port selection failed:', error.message);
    return false;
  }
  backendProcess = spawn(
    exe,
    ['--api', '--headless', '--api-port', String(apiPort)],
    {
      cwd: path.dirname(exe),
      env: {
        ...process.env,
        PURRCAT_API_PORT: String(apiPort),
        PURRCAT_APP_VERSION: app.getVersion(),
      },
      windowsHide: true,
    },
  );
  backendProcess.stdout.on('data', (d) => process.stdout.write(d));
  backendProcess.stderr.on('data', (d) => process.stderr.write(d));
  backendProcess.on('exit', (code) => console.warn('[PurrCat] backend exited with', code));
  return true;
}

// 🌟 树杀后端：Windows 上 Node 的 kill() 只终止 main.exe 本体，不会带走它派生的
// multiprocessing 子进程（沙盒/子 agent 实测存在）；必须 taskkill /T 整树清理，
// 否则子进程变孤儿，端口/句柄泄漏
function killBackendTree() {
  const p = backendProcess;
  backendProcess = null;
  if (!p || p.pid === undefined || p.exitCode !== null) return;
  try {
    if (process.platform === 'win32') {
      spawn('taskkill', ['/pid', String(p.pid), '/T', '/F'], { stdio: 'ignore', windowsHide: true });
    } else {
      p.kill('SIGTERM');
    }
  } catch (_) {}
}

// 🌟 退出看门狗：实测 quit()/exit() 可能被第三方注入 DLL 的退出钩子卡死
// （本机复现：主窗口已隐藏、进程不退、relauncher 永久等待、后端占住端口）。
// 派生独立进程延时强杀自己（不带 /T，保留 relauncher 拉起新实例），确保旧实例必然退出。
// 正常退出时进程早已消失，taskkill 静默失败，无副作用。
// 注意 timeout 命令在无 stdin 时会报错，用 ping 代替延时
let _watchdogArmed = false;
function spawnQuitWatchdog() {
  // before-quit 可能多次触发（quit 被卡住重试等），看门狗只挂一次
  if (_watchdogArmed) return;
  _watchdogArmed = true;
  const self = process.pid;
  try {
    if (process.platform === 'win32') {
      // 🌟 千万不要加 detached: true —— 它会给 cmd 挂 DETACHED_PROCESS，与
      // windowsHide 的 CREATE_NO_WINDOW 冲突：cmd/ping 各自 AllocConsole 弹出
      // 可见终端窗口（"正在 Ping ... 具有 32 字节的数据"）。Windows 下子进程
      // 本就不会随父进程退出而级联死亡，去掉 detached 看门狗照样存活。
      spawn('cmd.exe', ['/c', `ping -n 4 127.0.0.1 >nul & taskkill /PID ${self} /F >nul 2>&1`], { stdio: 'ignore', windowsHide: true }).unref();
    } else {
      spawn('/bin/sh', ['-c', `(sleep 3; kill -9 ${self}) >/dev/null 2>&1`], { detached: true, stdio: 'ignore' }).unref();
    }
  } catch (_) {}
}

// 🌟 启动等待页：壳一出来就先显示这个本地页面，后端就绪后再 replace 成真正界面。
//    内联 data URL 不依赖后端，所以窗口能在后端导入/绑定完成之前就出现；
//    右上角关闭按钮走 preload 的 winClose（preload 对 data URL 同样生效）。
function buildSplashUrl() {
  const html = `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
    html,body{margin:0;height:100%;background:#FAF8F5;color:#5C5347;overflow:hidden;user-select:none;
      font-family:system-ui,"Segoe UI","Microsoft YaHei",sans-serif}
    .bar{position:fixed;top:0;left:0;right:0;height:36px;-webkit-app-region:drag}
    .close{position:fixed;top:6px;right:8px;width:28px;height:28px;border:0;border-radius:8px;
      background:transparent;color:#8A7F6E;font-size:15px;line-height:1;cursor:pointer;-webkit-app-region:no-drag}
    .close:hover{background:#EDE6DA;color:#4A4136}
    .wrap{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px}
    .spinner{width:38px;height:38px;border:3px solid #E6DCCB;border-top-color:#C89A5B;
      border-radius:50%;animation:spin .9s linear infinite}
    @keyframes spin{to{transform:rotate(360deg)}}
    .title{font-size:15px;letter-spacing:.5px}
    .hint{font-size:12px;color:#A29683}
    .quit{margin-top:6px;padding:7px 18px;border:1px solid #D8CBB6;border-radius:8px;background:transparent;
      color:#8A7F6E;font-size:12px;cursor:pointer}
    .quit:hover{background:#EFE7DA;color:#4A4136}
  </style></head><body>
    <div class="bar"></div>
    <button class="close" id="close" title="关闭">✕</button>
    <div class="wrap">
      <div class="spinner"></div>
      <div class="title">正在启动中…</div>
      <div class="hint">首次启动需要加载模型与依赖，请稍候</div>
      <button class="quit" id="quit" type="button">退出应用</button>
    </div>
    <script>
      const quit = () => {
        if (window.purrcat && window.purrcat.winClose) window.purrcat.winClose();
        else window.close();
      };
      document.getElementById('close').addEventListener('click', quit);
      document.getElementById('quit').addEventListener('click', quit);
    </script>
  </body></html>`;
  return 'data:text/html;charset=utf-8,' + encodeURIComponent(html);
}

function createWindow() {
  // 去掉默认菜单栏（File/Edit/View/Help 及 app-name 标签），啥都不要
  Menu.setApplicationMenu(null);

  mainWindow = new BrowserWindow({
    title: 'PurrCat',
    titleBarStyle: 'hidden',
    icon: APP_ICON,
    backgroundColor: '#FAF8F5', // 等后端期间 about:blank 用主题底色，避免白屏闪烁
    width: 1280,
    height: 800,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  // 先显示本地启动页（不等后端），后端 /api/health 通过后再加载极简宿主
  mainWindow.loadURL(buildSplashUrl());
  pollBackendAndLoad(getMinimalUrl());

  // 重置主窗口页面缩放：Chromium 会按 origin 记住 Ctrl+滚轮/Ctrl+- 的缩放，
  // 可能导致界面被意外缩小、进而让内置浏览器 bounds 错位。每次加载完成强制恢复 1.0。
  mainWindow.webContents.on('did-finish-load', () => {
    try { mainWindow.webContents.setZoomFactor(1); } catch (_) {}
  });

  // 应用无菜单（Menu.setApplicationMenu(null)），Chromium 默认的 Ctrl+R/F5 刷新被禁用，
  // 只重启才能看到前端改动。这里手动绑定刷新快捷键，方便改完热刷新（后端实时读盘提供静态文件）。
  mainWindow.webContents.on('before-input-event', (_e, input) => {
    if (!input || input.type !== 'keyDown') return;
    const isReload =
      input.key === 'F5' ||
      ((input.control || input.meta) && (input.key === 'r' || input.key === 'R'));
    if (isReload) {
      _e.preventDefault();
      try { mainWindow.webContents.reload(); } catch (_) {}
    }
  });

  // 🌟 整页刷新（含 Ctrl+R / F5 / 崩溃后自动 reload）时，主 frame 一定会先开始导航。
  //    此刻立即销毁内置浏览器的原生视图并复位 bounds，避免旧 WebContentsView 停留在
  //    刷新前的坐标、盖在新界面上（见 resetBrowserForHostReload）。
  mainWindow.webContents.on('did-start-navigation', (_e, _url, isInPlace, isMainFrame) => {
    if (!isMainFrame || isInPlace) return;
    resetBrowserForHostReload();
  });

  // 🌟 拦截所有 window.open / target=_blank：Electron 默认会新建一个原生 BrowserWindow 弹窗，
  // 这里统一拒绝弹窗，把 URL 转发给前端走统一链接路由（http 链接 → 内置浏览器）。
  // 需要真正唤起系统浏览器的场景应显式调用 shell:openExternal IPC，不走 window.open。
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url && url !== 'about:blank') {
      mainWindow.webContents.send('purrcat:open-url', url);
    }
    return { action: 'deny' };
  });

  // 主窗口内直接点击 <a href="purrcat://…">（无 target）会触发渲染器导航：不拦就会把未知 scheme
  // 委托给操作系统外壳，弹出「找不到应用」。拦下后转交前端统一链接路由。
  mainWindow.webContents.on('will-navigate', (e, navUrl) => {
    if (isWebScheme(navUrl)) return;
    e.preventDefault();
    routeUrlToApp(navUrl);
  });

  // 🌟 主窗口关闭 = 用户想退出应用：连带销毁所有附属窗口（IDE / 浏览器独立窗口）。
  // 否则 window-all-closed 不触发，应用连同后端进程残留成僵尸，
  // 用户下次"重启程序"实际变成第二实例，前端连到持有过期环境变量的旧后端。
  // destroy() 不触发 close 事件，不会误触 reattach 回主窗口（主窗口正在销毁）。
  mainWindow.on('close', () => {
    try { if (detachedWin && !detachedWin.isDestroyed()) detachedWin.destroy(); } catch (_) {}
    detachedWin = null;
    browserDetached = false;
  });
}

async function pollBackendAndLoad(targetUrl) {
  // 立即开始轮询：后端就绪即刻加载 UI，不再固定 sleep 白等
  const started = Date.now();
  const MAX_WAIT_MS = 60_000;
  while (Date.now() - started < MAX_WAIT_MS) {
    try {
      const res = await fetch(`${getProdUrl()}/api/health`);
      if (res.ok) {
        if (mainWindow && !mainWindow.isDestroyed()) mainWindow.loadURL(targetUrl);
        return;
      }
    } catch (_) {}
    await new Promise((r) => setTimeout(r, 200));
  }
  // 超时：加载错误提示页而不是白屏，方便用户定位后端启动失败
  console.warn('[PurrCat] 后端就绪超时，后端可能启动失败');
  if (mainWindow && !mainWindow.isDestroyed()) {
    const backendDir = path.join(process.resourcesPath, 'backend');
    const errHtml = `<!DOCTYPE html><html><head><meta charset="utf-8"><style>
      body{background:#1e1e2e;color:#cdd6f4;font-family:system-ui;padding:40px 48px 36px;line-height:1.7;margin:0}
      h1{font-size:20px;color:#f38ba8;margin:0 0 12px}
      p{margin:8px 0}
      code{background:#313244;padding:2px 8px;border-radius:4px;font-size:13px}
      .close{position:fixed;top:10px;right:10px;width:32px;height:32px;border:0;border-radius:8px;
        background:transparent;color:#cdd6f4;font-size:18px;line-height:1;cursor:pointer}
      .close:hover{background:#313244}
      .log-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px;margin:20px 0 8px}
      .log-title{font-size:13px;color:#a6adc8;white-space:nowrap}
      .log-path{font-size:11px;color:#6c7086;word-break:break-all;text-align:right}
      pre#log{margin:0;padding:14px 16px;max-height:300px;overflow:auto;background:#181825;
        border:1px solid #313244;border-radius:8px;color:#bac2de;font-size:12px;line-height:1.55;
        font-family:Consolas,"Cascadia Mono","Microsoft YaHei",monospace;white-space:pre-wrap;word-break:break-all}
      .actions{display:flex;gap:10px;margin-top:14px;flex-wrap:wrap}
      button.action{padding:8px 20px;border:1px solid #45475a;border-radius:8px;
        background:transparent;color:#cdd6f4;font-size:13px;cursor:pointer}
      button.action:hover{background:#313244}
      #copy{border-color:#89b4fa;color:#89b4fa}
      #copy:hover{background:#89b4fa;color:#1e1e2e}
    </style></head><body>
      <button class="close" id="close" title="关闭">✕</button>
      <h1>后端服务启动失败</h1>
      <p>PurrCat 的 Python 后端（端口 ${apiPort}）在 60 秒内未就绪，界面无法加载。</p>
      <p>排查方法：打开命令行，运行</p>
      <p><code>${path.join(backendDir, process.platform === 'win32' ? 'main.exe' : 'main')} --api --headless --api-port ${apiPort}</code></p>
      <div class="log-head">
        <span class="log-title">后端日志（最后 150 行）</span>
        <span class="log-path" id="logPath"></span>
      </div>
      <pre id="log">正在读取后端日志…</pre>
      <div class="actions">
        <button class="action" id="copy" type="button">复制日志</button>
        <button class="action" id="quit" type="button">退出应用</button>
      </div>
      <script>
        const quit = () => {
          if (window.purrcat && window.purrcat.winClose) window.purrcat.winClose();
          else window.close();
        };
        document.getElementById('close').addEventListener('click', quit);
        document.getElementById('quit').addEventListener('click', quit);

        const logBox = document.getElementById('log');
        const copyBtn = document.getElementById('copy');
        (async () => {
          if (!window.purrcat || !window.purrcat.readBackendLog) {
            logBox.textContent = '无法读取日志：preload 未就绪';
            return;
          }
          const res = await window.purrcat.readBackendLog(150);
          document.getElementById('logPath').textContent = res.path || '';
          logBox.textContent = res.ok
            ? (res.content || '(日志为空)')
            : ('读取日志失败: ' + res.error);
          logBox.scrollTop = logBox.scrollHeight;
        })();
        copyBtn.addEventListener('click', async () => {
          if (!window.purrcat || !window.purrcat.copyText) return;
          await window.purrcat.copyText(logBox.textContent || '');
          copyBtn.textContent = '已复制';
          setTimeout(() => { copyBtn.textContent = '复制日志'; }, 1500);
        });
      </script>
    </body></html>`;
    mainWindow.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(errHtml));
  }
}

// ===== IPC: File Reference =====
ipcMain.handle('dialog:open', async (_e, opts) => {
  const o = opts || {};
  const directory = !!o.directory;
  // 优先用调用方显式给的 properties；否则按 directory 二选一
  // （Windows/Linux 不能同框混选文件+文件夹）
  const properties = Array.isArray(o.properties) && o.properties.length
    ? o.properties
    : (directory ? ['openDirectory', 'multiSelections'] : ['openFile', 'multiSelections']);
  // filters 由调用方决定（如 Markdown）；缺省不传，保持系统默认「全部文件」
  const filters = Array.isArray(o.filters)
    ? o.filters.filter(f => f && Array.isArray(f.extensions) && f.extensions.length)
    : [];
  const r = await dialog.showOpenDialog(mainWindow, filters.length ? { properties, filters } : { properties });
  return r.canceled ? [] : r.filePaths;
});

// ===== IPC: 内置浏览器 Tab 管理 =====

// 阻止在内置浏览器中加载主窗口自身的 URL（动态 API 端口），
// 否则与主窗口共享同一 origin，localStorage/storage 事件形成循环风暴
// 🌟 hostname 归一化：应用自身可能以 localhost / 127.0.0.1 / ::1 任一写法出现（后端按 127.0.0.1 启动，
//    用户或 Agent 常敲 localhost），必须按「回环地址 + 应用端口」判定，否则 localhost:27182 这类会漏过。
const LOOPBACK_HOSTS = new Set(['localhost', '127.0.0.1', '::1', '[::1]']);
function isSelfUrl(url) {
  if (!url || typeof url !== 'string') return false;
  try {
    const u = new URL(url.startsWith('http') ? url : 'http://' + url);
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return false;
    // 后端静态/产物接口（/api/...）返回的是文件而非应用 SPA 壳，允许内置浏览器打开，
    // 用于在内置浏览器里预览本地页面（同类名不构成 storage 循环）
    if (u.pathname.startsWith('/api/')) return false;
    if (!LOOPBACK_HOSTS.has(u.hostname)) return false;
    const port = u.port || (u.protocol === 'https:' ? '443' : '80');
    const appPorts = [getProdUrl()].map(s => { try { return new URL(s).port; } catch { return null; } });
    return appPorts.includes(port);
  } catch { return false; }
}

// 主窗口唯一允许停留的页面：应用自身的极简宿主（/minimal）。
// 主窗口一旦被导航到外部网页，整个 PurrCat UI 就被目标页面替换（见下方的 webRequest 守卫）。
function isAppPageUrl(url) {
  if (!url || typeof url !== 'string') return false;
  try {
    const u = new URL(url);
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return false;
    if (!LOOPBACK_HOSTS.has(u.hostname)) return false;
    const port = u.port || (u.protocol === 'https:' ? '443' : '80');
    if (port !== String(apiPort)) return false;
    return u.pathname === '/minimal' || u.pathname.startsWith('/minimal/');
  } catch { return false; }
}

// 允许 webContents 加载的 scheme 白名单。其余（purrcat:/mailto:/tel: 等）一律不得 loadURL：
// Chromium 遇到不认识的 scheme 会把它委托给操作系统外壳，Windows 便弹出
// 「找不到能打开此链接的应用」。非 web scheme 统一拦下并转交前端链接路由处理。
const WEB_SCHEMES = new Set(['http:', 'https:', 'file:', 'data:', 'about:', 'blob:']);
function isWebScheme(url) {
  if (!url || typeof url !== 'string') return false;
  try { return WEB_SCHEMES.has(new URL(url).protocol); } catch { return false; }
}

// 把要在应用内打开的地址回传主窗口渲染进程，交给前端统一链接路由决定去向
// （web 链接 → 内置浏览器新建标签页；purrcat:// 等内部协议 → 先翻译成真实后端地址再打开）。
// 主窗口自身的 window.open、内置浏览器视图里的 window.open / target=_blank 共用这条链路。
function routeUrlToApp(url) {
  if (!url || url === 'about:blank') return;
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send('purrcat:open-url', url);
}

// ===== 宿主控制口（仅回环） =====
// Chrome DevTools MCP 的 new_page 走 CDP Target.createTarget，Electron 不支持，
// 后端捕获该错误后回调这里，由宿主在内置浏览器里真开一个可见标签页。
// 端口随机、只监听 127.0.0.1，并把端口/令牌写入 ~/.purrcat/run/control.json 供后端读取。
const CONTROL_STATE_FILE = path.join(os.homedir(), '.purrcat', 'run', 'control.json');
let controlServer = null;
let controlPort = 0;
let controlToken = '';

function writeControlState() {
  try {
    fs.mkdirSync(path.dirname(CONTROL_STATE_FILE), { recursive: true });
    fs.writeFileSync(
      CONTROL_STATE_FILE,
      JSON.stringify({ port: controlPort, token: controlToken, pid: process.pid }),
      'utf-8'
    );
  } catch (err) {
    console.warn('[PurrCat] 控制口状态写入失败:', err.message);
  }
}

// 后端 FETCH 用：隐藏窗口渲染需要 JS 的页面，取渲染后的完整 HTML。
// 不新开可见标签页、不额外安装 chromium —— 直接复用应用自带的 Electron 内核。
function renderUrlForBackend(url, timeoutMs) {
  return new Promise((resolve) => {
    let win = null;
    let finished = false;
    const finish = (payload) => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      try {
        if (win && !win.isDestroyed()) win.destroy();
      } catch (_) {}
      resolve(payload);
    };
    const timer = setTimeout(
      () => finish({ ok: false, error: 'render timeout' }),
      timeoutMs
    );
    try {
      win = new BrowserWindow({
        show: false,
        width: 1280,
        height: 900,
        webPreferences: {
          contextIsolation: true,
          sandbox: true,
          session: session.fromPartition('persist:browser'),
        },
      });
    } catch (err) {
      return finish({ ok: false, error: `window create failed: ${err.message}` });
    }
    // 隐藏渲染窗口不允许弹新窗（有些页面会在加载时 window.open 广告页）
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    // 主框架加载失败才算失败；子资源失败（广告/统计脚本）不影响正文
    win.webContents.on('did-fail-load', (_e, code, desc, _u, isMainFrame) => {
      if (isMainFrame) finish({ ok: false, error: `load failed (${code}) ${desc}` });
    });
    win.webContents.once('did-finish-load', async () => {
      // 给前端框架留出水合/首屏数据渲染的时间（React/Vue 常见）
      await new Promise((r) => setTimeout(r, 900));
      try {
        const snapshot = await win.webContents.executeJavaScript(
          '({ html: document.documentElement.outerHTML, url: location.href })',
          true
        );
        finish({ ok: true, html: snapshot.html, finalUrl: snapshot.url });
      } catch (err) {
        finish({ ok: false, error: `execute failed: ${err.message}` });
      }
    });
    win.loadURL(url).catch((err) => finish({ ok: false, error: err.message }));
  });
}

function handleControlRequest(req, res) {
  const reply = (status, payload) => {
    res.writeHead(status, { 'content-type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify(payload));
  };
  if (req.headers['x-purrcat-token'] !== controlToken) {
    return reply(403, { ok: false, error: 'forbidden' });
  }
  const CONTROL_ROUTES = new Set([
    '/control/browser/open-url',
    '/control/browser/render',
  ]);
  if (req.method !== 'POST' || !CONTROL_ROUTES.has(req.url)) {
    return reply(404, { ok: false, error: 'not found' });
  }
  let body = '';
  req.setEncoding('utf-8');
  req.on('data', (chunk) => {
    body += chunk;
    if (body.length > 8192) req.destroy();
  });
  req.on('end', async () => {
    let payload = {};
    try {
      payload = JSON.parse(body || '{}');
    } catch (_) {
      return reply(400, { ok: false, error: 'bad json' });
    }
    const url = String(payload.url || '').trim();
    if (!isWebScheme(url)) return reply(400, { ok: false, error: 'only web urls' });
    if (isSelfUrl(url)) return reply(400, { ok: false, error: 'self url blocked' });

    if (req.url === '/control/browser/render') {
      const timeoutMs = Math.min(
        Math.max(Number(payload.timeout_ms) || 15000, 3000),
        60000
      );
      const result = await renderUrlForBackend(url, timeoutMs);
      return reply(result.ok ? 200 : 502, result);
    }

    if (!mainWindow || mainWindow.isDestroyed()) {
      return reply(503, { ok: false, error: 'ui not ready' });
    }
    // 复用前端统一链接路由：会打开内置浏览器面板并新建用户可见的标签页
    routeUrlToApp(url);
    reply(200, { ok: true, url });
  });
}

function startControlServer() {
  try { fs.unlinkSync(CONTROL_STATE_FILE); } catch (_) {}
  controlToken = crypto.randomBytes(16).toString('hex');
  controlServer = http.createServer(handleControlRequest);
  return new Promise((resolve) => {
    controlServer.once('error', (err) => {
      console.warn('[PurrCat] 控制口启动失败:', err.message);
      resolve();
    });
    controlServer.listen(0, '127.0.0.1', () => {
      controlPort = controlServer.address().port;
      writeControlState();
      resolve();
    });
  });
}

ipcMain.handle('browser:new-tab', (_e, url) => {
  const targetWin = getTargetWin();
  if (!targetWin) return null;
  if (isSelfUrl(url)) {
    pushTabEvent({ type: 'blocked', url, reason: '不能在内置浏览器中打开应用自身的地址' });
    return null;
  }
  // 非 web scheme（如 purrcat://）：绝不 loadURL，转交前端路由翻译成可访问的后端地址
  if (!isWebScheme(url)) {
    pushTabEvent({ type: 'blocked', url, reason: '已交由应用内链接路由处理该协议' });
    routeUrlToApp(url);
    return null;
  }
  const tabId = 'tab_' + Date.now() + '_' + Math.floor(Math.random() * 1e6);
  const view = new WebContentsView({
    webPreferences: {
      contextIsolation: true,
      // 独立 session partition：隔离 localStorage/sessionStorage/ServiceWorker，
      // 防止在内置浏览器里打开同 origin 页面（如后端地址）时与主窗口形成 storage 事件循环
      session: session.fromPartition('persist:browser'),
    },
  });
  targetWin.contentView.addChildView(view);
  view.setBounds(OFFSCREEN); // 初始屏外，等 set-bounds / switch-tab 再显示

  view.webContents.on('page-title-updated', (_e2, title) => {
    const t = tabs.get(tabId);
    if (t) t.title = title;
    pushTabEvent({ type: 'title', tabId, title });
  });
  view.webContents.on('did-navigate', (_e2, navUrl) => {
    const t = tabs.get(tabId);
    if (t) t.url = navUrl;
    pushTabEvent({ type: 'navigate', tabId, url: navUrl });
  });
  // 页面内点击 purrcat:// 等非 web scheme 链接会让本视图直接导航 → Chromium 委托 OS 弹窗。
  // 拦下并转交前端路由（翻译成后端地址后重新在内置浏览器打开）。
  view.webContents.on('will-navigate', (e3, navUrl) => {
    if (isWebScheme(navUrl)) return;
    e3.preventDefault();
    pushTabEvent({ type: 'blocked', url: navUrl, reason: '已交由应用内链接路由处理该协议' });
    routeUrlToApp(navUrl);
  });
  // 网页里 target=_blank / window.open（如百度搜索结果链接）：Electron 默认会新建一个系统
  // BrowserWindow —— 用户看到的就是一个突兀弹出的新窗口。这里与主窗口同一策略：拒绝弹窗，
  // 把地址回传统一链接路由，由内置浏览器新建标签页打开。
  view.webContents.setWindowOpenHandler(({ url: openUrl }) => {
    routeUrlToApp(openUrl);
    return { action: 'deny' };
  });
  // 🌟 dom-ready 后再聚焦一次：new-tab 时 showView 的 focus() 可能早于渲染进程就绪而失效
  view.webContents.once('dom-ready', () => {
    if (activeTabId === tabId) {
      try { view.webContents.focus(); } catch (_) {}
    }
  });

  tabs.set(tabId, { view, url: url || '', title: '', win: targetWin });
  if (url) view.webContents.loadURL(url);

  // 新建即激活：隐藏旧的，显示新的
  if (activeTabId && tabs.has(activeTabId)) hideView(activeTabId);
  activeTabId = tabId;
  showView(tabId);
  return tabId;
});

// nextTabId：前端关闭后希望激活的 tab（与前端 tabs 列表对齐，避免主/前端状态不一致）。
// 不传时回退为"最近打开的剩余 tab"；无剩余 tab 时 activeTabId=null，前端显示默认空白页。
// 🌟 之前取 tabs.keys().next().value（Map 插入序=最早打开的 tab），前端却取最后一个剩余 tab，
//    两边不一致导致"叉掉最后一个标签页后显示最早打开的那一页"
ipcMain.handle('browser:close-tab', (_e, tabId, nextTabId) => {
  const t = tabs.get(tabId);
  if (!t) return;
  _pickModeTabs.delete(tabId);
  const inspectCleanup = _inspectListeners.get(tabId);
  if (inspectCleanup) { inspectCleanup(); _inspectListeners.delete(tabId); }
  // 视图挂在创建时所属的窗口上；getTargetWin 在 detach/reattach 或窗口销毁后可能已变化
  const owner = (t.win && !t.win.isDestroyed()) ? t.win : getTargetWin();
  try { if (owner) owner.contentView.removeChildView(t.view); } catch (_) {}
  try { t.view.webContents.destroy(); } catch (_) {}
  tabs.delete(tabId);
  if (activeTabId === tabId) {
    let next = null;
    if (nextTabId && tabs.has(nextTabId)) {
      next = nextTabId;
    } else {
      const keys = [...tabs.keys()];
      next = keys.length ? keys[keys.length - 1] : null;
    }
    activeTabId = next || null;
    if (next) _pickModeTabs.delete(next);
  }
  // 🌟 收尾对账：无论前面状态是否错位，强制回到"只有 activeTabId 的 view 在屏幕上"，
  //    自愈"关掉标签页后画面仍停留在旧页面"的错位
  reconcileViews();
});

// 插件被卸载 / 面板重挂载时的整体清场：销毁全部标签并复位可见性状态。
// 由宿主在 iframe 移除前显式调用，不再只依赖插件尽力而为的逐条关闭消息。
ipcMain.handle('browser:close-all', () => {
  if (browserDetached) return; // 独立窗口中的视图由该窗口自行维护
  for (const [id, t] of tabs) {
    _pickModeTabs.delete(id);
    const cleanup = _inspectListeners.get(id);
    if (cleanup) { cleanup(); _inspectListeners.delete(id); }
    const owner = (t.win && !t.win.isDestroyed()) ? t.win : getTargetWin();
    try { if (owner) owner.contentView.removeChildView(t.view); } catch (_) {}
    try { t.view.webContents.destroy(); } catch (_) {}
  }
  tabs.clear();
  activeTabId = null;
  browserHidden = true;
  _boundsInitialized = false;
  currentBounds = { x: 0, y: 0, width: 0, height: 0 };
  currentScale = 1;
  lastBoundsAt = 0;
});

ipcMain.handle('browser:switch-tab', (_e, tabId) => {
  if (!tabs.has(tabId)) return;
  activeTabId = tabId;
  // 切换到新 tab 时清理 pick 状态（否则回到 browse 时保持 1280x800 的屏外尺寸）
  _pickModeTabs.delete(tabId);
  // 🌟 收尾对账：隐藏其余所有 view，只显示 activeTabId（自愈任何前后端错位）
  reconcileViews();
});

ipcMain.handle('browser:navigate', (_e, { tabId, url }) => {
  const t = tabs.get(tabId);
  if (!t || !url) return;
  if (isSelfUrl(url)) {
    pushTabEvent({ type: 'blocked', url, reason: '不能在内置浏览器中打开应用自身的地址' });
    return;
  }
  // 非 web scheme（如 purrcat://）：不 loadURL，转交前端路由处理
  if (!isWebScheme(url)) {
    pushTabEvent({ type: 'blocked', url, reason: '已交由应用内链接路由处理该协议' });
    routeUrlToApp(url);
    return;
  }
  t.url = url;
  t.view.webContents.loadURL(url);
});

// 刷新指定 Tab 的当前页面
ipcMain.handle('browser:reload', (_e, tabId) => {
  const t = tabs.get(tabId);
  if (!t) return;
  t.view.webContents.reload();
});

// 前进 / 后退：走内核历史（内置浏览器导航用）
ipcMain.handle('browser:go-back', (_e, tabId) => {
  const t = tabs.get(tabId);
  if (!t) return;
  try { t.view.webContents.goBack(); } catch (_) {}
});
ipcMain.handle('browser:go-forward', (_e, tabId) => {
  const t = tabs.get(tabId);
  if (!t) return;
  try { t.view.webContents.goForward(); } catch (_) {}
});

// 立即应用、不做尾部 debounce：改面板宽度时前端会逐帧汇报尺寸，尾部 debounce 会被每一帧重置，
// 整个缩放期间视图尺寸停在旧值（原生视图比容器宽 → 溢出容器并盖住聊天区），停止后才落地。
// 同一组值重复上报（ResizeObserver 与 window.resize 同时触发）在此按值跳过，避免重复 setBounds。
ipcMain.handle('browser:set-bounds', (_e, { x, y, w, h, scale }) => {
  if (browserDetached) return;
  lastBoundsAt = Date.now();   // 续约可见性租约（即使下面因值未变提前返回）

  const safeW = Math.min(Math.max(Math.round(w) || 1, 1), 3840);
  const safeH = Math.min(Math.max(Math.round(h) || 1, 1), 2160);
  const factor = scale && Number.isFinite(scale) && scale > 0 ? Math.min(Math.max(scale, 0.1), 2.0) : 1;
  const next = { x: Math.round(x) || 0, y: Math.round(y) || 0, width: safeW, height: safeH };

  const unchanged = currentBounds
    && currentBounds.x === next.x && currentBounds.y === next.y
    && currentBounds.width === next.width && currentBounds.height === next.height
    && currentScale === factor;
  // 视图当前在屏外（hide / pick）时不能跳过，否则面板恢复显示后视图回不来
  if (unchanged && !browserHidden && !_pickModeTabs.has(activeTabId)) return;

  currentBounds = next;
  currentScale = factor;
  _boundsInitialized = true;
  if (activeTabId) {
    const t = tabs.get(activeTabId);
    if (t) {
      // pick 模式下只更新 currentBounds/currentScale，不碰 view（view 保持屏外 1280x800）
      // 等 pick-end -> showView 时用最新的 currentBounds 恢复
      if (!_pickModeTabs.has(activeTabId)) {
        t.view.setBounds(currentBounds);
        try { t.view.webContents.setZoomFactor(factor); } catch (_) {}
        // 面板从隐藏恢复可见（browser:hide → 重新挂载后首次 set-bounds）：重新聚焦页面，
        // 否则 view 保持失焦状态，页内 pointer lock / 键盘操作全部失效
        if (browserHidden) {
          browserHidden = false;
          try { t.view.webContents.focus(); } catch (_) {}
        }
      }
    }
  }
});

// 隐藏内置浏览器：前端面板卸载时调用，把所有原生 view 移到屏外，避免盖住工作区
ipcMain.handle('browser:hide', () => {
  if (browserDetached) return; // 独立窗口模式下不隐藏
  browserHidden = true;
  // 面板关闭 / 切走：全部原生视图移到屏外。set-bounds 现已即时应用、无待落地的定时器，
  // 不存在「hide 后又被拉回屏幕」的竞态；面板重新挂载后会发来新的 set-bounds 恢复显示。
  for (const id of tabs.keys()) hideView(id);
});

// 进入选取模式：截取 view 实时图作背景，view 移屏外（避免原生层盖住前端 overlay）
// 🌟 核心原则：绝不改变 zoomFactor 和 viewport 尺寸！直接按当前浏览模式的 live state 截图。
// 否则缩放被重置为 1 时 Chromium 会重新布局（响应式断点、字体、DPR 都会变），
// 截出来的图就和用户刚刚浏览的画面不一致——这就是"点击 pick 网页突然变大"的根因。
// _pickModeTabs 已在文件顶部声明
ipcMain.handle('browser:pick-start', async (_e, tabId) => {
  const t = tabs.get(tabId);
  if (!t) return { imageDataUrl: null, width: 0, height: 0 };
  // 🌟 竞态修复：第一行就加标记，避免 60ms 等待期间 set-bounds IPC 把 view 拉回屏幕
  _pickModeTabs.add(tabId);

  if (browserDetached && detachedWin) {
    // ===== 独立窗口模式 =====
    const [w, h] = detachedWin.getContentSize();
    const vw = w, vh = h - 48;
    // 保持 view 的 width/height=vw×vh 不变（视口尺寸不变→布局不变），只把位置移到屏外
    // 独立窗口模式下 zoomFactor 已为 1，所以 CSS viewport 恰好就是 vw×vh
    t.view.setBounds({ x: -20000, y: -20000, width: vw, height: vh });
    let imageDataUrl = null;
    try {
      await new Promise((r) => setTimeout(r, 30));
      const image = await t.view.webContents.capturePage();
      imageDataUrl = image.toDataURL();
    } catch (err) {
      console.error('[browser:pick-start] detached capturePage failed', err);
    }
    // 返回 CSS viewport 尺寸（供前端 overlay 用同样的坐标系渲染）
    return { imageDataUrl, width: vw, height: vh, viewportCssWidth: vw, viewportCssHeight: vh };
  }

  // ===== 主窗口模式：保持浏览模式的 currentBounds + currentScale，绝不重置！=====
  const snapW = currentBounds.width  || 1280;
  const snapH = currentBounds.height || 800;
  const scale = currentScale || 1;
  // 🌟 关键：width/height 保持 snapW×snapH 原样不变（和浏览时一样），zoomFactor 也不动
  // 只改 x/y 移到屏外 —— Chromium 视口尺寸没变，布局不动，画面和浏览时 1:1 对应
  t.view.setBounds({ x: -20000, y: -20000, width: snapW, height: snapH });
  // 注意：这里不再调用 setZoomFactor(1)！保持当前的 scale，这样：
  //   1) Chromium 不会 re-layout，截的图和浏览时看到的完全一样
  //   2) 后续 locate 返回的 CSS-pixel rect 可以被前端按同样的坐标系还原
  let imageDataUrl = null;
  try {
    await new Promise((r) => setTimeout(r, 30));
    const image = await t.view.webContents.capturePage();
    imageDataUrl = image.toDataURL();
  } catch (err) {
    console.error('[browser:pick-start] capturePage failed', err);
  }
  // 返回两个坐标系给前端：
  //   - width,height：截图本身的物理像素尺寸（用于 <img> 显示）
  //   - viewportCssWidth,Height：后端 locate/rect 返回值使用的 CSS 视口坐标空间
  //     = snapW/scale × snapH/scale。前端 overlay 要设为这个尺寸来对齐。
  const viewportCssWidth  = Math.max(1, Math.round(snapW / scale));
  const viewportCssHeight = Math.max(1, Math.round(snapH / scale));
  return { imageDataUrl, width: snapW, height: snapH, viewportCssWidth, viewportCssHeight };
});

// 退出选取模式：view 恢复到容器 bounds，并恢复当前的 zoomFactor
ipcMain.handle('browser:pick-end', (_e, tabId) => {
  _pickModeTabs.delete(tabId);
  // 🌟 竞态修复：面板卸载时前端清理顺序是 hide 先、pick 后，pick-end 会晚于 browser:hide 到达。
  //    若无条件 showView 会把刚移到屏外的 view 又拉回屏幕盖住聊天区。
  //    面板隐藏时保持屏外，等重新挂载后的 set-bounds 恢复。
  if (!browserHidden) showView(tabId);
});

// 跨域元素定位（见下方 locateInFrame）
//   1) 同源 iframe 递归：在主 frame 内 elementFromPoint，若命中 iframe 则在 iframe.contentDocument 内再定位
//   2) 跨域 iframe：同源无法访问，把命中的 iframe rect 作为相对坐标偏移，在 mainFrame.frames 中按 URL 匹配对应子 frame 二次定位
//   3) 多层嵌套支持：子 frame 命中 iframe 时继续递归
async function locateInFrame(wc, x, y, depth = 0) {
  if (depth > 5) return null; // 防无限嵌套
  const mainFrame = wc.mainFrame;
  // 把 x,y 作为脚本常量传入，避免拼接字符串问题
  const pickScript = `(() => {
    function pick(doc, px, py) {
      const el = doc.elementFromPoint(px, py);
      if (!el) return null;
      if (el.tagName === 'IFRAME') {
        const r = el.getBoundingClientRect();
        let sub = null;
        try { sub = pick(el.contentDocument, px - r.left, py - r.top); } catch (_) {}
        if (sub) return sub;
        return { tag: 'iframe', id: el.id, cls: typeof el.className === 'string' ? el.className : '', src: el.src || '', rect: { x: r.left, y: r.top, w: r.width, h: r.height }, _iframe: true };
      }
      const r = el.getBoundingClientRect();
      return { tag: el.tagName.toLowerCase(), id: el.id, cls: typeof el.className === 'string' ? el.className : '', rect: { x: r.left, y: r.top, w: r.width, h: r.height } };
    }
    return pick(document, ${x}, ${y});
  })()`;
  const hit = await mainFrame.executeJavaScript(pickScript);
  if (!hit) return null;
  if (!hit._iframe) return hit;
  // 跨域 iframe 二次定位（递归支持多层嵌套）
  const subFrames = mainFrame.frames || [];
  let sub = subFrames.find((f) => f.url === hit.src);
  if (!sub && hit.src) {
    // URL 带 query/hash 时宽松匹配：包含关系
    sub = subFrames.find((f) => f.url && (f.url === hit.src || f.url.startsWith(hit.src.split('?')[0]) || hit.src.startsWith(f.url.split('?')[0])));
  }
  if (sub) {
    const ix = x - hit.rect.x;
    const iy = y - hit.rect.y;
    return await locateInFrame(sub, ix, iy, depth + 1);
  }
  return hit;
}

ipcMain.handle('browser:locate', async (_e, { tabId, x, y }) => {
  const t = tabs.get(tabId);
  if (!t) return null;
  const nx = Number(x);
  const ny = Number(y);
  if (!Number.isFinite(nx) || !Number.isFinite(ny)) return null;

  // 前端 getCoords() 已经把鼠标位置换算为 1280x800 逻辑坐标（CSS 视口坐标），
  // setZoomFactor 不改变 CSS 视口坐标系，因此此处直接使用，不要再乘 zoom！
  try {
    return await locateInFrame(t.view.webContents, nx, ny);
  } catch (err) {
    console.error('[browser:locate] failed', err);
    return null;
  }
});

// ===== IPC: CDP 元素拾取 =====
// 使用 Chrome DevTools Protocol 提取元素的完整语义信息（outerHTML/innerText/attributes/CSS selector）
// 比 locateInFrame 的 elementFromPoint 更强大：直接返回 Agent 可读的 DOM 上下文
const _cdpAttached = new WeakSet();
async function ensureCdp(wc) {
  if (_cdpAttached.has(wc)) return;
  await wc.debugger.attach('1.3');
  _cdpAttached.add(wc);
}

ipcMain.handle('browser:cdp-pick-element', async (_e, { tabId, x, y }) => {
  const t = tabs.get(tabId);
  if (!t) return null;
  const wc = t.view.webContents;
  // 前端 getCoords() 已经换算为 1280x800 逻辑坐标（= CSS 视口坐标），直接使用
  const cx = Math.round(nx_safe(x));
  const cy = Math.round(ny_safe(y));

  try {
    await ensureCdp(wc);
    await wc.debugger.sendCommand('DOM.enable');
    await wc.debugger.sendCommand('Runtime.enable');

    await wc.debugger.sendCommand('DOM.getDocument', { depth: -1 });
    const nodeRes = await wc.debugger.sendCommand('DOM.getNodeForLocation', {
      x: cx, y: cy, includeUserAgentShadowDOM: true,
    });
    if (!nodeRes || !nodeRes.nodeId) return null;
    const nodeId = nodeRes.nodeId;

    // outerHTML
    const htmlRes = await wc.debugger.sendCommand('DOM.getOuterHTML', { nodeId });
    // 属性
    const detail = await wc.debugger.sendCommand('DOM.describeNode', { nodeId });
    const attrs = (detail.node && detail.node.attributes) || [];
    const attributes = {};
    for (let i = 0; i < attrs.length; i += 2) attributes[attrs[i]] = attrs[i + 1];

    // innerText / value / placeholder
    let innerText = '';
    try {
      const resolved = await wc.debugger.sendCommand('DOM.resolveNode', { nodeId });
      const objectId = resolved.object.objectId;
      const textRes = await wc.debugger.sendCommand('Runtime.callFunctionOn', {
        objectId,
        functionDeclaration: 'function() { return this.innerText || this.value || this.placeholder || ""; }',
        returnByValue: true,
      });
      innerText = (textRes.result && textRes.result.value) || '';
      await wc.debugger.sendCommand('Runtime.releaseObject', { objectId });
    } catch (_) {}

    // 唯一 CSS selector
    let cssSelector = '';
    try {
      const resolved = await wc.debugger.sendCommand('DOM.resolveNode', { nodeId });
      const objectId = resolved.object.objectId;
      const selRes = await wc.debugger.sendCommand('Runtime.callFunctionOn', {
        objectId,
        functionDeclaration: `function() {
          var el = this;
          if (el.id) return '#' + el.id;
          var path = [];
          while (el && el.nodeType === 1) {
            var idx = 1, sib = el.previousElementSibling;
            while (sib) { if (sib.tagName === el.tagName) idx++; sib = sib.previousElementSibling; }
            path.unshift(el.tagName.toLowerCase() + ':nth-of-type(' + idx + ')');
            el = el.parentElement;
          }
          return path.join(' > ');
        }`,
        returnByValue: true,
      });
      cssSelector = (selRes.result && selRes.result.value) || '';
      await wc.debugger.sendCommand('Runtime.releaseObject', { objectId });
    } catch (_) {}

    // rect（getBoundingClientRect 在 CSS 视口坐标系下 = 前端逻辑坐标系，无需缩放转换）
    let rect = null;
    try {
      const resolved = await wc.debugger.sendCommand('DOM.resolveNode', { nodeId });
      const objectId = resolved.object.objectId;
      const rectRes = await wc.debugger.sendCommand('Runtime.callFunctionOn', {
        objectId,
        functionDeclaration: 'function() { var r = this.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; }',
        returnByValue: true,
      });
      const rv = rectRes.result && rectRes.result.value;
      if (rv) rect = { x: rv.x, y: rv.y, w: rv.w, h: rv.h };
      await wc.debugger.sendCommand('Runtime.releaseObject', { objectId });
    } catch (_) {}

    return {
      tagName: (detail.node && detail.node.nodeName || '').toLowerCase(),
      attributes,
      outerHTML: (htmlRes && htmlRes.outerHTML) || '',
      innerText,
      cssSelector,
      rect,
    };
  } catch (err) {
    console.error('[browser:cdp-pick-element] failed', err);
    return null;
  }
});

// CDP Overlay 原生化高亮（方案B）：像 Chrome DevTools F12 一样，由 Chromium 内核直接在网页内部绘制选中框
// 零坐标偏差、零延迟、自动适配任何 zoomFactor / 显示器缩放
ipcMain.handle('browser:cdp-highlight', async (_e, { tabId, x, y }) => {
  const t = tabs.get(tabId);
  if (!t) return null;
  const wc = t.view.webContents;
  const cx = Math.round(nx_safe(x));
  const cy = Math.round(ny_safe(y));

  try {
    await ensureCdp(wc);
    await wc.debugger.sendCommand('DOM.enable');
    await wc.debugger.sendCommand('Overlay.enable');
    await wc.debugger.sendCommand('DOM.getDocument', { depth: -1 });

    const nodeRes = await wc.debugger.sendCommand('DOM.getNodeForLocation', {
      x: cx, y: cy, includeUserAgentShadowDOM: true,
    });
    if (!nodeRes || !nodeRes.nodeId) {
      await wc.debugger.sendCommand('Overlay.hideHighlight');
      return null;
    }
    await wc.debugger.sendCommand('Overlay.highlightNode', {
      nodeId: nodeRes.nodeId,
      highlightConfig: {
        showInfo: true,
        contentColor: { r: 111, g: 168, b: 220, a: 0.55 },
        paddingColor: { r: 147, g: 196, b: 125, a: 0.45 },
        borderColor: { r: 255, g: 210, b: 100, a: 0.9 },
        marginColor: { r: 246, g: 178, b: 107, a: 0.4 },
      },
    });
    return { nodeId: nodeRes.nodeId };
  } catch (err) {
    console.error('[browser:cdp-highlight] failed', err);
    return null;
  }
});

ipcMain.handle('browser:cdp-unhighlight', async (_e, { tabId }) => {
  const t = tabs.get(tabId);
  if (!t) return;
  try {
    await ensureCdp(t.view.webContents);
    await t.view.webContents.debugger.sendCommand('Overlay.hideHighlight');
  } catch (_) {}
});

// ===== CDP Inspect Mode（终极方案：像 F12 元素拾取器一样，由 Chromium 内核自动高亮）=====
// 独立窗口 pick 模式专用：不需要截图、不需要坐标换算、不受缩放/DPI 影响
// setInspectMode('searchForNode') 会让 Chromium 自动在鼠标悬停时高亮元素，
// 用户点击时触发 Overlay.inspectNodeRequested 事件，主进程提取语义后发给前端
// _inspectListeners 已在文件顶部声明

ipcMain.handle('browser:cdp-inspect-start', async (_e, { tabId }) => {
  const t = tabs.get(tabId);
  if (!t) return;
  const wc = t.view.webContents;
  try {
    await ensureCdp(wc);
    await wc.debugger.sendCommand('DOM.enable');
    await wc.debugger.sendCommand('Overlay.enable');
    await wc.debugger.sendCommand('DOM.getDocument', { depth: -1 });

    // 开启 F12 式元素拾取模式：Chromium 自动在 hover 时高亮，click 时选中
    await wc.debugger.sendCommand('Overlay.setInspectMode', {
      mode: 'searchForNode',
      highlightConfig: {
        showInfo: true,
        showStyles: true,
        contentColor: { r: 111, g: 168, b: 220, a: 0.55 },
        paddingColor: { r: 147, g: 196, b: 125, a: 0.45 },
        borderColor: { r: 255, g: 210, b: 100, a: 0.9 },
        marginColor: { r: 246, g: 178, b: 107, a: 0.4 },
      },
    });

    // 监听用户点击选中元素的事件
    const onMessage = async (_event, method, params) => {
      if (method !== 'Overlay.inspectNodeRequested') return;
      const nodeId = params.nodeId;
      if (!nodeId) return;
      try {
        // 停止自动高亮（切换到持久高亮）
        await wc.debugger.sendCommand('Overlay.setInspectMode', { mode: 'none' });

        // 持久高亮选中的元素
        await wc.debugger.sendCommand('Overlay.highlightNode', {
          nodeId,
          highlightConfig: {
            showInfo: true,
            contentColor: { r: 235, g: 203, b: 139, a: 0.35 },
            paddingColor: { r: 235, g: 203, b: 139, a: 0.25 },
            borderColor: { r: 235, g: 203, b: 139, a: 0.9 },
          },
        });

        // 提取语义信息
        const htmlRes = await wc.debugger.sendCommand('DOM.getOuterHTML', { nodeId });
        const detail = await wc.debugger.sendCommand('DOM.describeNode', { nodeId });
        const attrs = (detail.node && detail.node.attributes) || [];
        const attributes = {};
        for (let i = 0; i < attrs.length; i += 2) attributes[attrs[i]] = attrs[i + 1];

        let innerText = '';
        let cssSelector = '';
        let rect = null;
        try {
          const resolved = await wc.debugger.sendCommand('DOM.resolveNode', { nodeId });
          const objectId = resolved.object.objectId;

          const textRes = await wc.debugger.sendCommand('Runtime.callFunctionOn', {
            objectId,
            functionDeclaration: 'function() { return this.innerText || this.value || this.placeholder || ""; }',
            returnByValue: true,
          });
          innerText = (textRes.result && textRes.result.value) || '';

          const selRes = await wc.debugger.sendCommand('Runtime.callFunctionOn', {
            objectId,
            functionDeclaration: `function() {
              var el = this;
              if (el.id) return '#' + el.id;
              var path = [];
              while (el && el.nodeType === 1) {
                var idx = 1, sib = el.previousElementSibling;
                while (sib) { if (sib.tagName === el.tagName) idx++; sib = sib.previousElementSibling; }
                path.unshift(el.tagName.toLowerCase() + ':nth-of-type(' + idx + ')');
                el = el.parentElement;
              }
              return path.join(' > ');
            }`,
            returnByValue: true,
          });
          cssSelector = (selRes.result && selRes.result.value) || '';

          const rectRes = await wc.debugger.sendCommand('Runtime.callFunctionOn', {
            objectId,
            functionDeclaration: 'function() { var r = this.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; }',
            returnByValue: true,
          });
          const rv = rectRes.result && rectRes.result.value;
          if (rv) rect = { x: rv.x, y: rv.y, w: rv.w, h: rv.h };

          await wc.debugger.sendCommand('Runtime.releaseObject', { objectId });
        } catch (_) {}

        // 发给独立窗口前端
        const elementData = {
          tagName: (detail.node && detail.node.nodeName || '').toLowerCase(),
          attributes, outerHTML: (htmlRes && htmlRes.outerHTML) || '',
          innerText, cssSelector, rect,
        };
        const targetWin = getTargetWin();
        if (targetWin && !targetWin.isDestroyed()) {
          targetWin.webContents.send('pick:element-selected', elementData);
        }
      } catch (err) {
        console.error('[cdp-inspect] inspectNodeRequested error:', err);
      }
    };

    wc.debugger.on('message', onMessage);
    _inspectListeners.set(tabId, () => {
      try { wc.debugger.off('message', onMessage); } catch (_) {}
    });
  } catch (err) {
    console.error('[cdp-inspect-start] error:', err);
  }
});

// 恢复 inspect 模式（用户提交评论后，继续拾取下一个元素）
ipcMain.handle('browser:cdp-inspect-resume', async (_e, { tabId }) => {
  const t = tabs.get(tabId);
  if (!t) return;
  const wc = t.view.webContents;
  try {
    await ensureCdp(wc);
    await wc.debugger.sendCommand('Overlay.hideHighlight');
    await wc.debugger.sendCommand('Overlay.setInspectMode', {
      mode: 'searchForNode',
      highlightConfig: {
        showInfo: true,
        contentColor: { r: 111, g: 168, b: 220, a: 0.55 },
        paddingColor: { r: 147, g: 196, b: 125, a: 0.45 },
        borderColor: { r: 255, g: 210, b: 100, a: 0.9 },
        marginColor: { r: 246, g: 178, b: 107, a: 0.4 },
      },
    });
  } catch (_) {}
});

// 停止 inspect 模式
ipcMain.handle('browser:cdp-inspect-stop', async (_e, { tabId }) => {
  const t = tabs.get(tabId);
  if (!t) return;
  const wc = t.view.webContents;
  try {
    await ensureCdp(wc);
    await wc.debugger.sendCommand('Overlay.setInspectMode', { mode: 'none' });
    await wc.debugger.sendCommand('Overlay.hideHighlight');
  } catch (_) {}
  const cleanup = _inspectListeners.get(tabId);
  if (cleanup) { cleanup(); _inspectListeners.delete(tabId); }
});

// 独立窗口：调整 view 底部留白（为评论框腾出空间）
ipcMain.handle('browser:detach-resize-view', (_e, bottomPx) => {
  if (!detachedWin || !activeTabId) return;
  const [w, h] = detachedWin.getContentSize();
  const HEADER_H = 48;
  const t = tabs.get(activeTabId);
  if (t && !_pickModeTabs.has(activeTabId)) {
    const viewH = Math.max(50, h - HEADER_H - (bottomPx || 0));
    t.view.setBounds({ x: 0, y: HEADER_H, width: w, height: viewH });
  }
});

function nx_safe(v) { const n = Number(v); return Number.isFinite(n) ? n : 0; }
function ny_safe(v) { return nx_safe(v); }

// ===== IPC: 独立预览窗口 =====
// 创建独立 BrowserWindow，内嵌涂鸦风格 HTML 页面，用 img/video/iframe 引用后端 /preview URL
function escapeHtmlAttr(str) {
  return String(str).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

// 在系统默认浏览器中打开外部 URL（内置浏览器"外部浏览器"按钮、依赖检查警告跳转部署指南等场景）
// file:// 用于内置浏览器中打开的本地 HTML/SVG 文件唤起系统浏览器
ipcMain.handle('shell:openExternal', (_e, url) => {
  if (typeof url === 'string' && /^(https?|file):\/\//i.test(url)) {
    shell.openExternal(url);
  }
});

// 窗口控制 IPC（通用，通过 e.sender 找到调用方窗口，主窗口/预览窗口共用）
ipcMain.handle('win:minimize', (e) => { BrowserWindow.fromWebContents(e.sender)?.minimize(); });
ipcMain.handle('win:toggle-maximize', (e) => {
  const w = BrowserWindow.fromWebContents(e.sender);
  if (!w) return;
  if (w.isMaximized()) w.unmaximize(); else w.maximize();
});
ipcMain.handle('win:close', (e) => { BrowserWindow.fromWebContents(e.sender)?.close(); });

// 启动失败页读取后端日志尾部：只读回环用户的日志文件，不暴露任意路径
ipcMain.handle('backend:read-log', async (_e, lines) => {
  const logPath = path.join(os.homedir(), '.purrcat', 'logs', 'backend.log');
  const limit = Math.min(Math.max(Number(lines) || 120, 10), 300);
  try {
    const text = await fs.promises.readFile(logPath, 'utf8');
    const rows = text.split(/\r?\n/);
    return { ok: true, path: logPath, content: rows.slice(-limit).join('\n') };
  } catch (error) {
    return { ok: false, path: logPath, error: error.message };
  }
});

ipcMain.handle('clipboard:write', (_e, text) => {
  clipboard.writeText(String(text == null ? '' : text));
  return true;
});

// ===== IPC: 应用重启（首次启动设置数据盘后自动重启生效）=====
ipcMain.handle('app:restart', () => {
  if (IS_DEV) {
    // 开发模式：backend 由 `scripts/dev.mjs` 托管，relaunch 后该进程会被一并杀掉，
    // 新起的 Electron 也连不上（端口已随父进程退出）。这里只关闭应用，让用户手动重跑
    // `npm run dev` 使 data_root 生效即可。
    app.exit(0);
  } else {
    // 🌟 必须先显式树杀后端：app.exit() 不触发 before-quit/will-quit，
    // 后端会变孤儿继续占住 API 端口，重启后的新后端绑定失败 → 白屏
    killBackendTree();
    app.relaunch();
    app.exit(0);
    spawnQuitWatchdog();
  }
});

// ===== IPC: 内置浏览器独立窗口 =====
ipcMain.handle('browser:detach', () => {
  if (browserDetached || !mainWindow) return;
  browserDetached = true;

  const activeTab = tabs.get(activeTabId);
  const currentUrl = escapeHtmlAttr(activeTab?.url || '');
  const tabIdStr = activeTabId || '';

  detachedWin = new BrowserWindow({
    width: 1200, height: 800,
    title: 'PurrCat Browser',
    titleBarStyle: 'hidden',
    icon: APP_ICON,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  Menu.setApplicationMenu(null);

  const html = `<!DOCTYPE html><html><head><meta charset="utf-8"><title>PurrCat Browser</title>
<style>
  * { margin:0; padding:0; box-sizing:border-box; }
  body { background:#FAF8F5; font-family:'Comic Sans MS',cursive,sans-serif; width:100vw; height:100vh; overflow:hidden; color:#1A1A1A; }
  .container { width:100%; height:100%; display:flex; flex-direction:column; overflow:hidden; }
  /* 顶部栏：与主窗口一致的 cream 底 + 4px ink 描边 */
  .header { display:flex; align-items:center; gap:10px; padding:7px 10px; border-bottom:4px solid #1A1A1A; flex-shrink:0; -webkit-app-region:drag; height:48px; background:#FAF8F5; }
  .mode-group { display:flex; gap:6px; -webkit-app-region:no-drag; }
  /* 涂鸦手绘按钮：2px ink 描边 + 硬阴影，圆角与主窗口 sketchyShape1/2/3 一致 */
  .mode-btn { width:34px; height:34px; border:2px solid #1A1A1A; box-shadow:2px 2px 0 0 #1A1A1A; background:#FFFFFF; cursor:pointer; display:flex; align-items:center; justify-content:center; color:#1A1A1A; transition:all 0.15s; }
  .mode-btn:hover { background:#E8E5DF; transform:translateY(-1px); }
  .mode-btn.active { background:#88c0d0; color:#FFFFFF; }
  .mode-btn.active.pick { background:#EBCB8B; color:#1A1A1A; }
  .mode-btn.active.draw { background:#bf616a; color:#FFFFFF; }
  #btnBrowse { border-radius:255px 15px 225px 15px/15px 225px 15px 255px; }
  #btnPick { border-radius:225px 15px 255px 15px/15px 255px 15px 225px; }
  #btnDraw { border-radius:15px 225px 15px 255px/255px 15px 225px 15px; }
  /* 地址栏：4px 描边 + sketchyShape3 圆角 */
  .addr { flex:1; -webkit-app-region:no-drag; border:4px solid #1A1A1A; background:#FFFFFF; padding:6px 12px; font-size:13px; font-weight:900; color:#1A1A1A; outline:none; min-width:0; border-radius:225px 15px 255px 15px/15px 255px 15px 225px; }
  /* DOCK 按钮 */
  .dock-btn { -webkit-app-region:no-drag; padding:0 14px; height:34px; border:2px solid #1A1A1A; box-shadow:2px 2px 0 0 #1A1A1A; background:#88c0d0; color:#FFFFFF; font-size:11px; font-weight:900; letter-spacing:0.08em; cursor:pointer; border-radius:225px 15px 255px 15px/15px 255px 15px 225px; transition:all 0.15s; white-space:nowrap; }
  .dock-btn:hover { background:#5e81ac; transform:translateY(-1px); }
  /* 窗口控制按钮 */
  .win-controls { display:flex; gap:6px; -webkit-app-region:no-drag; }
  .win-btn { width:30px; height:30px; border:2px solid #1A1A1A; box-shadow:2px 2px 0 0 #1A1A1A; background:transparent; cursor:pointer; display:flex; align-items:center; justify-content:center; color:#1A1A1A; transition:all 0.15s; border-radius:255px 15px 225px 15px/15px 225px 15px 255px; }
  .win-btn:hover { background:rgba(26,26,26,0.1); }
  .win-close:hover { background:#D47A5A; color:#FFFFFF; border-color:#D47A5A; }
  /* 视图区 */
  .view-area { flex:1; position:relative; overflow:hidden; background:#e5e9f0; }
  .overlay { position:absolute; inset:0; z-index:10; }
  .overlay img { width:100%; height:100%; object-fit:fill; pointer-events:none; }
  .interact { position:absolute; inset:0; cursor:crosshair; }
  .hover-rect { position:absolute; border:2px solid #EBCB8B; background:rgba(235,203,139,0.15); pointer-events:none; z-index:20; display:none; }
  .current-rect { position:absolute; border:4px solid #bf616a; background:rgba(191,97,106,0.2); pointer-events:none; z-index:20; display:none; }
  /* 评论框：paper 底 + 4px ink 描边 + 6px 硬阴影 + sketchyShape2 圆角 */
  .comment-box { position:absolute; z-index:30; background:#FFFFFF; border:4px solid #1A1A1A; box-shadow:6px 6px 0 0 #1A1A1A; padding:12px; width:300px; border-radius:15px 225px 15px 255px/255px 15px 225px 15px; display:none; }
  .comment-box h4 { font-size:13px; font-weight:900; color:#D47A5A; letter-spacing:0.08em; margin-bottom:8px; }
  .comment-box textarea { width:100%; background:#FDF8F0; border:2px solid #1A1A1A; padding:8px; font-size:13px; font-weight:700; resize:none; height:64px; outline:none; font-family:inherit; color:#1A1A1A; border-radius:225px 15px 255px 15px/15px 255px 15px 225px; }
  .comment-box .exec-btn { width:100%; background:#1A1A1A; color:#FAF8F5; font-weight:900; padding:8px; border:2px solid #1A1A1A; cursor:pointer; margin-top:8px; display:flex; align-items:center; justify-content:center; gap:6px; border-radius:255px 15px 225px 15px/15px 225px 15px 255px; transition:all 0.15s; }
  .comment-box .exec-btn:hover { background:#D47A5A; color:#1A1A1A; }
  .comment-box .close-btn { width:auto; position:absolute; top:8px; right:8px; background:transparent; border:none; color:#1A1A1A; font-size:16px; padding:4px; cursor:pointer; }
  .comment-box .close-btn:hover { background:rgba(26,26,26,0.1); }
  /* 标准色板 */
  .palette { display:flex; flex-wrap:wrap; gap:5px; margin:8px 0; }
  .palette-label { width:100%; font-size:10px; font-weight:900; color:#1A1A1A; opacity:0.5; letter-spacing:0.08em; margin-bottom:2px; }
  .swatch { width:22px; height:22px; border:2px solid #1A1A1A; cursor:pointer; transition:transform 0.1s; border-radius:4px 6px 3px 5px/5px 3px 6px 4px; }
  .swatch:hover { transform:scale(1.25) rotate(-4deg); }
</style></head><body>
<div class="container">
  <div class="header">
    <div class="mode-group">
      <button class="mode-btn active" id="btnBrowse" title="浏览" onclick="setMode('browse')"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg></button>
      <button class="mode-btn" id="btnPick" title="元素选取" onclick="setMode('pick')"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="m3 3 7.07 16.97 2.51-7.39 7.39-2.51L3 3z"/><path d="m13 13 6 6"/></svg></button>
      <button class="mode-btn" id="btnDraw" title="自由画框" onclick="setMode('draw')"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><rect x="3" y="3" width="18" height="18" rx="2" transform="rotate(3 12 12)"/></svg></button>
    </div>
    <input class="addr" id="addr" value="${currentUrl}" placeholder="输入网址，回车访问..."
      onkeydown="if(event.key==='Enter'){window.purrcat.browserNavigate('${tabIdStr}',this.value)}" />
    <button class="dock-btn" onclick="window.purrcat.browserReattach()" title="回归主窗口">&larr; DOCK</button>
    <div class="win-controls">
      <button class="win-btn" onclick="window.purrcat.winMinimize()"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"><line x1="5" y1="12" x2="19" y2="12"/></svg></button>
      <button class="win-btn" onclick="window.purrcat.winToggleMaximize()"><svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"><rect x="5" y="5" width="14" height="14" rx="1"/></svg></button>
      <button class="win-btn win-close" onclick="window.purrcat.winClose()"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"><line x1="6" y1="6" x2="18" y2="18"/><line x1="18" y1="6" x2="6" y2="18"/></svg></button>
    </div>
  </div>
  <div class="view-area" id="viewArea">
    <div class="overlay" id="overlay" style="display:none">
      <img id="snapshot" />
      <div class="interact" id="interact"></div>
      <div class="hover-rect" id="hoverRect"></div>
      <div class="current-rect" id="currentRect"></div>
      <div class="comment-box" id="commentBox">
        <button class="close-btn" onclick="cancelComment()">&times;</button>
        <h4>COMMAND</h4>
        <textarea id="commentText" placeholder="要求 Agent 修改此处的..." onkeydown="if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();submitComment()}"></textarea>
        <div class="palette" style="display:flex; align-items:center; gap:8px;">
          <div class="palette-label" style="margin:0;">INSERT:</div>
          <label style="width:26px; height:26px; border:2px solid #1A1A1A; border-radius:4px 6px 3px 5px/5px 3px 6px 4px; overflow:hidden; cursor:pointer; position:relative;">
            <input type="color" id="nativeColorPicker" value="#000000" style="position:absolute; width:200%; height:200%; left:-50%; top:-50%; cursor:pointer;" />
          </label>
          <button id="insertColorBtn" style="width:26px; height:26px; border:2px solid #1A1A1A; border-radius:4px 6px 3px 5px/5px 3px 6px 4px; cursor:pointer; display:flex; align-items:center; justify-content:center; background:white;">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#1A1A1A" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"/></svg>
          </button>
        </div>
        <button class="exec-btn" onclick="submitComment()">EXECUTE</button>
      </div>
    </div>
  </div>
</div>
<script>
  var TAB_ID = '${tabIdStr}';
  var mode = 'browse';
  var snapW = 1280, snapH = 800;
  var isDrawing = false, startX = 0, startY = 0;
  var pickedEl = null, currentRectData = null;

  function setMode(m) {
    if (mode === m) return;
    // 退出旧模式：pick/draw 都用截图+overlay，退出时恢复 view（和主窗口逻辑一致）
    if (mode === 'pick' || mode === 'draw') {
      window.purrcat.browserPickEnd(TAB_ID);
    }
    mode = m;
    // 更新按钮样式
    document.getElementById('btnBrowse').className = 'mode-btn' + (m==='browse'?' active':'');
    document.getElementById('btnPick').className = 'mode-btn' + (m==='pick'?' active pick':'');
    document.getElementById('btnDraw').className = 'mode-btn' + (m==='draw'?' active draw':'');
    // 清理 UI
    document.getElementById('overlay').style.display = 'none';
    document.getElementById('commentBox').style.display = 'none';
    document.getElementById('hoverRect').style.display = 'none';
    document.getElementById('currentRect').style.display = 'none';
    pickedEl = null; currentRectData = null;

    // pick/draw 模式都用截图 + overlay，和主窗口逻辑完全一致
    if (m === 'pick' || m === 'draw') {
      window.purrcat.browserPickStart(TAB_ID).then(function(res) {
        if (!res || !res.imageDataUrl) { setMode('browse'); return; }
        snapW = res.viewportCssWidth || res.width || 1280;
        snapH = res.viewportCssHeight || res.height || 800;
        document.getElementById('snapshot').src = res.imageDataUrl;
        document.getElementById('overlay').style.display = 'block';
      }).catch(function() { setMode('browse'); });
    }
  }

  // 坐标换算：屏幕像素 → 截图的 CSS 视口坐标（pick/draw 模式共用）
  // 独立窗口 zoomFactor=1 且 overlay 与 viewport 1:1，无需额外 scale 换算
  function getCoords(clientX, clientY) {
    var r = document.getElementById('interact').getBoundingClientRect();
    return { x: clientX - r.left, y: clientY - r.top };
  }

  // 显示评论框（pick/draw 选中后共用）
  function showCommentBox() {
    var cb = document.getElementById('commentBox');
    cb.style.left = '50%';
    cb.style.top = 'auto';
    cb.style.bottom = '12px';
    cb.style.transform = 'translateX(-50%)';
    cb.style.width = '420px';
    cb.style.display = 'block';
    var ph = pickedEl
      ? ('修改 <' + (pickedEl.tagName || '?') + '>' + (pickedEl.innerText ? ' "' + pickedEl.innerText.substring(0,40) + '"' : ''))
      : 'User drawn area';
    document.getElementById('commentText').placeholder = ph;
    document.getElementById('commentText').focus();
  }

  // 交互层鼠标事件（pick + draw 模式共用，和主窗口逻辑一致）
  var interact = document.getElementById('interact');
  var lastHover = 0;

  // 原生取色器：点击确认按钮才把色号注入到评论输入框光标位置（避免拖动时频繁插入）
  document.getElementById('insertColorBtn').addEventListener('click', function() {
    var color = document.getElementById('nativeColorPicker').value.toUpperCase();
    var ta = document.getElementById('commentText');
    var start = ta.selectionStart, end = ta.selectionEnd;
    var val = ta.value;
    ta.value = val.slice(0, start) + color + val.slice(end);
    ta.selectionStart = ta.selectionEnd = start + color.length;
    ta.focus();
  });

  interact.addEventListener('mousemove', function(e) {
    // pick 模式 hover：browserLocate 画 hoverRect（和主窗口一致）
    if (mode === 'pick') {
      if (document.getElementById('commentBox').style.display === 'block') return;
      var now = Date.now();
      if (now - lastHover < 120) return;
      lastHover = now;
      var c = getCoords(e.clientX, e.clientY);
      window.purrcat.browserLocate(TAB_ID, c.x, c.y).then(function(el) {
        if (mode !== 'pick') return;
        if (el && el.rect) {
          updateRect('hoverRect', { x: el.rect.x, y: el.rect.y, w: el.rect.w, h: el.rect.h });
          document.getElementById('hoverRect').style.display = 'block';
        } else {
          document.getElementById('hoverRect').style.display = 'none';
        }
      }).catch(function(){});
      return;
    }
    if (mode !== 'draw' || !isDrawing) return;
    var c = getCoords(e.clientX, e.clientY);
    currentRectData = {
      x: Math.min(startX, c.x), y: Math.min(startY, c.y),
      w: Math.abs(c.x - startX), h: Math.abs(c.y - startY)
    };
    updateRect('currentRect', currentRectData);
  });

  interact.addEventListener('mousedown', function(e) {
    // pick 模式点击拾取：browserCdpPickElement 拿语义（和主窗口一致）
    if (mode === 'pick') {
      if (document.getElementById('commentBox').style.display === 'block') { cancelComment(); return; }
      var c = getCoords(e.clientX, e.clientY);
      var fn = window.purrcat.browserCdpPickElement;
      if (fn) {
        fn(TAB_ID, c.x, c.y).then(function(el) {
          if (mode !== 'pick' || !el) return;
          pickedEl = el;
          currentRectData = el.rect ? { x: el.rect.x, y: el.rect.y, w: el.rect.w, h: el.rect.h } : { x: c.x-5, y: c.y-5, w: 10, h: 10 };
          updateRect('currentRect', currentRectData);
          document.getElementById('currentRect').style.display = 'block';
          document.getElementById('hoverRect').style.display = 'none';
          showCommentBox();
        }).catch(function(){});
      } else {
        window.purrcat.browserLocate(TAB_ID, c.x, c.y).then(function(el) {
          if (mode !== 'pick') return;
          pickedEl = el;
          currentRectData = el && el.rect ? { x: el.rect.x, y: el.rect.y, w: el.rect.w, h: el.rect.h } : { x: c.x-5, y: c.y-5, w: 10, h: 10 };
          updateRect('currentRect', currentRectData);
          document.getElementById('currentRect').style.display = 'block';
          showCommentBox();
        }).catch(function(){});
      }
      return;
    }
    if (mode !== 'draw') return;
    var c = getCoords(e.clientX, e.clientY);
    isDrawing = true;
    startX = c.x; startY = c.y;
    currentRectData = { x: c.x, y: c.y, w: 0, h: 0 };
    updateRect('currentRect', currentRectData);
    document.getElementById('currentRect').style.display = 'block';
  });

  interact.addEventListener('mouseup', function(e) {
    if (mode === 'draw' && isDrawing) {
      isDrawing = false;
      if (currentRectData && currentRectData.w > 10 && currentRectData.h > 10) {
        showCommentBox();
      } else {
        document.getElementById('currentRect').style.display = 'none';
      }
    }
  });

  function updateRect(id, r) {
    var el = document.getElementById(id);
    el.style.left = r.x + 'px';
    el.style.top = r.y + 'px';
    el.style.width = Math.max(r.w, 8) + 'px';
    el.style.height = Math.max(r.h, 8) + 'px';
  }

  function cancelComment() {
    document.getElementById('commentBox').style.display = 'none';
    document.getElementById('currentRect').style.display = 'none';
    document.getElementById('hoverRect').style.display = 'none';
    pickedEl = null; currentRectData = null;
  }

  function submitComment() {
    var text = document.getElementById('commentText').value.trim();
    if (!text || !currentRectData) return;
    var url = document.getElementById('addr').value;

    var elementContext;
    if (pickedEl) {
      var parts = [];
      parts.push('Element: <' + pickedEl.tagName + '>');
      if (pickedEl.innerText) parts.push('Text: "' + pickedEl.innerText.trim().substring(0, 200) + '"');
      if (pickedEl.cssSelector) parts.push('CSS Selector: ' + pickedEl.cssSelector);
      parts.push('HTML: ' + pickedEl.outerHTML.substring(0, 500));
      elementContext = parts.join('\\n');
    } else {
      elementContext = 'User drawn area';
    }

    window.purrcat.browserDetachedComment({
      mode: mode,
      rect: currentRectData,
      domContext: elementContext,
      viewport: { width: snapW, height: snapH }
    }, text, url);

    document.getElementById('commentText').value = '';
    document.getElementById('commentBox').style.display = 'none';
    document.getElementById('currentRect').style.display = 'none';
    document.getElementById('hoverRect').style.display = 'none';
    pickedEl = null; currentRectData = null;
  }

  // Tab 事件监听
  if (window.purrcat && window.purrcat.onTabEvent) {
    window.purrcat.onTabEvent(function(evt) {
      if (evt.type === 'navigate' && evt.tabId === TAB_ID) {
        document.getElementById('addr').value = evt.url;
        if (mode !== 'browse') setMode('browse');
      }
    });
  }
</script>
</body></html>`;

  // 🌟 事件监听必须在 loadURL 之前注册！否则 data: URL 加载太快，did-finish-load 已经过去，监听永远不触发
  detachedWin.webContents.on('did-finish-load', () => {
    // did-finish-load 时，view 已经 addChildView 了吗？不一定——因为 addChildView 是同步的而 loadURL 是异步的
    // 这里再显式调一次，保证尺寸被设置
    updateDetachedBounds();
  });
  detachedWin.on('resize', () => { setTimeout(updateDetachedBounds, 50); });
  detachedWin.on('close', () => { if (detachedWin) reattachBrowser(); });

  detachedWin.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(html));

  // 把所有 view 从主窗口移到独立窗口
  for (const [, t] of tabs) {
    try { mainWindow.contentView.removeChildView(t.view); } catch (_) {}
    detachedWin.contentView.addChildView(t.view);
    t.win = detachedWin;
  }
  // 🌟 立刻显式调用一次 updateDetachedBounds，防止 loadURL 的 did-finish-load 已经触发（竞态）
  // 即使 did-finish-load 慢一点，用户打开独立窗口后不会看到空白
  updateDetachedBounds();
});

ipcMain.handle('browser:reattach', reattachBrowser);

// 独立窗口拾取的 comment 转发给主窗口
ipcMain.handle('browser:detached-comment', (_e, { pixelData, comment, url }) => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('browser:comment', { pixelData, comment, url });
  }
});

// ===== 生命周期 =====

// 自动更新：生产模式从 GitHub Releases 检查（Windows/Linux 可用；macOS 未签名不支持静默更新，需重新下载 dmg）
function initAutoUpdate() {
  if (IS_DEV) return;
  // 便携安装与 `--dir` 构建没有更新配置，跳过检查，避免每次启动报 ENOENT
  if (!fs.existsSync(path.join(process.resourcesPath, 'app-update.yml'))) return;
  try {
    const { autoUpdater } = require('electron-updater');
    autoUpdater.autoDownload = true;

    autoUpdater.on('update-downloaded', (info) => {
      dialog.showMessageBox({
        type: 'info',
        title: 'PurrCat 更新',
        message: `新版本 ${info.version} 已下载完成，重启应用以完成更新。`,
        buttons: ['立即重启', '稍后'],
        defaultId: 0,
      }).then(({ response }) => {
        if (response === 0) autoUpdater.quitAndInstall();
      });
    });

    autoUpdater.checkForUpdates().catch((e) =>
      console.warn('[PurrCat] 检查更新失败:', e.message)
    );
    // 每 4 小时复查一次
    setInterval(
      () => autoUpdater.checkForUpdates().catch(() => {}),
      4 * 60 * 60 * 1000
    );
  } catch (e) {
    console.warn('[PurrCat] electron-updater 不可用:', e.message);
  }
}

// ===== 卸载模式 =====
function uninstallPaths() {
  const installDir = path.dirname(process.execPath);
  const purrcatDir = path.join(os.homedir(), '.purrcat');
  let dataRoot = purrcatDir;
  try {
    const settings = JSON.parse(fs.readFileSync(path.join(purrcatDir, 'settings.json'), 'utf8'));
    if (settings && typeof settings.data_root === 'string' && settings.data_root.trim()) {
      dataRoot = settings.data_root.trim();
    }
  } catch (_) {}
  return {
    installDir,
    purrcatDir,
    dataRoot,
    embeddingDir: path.join(dataRoot, 'embedding'),
  };
}

function runPs(script) {
  return new Promise((resolve) => {
    const child = spawn(
      'powershell.exe',
      ['-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', script],
      { windowsHide: true }
    );
    child.on('close', (code) => resolve(code === 0));
    child.on('error', () => resolve(false));
  });
}

function psQuote(value) {
  return `'${String(value).replace(/'/g, "''")}'`;
}

async function killProcessesUnder(root, excludePid) {
  const selfPid = Number(excludePid) || 0;
  const script = [
    `$root = ${psQuote(root)}`,
    `Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {`,
    `  $_.ProcessId -ne $PID -and $_.ProcessId -ne ${selfPid} -and $_.ExecutablePath -and $_.ExecutablePath.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)`,
    `} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }`,
  ].join('\n');
  await runPs(script);
}

function removeIfExists(target) {
  try {
    fs.rmSync(target, { recursive: true, force: true });
    return true;
  } catch (_) {
    return false;
  }
}

async function removeUserPathEntry(binDir) {
  const script = [
    `$bin = ${psQuote(binDir)}`,
    `$key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)`,
    `$userPath = $key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)`,
    `if (-not [string]::IsNullOrEmpty($userPath)) {`,
    `  $parts = $userPath.Split(';') | Where-Object { $_ -and $_.Trim().TrimEnd('\\') -ne $bin.TrimEnd('\\') }`,
    `  try { $kind = $key.GetValueKind('Path') } catch { $kind = [Microsoft.Win32.RegistryValueKind]::ExpandString }`,
    `  $key.SetValue('Path', ($parts -join ';'), $kind)`,
    `}`,
    `$key.Close()`,
  ].join('\n');
  const result = await runPs(script);
  return result;
}

function safeAppPath(name, fallback) {
  try {
    return app.getPath(name);
  } catch (_) {
    return fallback;
  }
}

async function performUninstall(options) {
  const paths = uninstallPaths();
  const warnings = [];
  await killProcessesUnder(paths.installDir, process.pid);

  removeIfExists(path.join(safeAppPath('desktop', path.join(os.homedir(), 'Desktop')), 'PurrCat.lnk'));
  removeIfExists(
    path.join(
      safeAppPath('appData', process.env.APPDATA || path.join(os.homedir(), 'AppData', 'Roaming')),
      'Microsoft',
      'Windows',
      'Start Menu',
      'Programs',
      'PurrCat'
    )
  );
  removeIfExists(path.join(os.homedir(), '.local', 'bin', 'purrcat.cmd'));
  removeIfExists(path.join(os.homedir(), '.local', 'bin', 'purrcat-desktop.vbs'));
  await removeUserPathEntry(path.join(os.homedir(), '.local', 'bin'));

  const registryOk = await runPs(
    `Remove-Item -Path ${psQuote('HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\PurrCat')} -Recurse -Force -ErrorAction SilentlyContinue`
  );
  if (!registryOk) warnings.push('registry');

  const envOk = await runPs(
    `[Environment]::SetEnvironmentVariable('PURRCAT_HOME', $null, 'User')`
  );
  if (!envOk) warnings.push('env');

  if (options && options.deleteEmbedding) {
    if (!removeIfExists(paths.embeddingDir)) warnings.push('embedding');
  }
  if (options && options.deleteUserData) {
    if (!removeIfExists(paths.purrcatDir)) warnings.push('userData');
  }

  return { ok: true, warnings, paths };
}

async function scheduleInstallDirRemoval(installDir) {
  // Electron 退出时会让子进程随任务对象一起结束，改为经 WMI 创建独立进程执行删除
  try {
    const scriptPath = path.join(os.tmpdir(), `purrcat-uninstall-${Date.now()}.ps1`);
    const body = [
      'Start-Sleep -Seconds 2',
      `Remove-Item -LiteralPath ${psQuote(installDir)} -Recurse -Force -ErrorAction SilentlyContinue`,
      'Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue',
    ].join('\r\n');
    fs.writeFileSync(scriptPath, `\ufeff${body}`, 'utf8');
    const commandLine = `powershell.exe -NoProfile -ExecutionPolicy Bypass -File "${scriptPath}"`;
    await runPs(
      `$cmd = ${psQuote(commandLine)}; Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd } | Out-Null`
    );
  } catch (_) {}
}

async function finishUninstall(options) {
  const result = await performUninstall(options);
  await scheduleInstallDirRemoval(result.paths.installDir);
  return result;
}

ipcMain.handle('uninstall:get-info', async () => {
  const paths = uninstallPaths();
  return {
    ...paths,
    version: app.getVersion(),
    locale: app.getLocale(),
  };
});

ipcMain.handle('uninstall:run', async (event, options) => {
  try {
    const result = await finishUninstall(options || {});
    setTimeout(() => app.quit(), 120);
    return result;
  } catch (error) {
    return { ok: false, warnings: [], error: error.message };
  }
});

ipcMain.on('uninstall:close', () => app.quit());

function createUninstallWindow() {
  const win = new BrowserWindow({
    width: 560,
    height: 460,
    resizable: false,
    maximizable: false,
    minimizable: false,
    title: 'PurrCat',
    icon: APP_ICON,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'uninstall-preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      spellcheck: false,
    },
  });
  win.setMenuBarVisibility(false);
  win.loadFile(path.join(__dirname, 'uninstall.html'));
  win.once('ready-to-show', () => win.show());
}

app.whenReady().then(async () => {
  if (IS_UNINSTALL) {
    if (UNINSTALL_QUIET) {
      let result = { ok: false };
      try {
        result = await finishUninstall({});
      } catch (error) {
        console.error(`[PurrCat] 卸载失败: ${error.message}`);
      }
      console.log(`@@UNINSTALL${JSON.stringify(result)}`);
      app.exit(result && result.ok ? 0 : 1);
      return;
    }
    createUninstallWindow();
    return;
  }
  await startControlServer();
  const backendStarted = await createBackend();
  if (!backendStarted && backendConfigError) {
    dialog.showErrorBox('PurrCat 后端启动失败', backendConfigError.message);
    app.quit();
    return;
  }
  // 🌟 内置浏览器会话显式授权 pointerLock/fullscreen：
  //    WebContentsView 中的游戏（如 FPS 类）依赖 requestPointerLock，不授权会静默失败
  try {
    const browserSession = session.fromPartition('persist:browser');
    browserSession.setPermissionRequestHandler((_wc, permission, callback) => {
      callback(['pointerLock', 'fullscreen', 'media', 'audioCapture'].includes(permission));
    });
    // 🌟 会话级屏蔽应用自身 host：chrome-devtools-mcp 经 CDP 发起的导航不经过
    //    browser:navigate IPC，isSelfUrl 拦不住；这里在 persist:browser 的 webRequest 层兜底，
    //    避免 Agent 把应用自身页面（如 localhost:27182）当普通网页打开，
    //    两个同 origin 页面的 storage/WS 事件循环互相干扰。
    browserSession.webRequest.onBeforeRequest(
      { urls: ['http://*/*', 'https://*/*'] },
      (details, callback) => {
        if (details.resourceType === 'mainFrame' && isSelfUrl(details.url)) {
          pushTabEvent({ type: 'blocked', url: details.url, reason: '不能在内置浏览器中打开应用自身的地址' });
          callback({ cancel: true });
          return;
        }
        callback({});
      }
    );
  } catch (err) {
    console.warn('[PurrCat] browser session permission handler failed:', err);
  }
  // 🌟 主窗口防「夺舍」：chrome-devtools-mcp 经 CDP(9222) 发起的 Page.navigate 属于浏览器进程
  //    导航，不会触发 will-navigate（那里只拦非 web scheme），Agent 只要把主窗口当普通页面
  //    导航一次，整个 PurrCat UI 就被目标网页替换。这里在主窗口 session 的 mainFrame 请求层
  //    兜底：除应用自身的 /minimal 外一律取消，并转交应用内链接路由（http → 内置浏览器）。
  session.defaultSession.webRequest.onBeforeRequest(
    { urls: ['http://*/*', 'https://*/*'] },
    (details, callback) => {
      if (
        details.resourceType === 'mainFrame' &&
        mainWindow && !mainWindow.isDestroyed() &&
        details.webContentsId === mainWindow.webContents.id &&
        !isAppPageUrl(details.url)
      ) {
        routeUrlToApp(details.url);
        callback({ cancel: true });
        return;
      }
      callback({});
    }
  );
  createWindow();
  initAutoUpdate();
});

app.on('window-all-closed', () => {
  killBackendTree();
  app.quit();
});

// 🌟 GPU 进程崩溃自愈：首次崩溃写标记并自动重启（下次以软渲染启动）；
// 已是软渲染仍崩溃则不再折腾，避免无限重启循环
app.on('child-process-gone', (_e, details) => {
  if (details.type === 'GPU Process' && details.reason !== 'clean-exit') {
    console.error('[PurrCat] GPU 进程异常退出:', details.reason);
    if (!fs.existsSync(GPU_FLAG)) {
      try { fs.writeFileSync(GPU_FLAG, String(Date.now())); } catch (_) {}
      // 🌟 app.exit() 不触发 before-quit，必须先树杀后端，否则旧后端孤儿化
      // 占住 API 端口，重启后的新后端绑定失败 → 白屏（与 app:restart 同理）
      killBackendTree();
      app.relaunch();
      app.exit(0);
      spawnQuitWatchdog();
    }
  }
});

// 🌟 渲染进程崩溃自愈：自动重载页面，避免停留在白屏死状态
// 滑动窗口限流：60 秒内崩溃超过 5 次则放弃重载，防止崩溃循环烧 CPU
let _renderCrashTimes = [];
app.on('render-process-gone', (_e, wc, details) => {
  if (details.reason === 'clean-exit' || wc.isDestroyed()) return;
  // 主窗口渲染进程崩溃：界面即将（或无法）重载，先清场残留的原生浏览器视图，
  // 否则崩溃页上仍会盖着浏览器画面（刷新后重载未成功的场景尤其明显）
  if (mainWindow && !mainWindow.isDestroyed() && wc === mainWindow.webContents) {
    resetBrowserForHostReload();
  }
  const now = Date.now();
  _renderCrashTimes = _renderCrashTimes.filter((t) => now - t < 60_000);
  _renderCrashTimes.push(now);
  console.error('[PurrCat] 渲染进程异常退出:', details.reason,
    `(${_renderCrashTimes.length}/60s)`);
  if (_renderCrashTimes.length <= 5) {
    try { wc.reload(); } catch (_) {}
  }
});

app.on('before-quit', () => {
  killBackendTree();
  try { if (controlServer) { controlServer.close(); controlServer = null; } } catch (_) {}
  try { fs.unlinkSync(CONTROL_STATE_FILE); } catch (_) {}
  // 🌟 正常退出也挂看门狗：quit() 同样可能被注入 DLL 卡死成僵尸进程，
  // 后端虽已树杀但主进程残留，下次启动单实例锁会误判"已在运行"只聚焦僵尸窗口
  spawnQuitWatchdog();
  for (const [, t] of tabs) {
    // 🌟 mainWindow 可能已销毁（用户先关主窗口再触发退出等场景），访问已销毁对象的
    // contentView 会抛 "Object has been destroyed" 并中断退出流程 → 应用变僵尸
    try {
      if (mainWindow && !mainWindow.isDestroyed()) mainWindow.contentView.removeChildView(t.view);
    } catch (_) {}
    try { t.view.webContents.destroy(); } catch (_) {}
  }
  tabs.clear();
});
