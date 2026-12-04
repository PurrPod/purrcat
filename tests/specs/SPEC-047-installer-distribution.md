# SPEC-047：安装器分发与依赖部署 CLI

## 背景

`installer/` 目前通过 `install.ps1` 走源码安装（git clone + uv sync + npm install），与项目实际的 PyInstaller 预编译分发模型冲突；安装完成后也无法在安装器内完成嵌入模型下载与运行环境检测。`dist/main` 与 `release/` 长期未重建，包内仍是旧 `ui/dist`，缺少 `ui/web-minimal` 与内置插件。

## 行为

- 安装器以单 exe 分发，内置压缩 payload；安装时解压到用户选择的目录，并注册 `purrcat` 命令、快捷方式与「应用和功能」登记项。
- 安装后依次引导：嵌入模型下载 → LLM 模型配置 → 运行环境检测（uv / Node.js / Docker 与沙盒镜像）。
- 运行环境检测与部署复用后端已有实现：安装器通过 `main.exe --check-deps` 与 `main.exe --deploy <item>` 调用，输出行协议 `@@{json}`。
- 主程序支持 `PurrCat.exe --uninstall`：注销命令与登记项、删除快捷方式与安装目录，可选删除嵌入模型与 `~/.purrcat`。
- 拉取沙盒镜像前先探测各默认源：遇到 401 先向 registry 换取匿名 token，再读取镜像清单并实际下载 layer blob 的首段，确认清单与层数据都可取后才按延迟从低到高尝试；拿不到 token 或层数据超时的源视为不可用，排在最后兜底。设置页配置的自定义镜像源按 `{registry}/purrpod/purrcat-sandbox:light` 解析，保持最高优先级且不参与探测。

## 验收标准

- [ ] AC-1：`python main.py --check-deps` 输出一行以 `@@` 开头的 JSON，包含 `uv/node/sandbox/embedding` 四项状态。
- [ ] AC-2：`python main.py --deploy <未知项>` 返回非零退出码并输出 `@@{"type":"done","ok":false}`。
- [ ] AC-3：`deploy_tasks.set_log_sink()` 生效期间，`append_log` 同时把同一行交给旁路；取消后不再调用。
- [ ] AC-4：构建产物包含 10 个内置插件、`assets/host.js`、`shared/manifest.json`，安装包内后端可正常返回插件清单。
- [ ] AC-5：`PurrCat.exe --uninstall --yes` 能移除登记项、短命令与安装目录。
- [ ] AC-6：默认镜像源按「清单 + layer 首段」探测的延迟排序，401 需先换匿名 token；自定义源固定第一且不探测，探测失败（含 token 被拒、层数据超时）的源保留为兜底。

## 非目标

- 不迁移 electron-updater 的自动更新通道（仍由 `npm run dist` 的 NSIS 产物提供）。
- 不改动 `/api/*` HTTP 契约。
- 不引入新的第三方压缩/解压依赖。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_deploy_cli.py` | AC-1、AC-2、AC-3 |
| L0 | `tests/l0/test_sandbox_sources.py` | AC-6 |
| L3 | `scripts/build_installer.mjs` 的构建断言 | AC-4、AC-5 |

## 风险与回滚

- 风险：payload 解压时间长、覆盖安装残留、按进程名误杀。
- 回滚：保留 `npm run dist`（NSIS）与源码模式 `install.ps1`，必要时可退回旧分发链路。
