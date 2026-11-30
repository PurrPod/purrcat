# SPEC-053：UI 插件后端按 `plugin.json` 声明的 `command` / `args` 启动

## 背景

极简模式插件后端目前只认 `server/server.js`，并固定用 `node` 拉起；插件无法选择解释器或运行时（Python、`uv run`、
`npm start` 等），也无法为后端指定工作目录。这与「插件自带后端」的通用能力不符。

## 行为

- `plugin.json` 的 `backend` 支持声明启动命令：

  ```json
  "backend": {
    "command": "uv",
    "args": ["run", "python", "server/main.py"],
    "cwd": "server"
  }
  ```

  - `command`：必填，可执行名（走 `PATH`）或可执行文件路径；相对路径以插件目录为基准，禁止 `..` 越出插件目录。
  - `args`：可选，字符串数组，原样传给子进程。
  - `cwd`：可选，相对插件目录的工作目录，缺省为插件目录。
- 宿主按 `command` / `args` / `cwd` 直接拉起子进程（不走 shell），stdin/stdout 的 ready 握手与 RPC 协议保持不变。
- Windows 下解析到 `.cmd` / `.bat` 的命令（如 `npm`）自动经 `cmd.exe /c` 启动。
- 兼容旧插件：未声明 `backend.command` 时，仍检测 `server/server.js` 并用 `node` 启动；同时保留其 `server/package.json` 的 npm 依赖安装行为。
- 清单接口的 `backend` 字段：新写法返回 `{ "kind": "command", "command", "args", "cwd"? }`；旧写法仍返回 `{ "kind": "npm" }`。

## 验收标准

- [ ] AC-1：`plugin.json` 声明 `backend.command` 时，清单 `backend` 如实返回命令、参数与工作目录。
- [ ] AC-2：启动定位优先使用声明的命令；相对可执行路径解析到插件目录内，越界或不存在时报进程层错误。
- [ ] AC-3：未声明命令且存在 `server/server.js` 时回退为 `node` 启动，行为与改动前一致。
- [ ] AC-4：Windows 下 `.cmd` / `.bat` 命令被 `cmd.exe /c` 包裹；其他平台原样传 argv。

## 非目标

- 不引入依赖安装声明（`pip install` / `go build` 等）；非 Node 后端自行随插件携带依赖。
- 不新增沙箱或命令白名单；仍沿用「插件全信」治理模型。

## 测试矩阵

| 层级 | 位置 | 覆盖的验收标准 |
| --- | --- | --- |
| L0 | `tests/l0/test_api_plugin_manifest.py` | AC-1 ~ AC-4 |

## 风险与回滚

- 旧插件目录若同时写了无效 `backend` 和 `server/server.js`，会回退到旧行为。
- 回滚：恢复 `plugin_runtime_support.locate_plugin_entry` 的 `server/server.js` 固定定位，并还原对应文档。
