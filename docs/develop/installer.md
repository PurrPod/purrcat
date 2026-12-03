# 桌面壳与安装器

两个独立 Electron 应用：`electron/` 是运行时的桌面壳，`installer/` 是分发用的图形安装器。后端打包脚本是根目录的 `main.spec`。

## 桌面壳（`electron/`）

```text
electron/
├─ main.js              # 主进程：窗口、单实例锁、GPU 降级、sidecar、内置浏览器 IPC、卸载模式
├─ preload.js           # contextBridge 暴露 window.purrcat
├─ api-port.cjs         # 端口选择与冲突探测
├─ uninstall.html       # 卸载界面
├─ uninstall.js
└─ uninstall-preload.js
```

- 窗口统一加载 `http://127.0.0.1:<apiPort>/minimal/`，开发与生产同一条路径。
- 内置浏览器用 `WebContentsView`，属于原生层，永远盖在 DOM 之上；相关能力走 `browser:*` IPC。
- 后端是 sidecar：开发时 `uv run python main.py`，打包后是可执行文件，位置为 `resources/backend/main.exe`。
- 控制口信息写到 `~/.purrcat/run/control.json`，供外部进程发现端口与令牌。
- 安全约束：必须 `contextIsolation: true` + `contextBridge`，禁止 `nodeIntegration`。
- 禁用 GPU 等降级开关在启动参数中处理；改动后至少验证一次冷启动。

## 后端打包（`main.spec`）

```powershell
uv run pyinstaller main.spec    # 产出 dist/main
```

- 把项目根加入 `sys.path`，再用 `collect_all('src')` 收集源码内的数据文件。
- `datas` 必须包含 `ui/web-minimal`（宿主、内置插件与共享运行时）与 `scripts/acp_relay.py`。
- `chromadb`、`tokenizers`、`onnxruntime` 存在大量动态导入，必须 `collect_all`，否则记忆功能会在运行时空表。
- Windows 额外收集 `winpty`（含 `winpty-agent.exe` / `OpenConsole.exe`），漏掉会导致终端 PTY 初始化失败。
- 显式 `excludes` 掉 torch、transformers、playwright、opencv 等重依赖；UPX 必须关闭，否则原生 DLL 会被压坏。

## 一键构建安装器

```powershell
npm run dist:installer      # scripts/build_installer.mjs
```

流水线顺序（不可颠倒）：

1. 清理 `dist/`、`release/`、`release-installer/` 与旧 payload。
2. `scripts/sync-vendor.mjs` → `npm run build:ui`，补齐 `ui/web-minimal/shared` 与宿主产物。
3. `uv run pyinstaller main.spec --noconfirm --clean`。
4. 断言 `_internal/ui/web-minimal/plugins/builtin` 恰好 9 个、`assets/host.js`、`shared/manifest.json`、`scripts/acp_relay.py` 存在——防止旧版 `ui/dist` 产物混入。
5. `electron-builder --win --dir` 产出 `release/win-unpacked`。
6. 用 `7zip-bin` 自带的 `7za.exe` 把 `win-unpacked` 压成 `build/payload.7z`，同时写 `build/payload.json`（解压后总字节数、文件数、应用版本）。
7. 以 `installer/electron-builder.yml` 打便携版单文件安装器，输出 `release-installer/PurrCat-Setup-<version>.exe`。

> `npm run dist`（NSIS）仍是 electron-updater 的更新通道；便携安装器不参与自动更新。

### GitHub 自动发版

在 GitHub 上发布 Release（`release: published`），或手动触发 `PurrCat Release` workflow 时，`build-windows` job 会在 `windows-latest` 上自动执行 `npm run dist:installer`，并把 `release-installer/PurrCat-Setup-<version>.exe` 上传到对应 Release。

- 构建前会用 tag（`v1.2.0` → `1.2.0`）同步根 `package.json`、`package-lock.json` 与 `installer/package.json` 的版本，无需手动改。
- 依赖安装：`npm ci` + `uv sync --locked --group dev`（PyInstaller 在 dev 组）。
- 手动触发时 build 与 publish 并行，上传前会轮询等待 Release 创建完成。
- 单个 job 超时 60 分钟；PyInstaller 与 Electron 打包是主要耗时。

## 安装器（`installer/`）

```text
installer/
├─ main.js               # 安装流程：校验、解压 payload、注册命令与快捷方式、后端部署 IPC
├─ preload.js            # 安装相关 IPC
├─ electron-builder.yml  # 便携单文件打包配置
├─ renderer/             # 安装向导界面
└─ assets/               # 图标
```

开发模式（需要仓库里已有 `build/payload.7z`，否则界面会提示缺少 payload）：

```powershell
npm run installer:dev
```

安装流程：

1. 语言 → 安装位置 → 数据目录。安装位置默认 `%LOCALAPPDATA%\Programs\PurrCat`（HKCU，无需提权）；`Program Files` 会被拒绝，避免卸载时无权限自删除。
2. 校验路径、`payload.7z` 是否存在与磁盘空间（按 payload.json 的解压后体积计算）。
3. 先把 `data_root` 写入 `~/.purrcat/settings.json`，后续嵌入模型才会落到用户选的盘。
4. 按可执行文件路径前缀停掉正在运行的旧实例，用 `7za -bsp1` 解压到 `<安装目录>.purrnew`，再改名切换正式目录（失败回滚），最后异步删除旧目录。
5. 注册：`~/.local/bin/purrcat.cmd`（直接启动安装目录的 `PurrCat.exe`）、用户 PATH、`PURRCAT_HOME`、桌面与开始菜单快捷方式（含「卸载 PurrCat」）、`HKCU\...\Uninstall\PurrCat` 登记项。
6. 嵌入模型下载：调用 `<安装目录>/resources/backend/main.exe --deploy embedding`，日志实时回显。
7. LLM 模型配置：可测试连接并写入 `~/.purrcat/model.json`，也可跳过。
8. 运行环境检测：`main.exe --check-deps` 返回 uv / Node.js / Docker 与沙盒镜像状态；每一项都可以就地部署（`main.exe --deploy uv|node|sandbox`），也可以稍后在应用内「设置中心 → 部署」处理。
9. 完成页可选立即启动。

## 卸载

`PurrCat.exe --uninstall` 打开卸载界面（开始菜单与安装目录均有入口；「应用和功能」调用同一命令）：

- 停止安装目录下的所有进程。
- 删除桌面/开始菜单快捷方式、`~/.local/bin/purrcat.cmd`、`PURRCAT_HOME`、`HKCU\...\Uninstall\PurrCat`。
- 可选删除 `<data_root>/embedding`（嵌入模型）与 `~/.purrcat`（会话、记忆、插件、模型配置）。
- 退出后由独立 PowerShell 进程删除安装目录；`--yes` 为静默模式，供构建验证使用。

## 打包后自检

1. 直接运行 `release/win-unpacked/resources/backend/main.exe --api --headless --api-port 18080`（建议用临时 `USERPROFILE`）。
2. `GET /minimal/` 返回宿主页面；`/api/webmin/manifest` 的 `plugins` 恰好 10 个，`shared` 含 katex/highlight。
3. 逐个请求插件入口文件应为 200；`.js` 的 `Content-Type` 必须是 `text/javascript`。
4. 往 `~/.purrcat/webmin-plugins/<id>` 放一个临时插件，manifest 应出现 `origin=user`，静态资源 200；删除后消失。
5. 运行 `release/win-unpacked/PurrCat.exe`，确认窗口加载 `/minimal/` 且 `~/.purrcat/logs/backend.log` 无异常。
6. `main.exe --check-deps` 输出合法 JSON；安装器静默安装（`--smoke-install <目录>`）与 `PurrCat.exe --uninstall --yes` 能正确注册与清理。
