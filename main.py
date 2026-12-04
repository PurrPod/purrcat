import asyncio
import multiprocessing
import os
import sys
import warnings
import argparse

from src.api_port import DEFAULT_API_PORT, resolve_api_port

# 默认只监听回环地址，避免 Windows 防火墙首次启动弹窗；需要让 Docker 沙盒访问
# 宿主 API 时显式设置 PURRCAT_API_HOST=0.0.0.0 再启动。
DEFAULT_API_HOST = os.environ.get("PURRCAT_API_HOST", "127.0.0.1").strip() or "127.0.0.1"


def _preflight_explicit_api_port() -> None:
    """Reject an explicitly unusable port before importing heavy agent modules."""

    # 🌟 spawn 子进程（工具隔离执行）会以 __mp_main__ 重跑本模块，且 sys.argv 被还原为
    # 父进程的原始命令行——此时 API 端口正被父进程占用，若继续校验就会把子进程直接
    # SystemExit(2) 掉，表现为所有隔离子进程工具（bash/request/fetch/search）都报
    # 「工具子进程意外终止」。此阶段 multiprocessing.parent_process() 尚未初始化，
    # 只能用模块名 __mp_main__ 判别；--multiprocessing-fork 则是打包态的同类标记。
    if (
        __name__ != "__main__"
        or "--api" not in sys.argv
        or "--multiprocessing-fork" in sys.argv
    ):
        return

    cli_port = None
    has_cli_port = False
    for index, argument in enumerate(sys.argv):
        if argument == "--api-port":
            has_cli_port = True
            next_argument = sys.argv[index + 1] if index + 1 < len(sys.argv) else None
            cli_port = (
                "__missing__"
                if next_argument is None or next_argument.startswith("--")
                else next_argument
            )
            break
        if argument.startswith("--api-port="):
            has_cli_port = True
            cli_port = argument.split("=", 1)[1]
            if cli_port == "":
                cli_port = "__missing__"
            break

    requested = cli_port if has_cli_port else os.environ.get("PURRCAT_API_PORT")
    if requested is None:
        return

    try:
        resolve_api_port(requested)
    except ValueError as exc:
        print(f"PurrCat API startup error: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


_preflight_explicit_api_port()

# Windows 下管道 stdout/stderr 默认 GBK 编码，print 含 emoji 会抛
# UnicodeEncodeError 直接崩掉整个后端进程（Electron 用管道拉起时必现）。
# 必须在导入任何业务模块之前重配为 UTF-8 + errors=replace，杜绝崩溃。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 🌟 配置初始化必须在所有业务模块 import 之前执行：
# import 链上存在模块级副作用（如 usage_tracer 实例化时会创建 ~/.purrcat 子目录），
# 若目录先被创建，"目录存在即跳过"的判断会让模板配置永远不生成（首启配置为空的根因）
from src.utils.initial import ensure_initialized

ensure_initialized()

# 🌟 静态资源 MIME 修正：Python 的 mimetypes 在 Windows 上读注册表猜类型，
# 普通用户机器上 .js 常被注册为 text/plain（Windows 默认值），Starlette 便会以
# text/plain 返回前端 JS 包 → Chromium 拒绝执行模块脚本 → 首屏白屏（只剩 CSS
# 渲染的顶部网点条）。开发者机器因装过开发工具注册表正确，故无法本地复现。
# 必须在 StaticFiles 挂载（guess_type 调用）前强制覆盖。
import mimetypes as _mimetypes

_mimetypes.add_type("text/javascript", ".js")
_mimetypes.add_type("text/javascript", ".mjs")
_mimetypes.add_type("text/css", ".css")


def _setup_file_logging():
    """🌟 stdout/stderr 同步落盘到 ~/.purrcat/logs/backend.log。
    生产模式后端由 Electron 管道拉起，用户看不到控制台；后端崩溃时报错
    只打在无人可见的管道里（表现为白屏，无从排查）。落盘后让用户把日志
    发回来即可定位。注意：若连日志文件都没生成，说明解释器本身没起来
    （DLL 缺失/杀软拦截），这本身就是强信号。
    """
    try:
        import datetime as _dt

        from src.utils.initial import PURRCAT_DIR

        class _Tee:
            def __init__(self, stream, fobj):
                self._stream, self._f = stream, fobj

            def write(self, s):
                try:
                    self._stream.write(s)
                except Exception:
                    pass
                try:
                    self._f.write(s)
                except Exception:
                    pass

            def flush(self):
                for target in (self._stream, self._f):
                    try:
                        target.flush()
                    except Exception:
                        pass

            # 🌟 uvicorn 的 logging formatter 会调用 sys.stdout.isatty()，
            # 其他库也可能访问 fileno()/encoding/writelines 等——未实现的属性
            # 一律透传给原始流，避免 "no attribute" 崩溃。
            # 下划线守卫：防止 _stream 尚未赋值时（copy/pickle 等）无限递归
            def isatty(self):
                return False

            def __getattr__(self, name):
                if name.startswith("_"):
                    raise AttributeError(name)
                return getattr(self._stream, name)

        log_dir = os.path.join(PURRCAT_DIR, "logs")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "backend.log")
        # 超过 5MB 轮转，防止无限增长
        try:
            if os.path.exists(log_path) and os.path.getsize(log_path) > 5 * 1024 * 1024:
                os.replace(log_path, log_path + ".old")
        except Exception:
            pass
        # buffering=1 行缓冲：进程被强杀（taskkill /F）时也不丢最后的崩溃日志
        _f = open(log_path, "a", encoding="utf-8", errors="replace", buffering=1)
        sys.stdout = _Tee(sys.stdout, _f)
        sys.stderr = _Tee(sys.stderr, _f)
        print(
            f"=== PurrCat backend start {_dt.datetime.now():%Y-%m-%d %H:%M:%S} "
            f"pid={os.getpid()} log={log_path} ==="
        )
    except Exception:
        pass  # 日志系统绝不能阻断主流程


_setup_file_logging()

# 安装器调用：依赖检测与单项部署（不导入 Agent，避免初始化副作用与长启动）
if "--check-deps" in sys.argv or "--deploy" in sys.argv:
    from src.utils.deploy_cli import main as _deploy_cli_main

    raise SystemExit(_deploy_cli_main(sys.argv[1:]))

# 核心模块
from src.agent import init_agent, shutdown_agent, branch_session
from src.tool.callmcp.session_manager import mcp_manager

# 定义一个全局事件，防止 API 和 LLM 在未初始化完之前偷跑
SYSTEM_READY_EVENT = asyncio.Event()


def _setup_warnings():
    warnings.filterwarnings("ignore", category=RuntimeWarning, message="coroutine 'ExpiringCache._start_clear_cron' was never awaited")
    warnings.filterwarnings("ignore", category=UserWarning, message="pkg_resources is deprecated as an API")
    # 兼容旧版本遗留的 PyTorch 警告过滤（当前默认 ONNX 推理，不再加载 torch）
    warnings.filterwarnings("ignore", message=".*'pin_memory' argument is set as true but no accelerator is found.*", category=UserWarning)


async def _bg_heavy_init():
    """🌟 终极重构：打散耗时任务，按优先级延迟加载，保证秒级首屏"""

    # 1. 强制休眠 0.5 秒，让 FastAPI 的 uvicorn 先完成绑定
    await asyncio.sleep(0.5)
    print("[Info] API/UI ready; warming up background services...")

    # 2. 沙盒镜像 & MCP/Skill 元数据（不阻塞前台）
    # 嵌入模型只在目录缺失/为空时后台下载；旧版本留给记忆设置页显式更新；
    # 与部署页共用 embedding_setup 的下载锁，避免并发写同一目录
    def _init_light_tools():
        # openai 在模型执行器里是懒导入（约 1.5s，全量类型树）；
        # 此时 uvicorn 已绑定端口，在这里预热，避免用户首条消息承担这段导入
        import openai  # noqa: F401

        from src.tool.callmcp.callmcp import initialize_mcp_sync
        from src.tool.search.mcp_search import MCPSearcher
        from src.tool.search.skill_search import SkillSearcher
        from src.utils.sandbox_setup import ensure_sandbox_image

        initialize_mcp_sync()
        MCPSearcher()  # 触发 __init__ 读取 JSON
        SkillSearcher()  # 触发 __init__ 读取 MD
        ensure_sandbox_image()     # 缺则后台线程拉取 light 镜像

    await asyncio.to_thread(_init_light_tools)

    # 🌟 依赖就绪检查：git/uv/node/嵌入模型/沙盒，缺则向 requests.json 推送 pending 警告
    # 放在 _init_light_tools 之后：此时沙盒镜像拉取线程已派发，检查结果反映最新状态
    try:
        from src.utils.dependency_check import check_and_warn_dependencies
        check_and_warn_dependencies()
    except Exception as e:
        print(f"[Warn] Dependency check failed: {e}")

    # 嵌入模型版本检查：缺失或为空时自动下载；旧版本不自动替换
    try:
        from src.utils.embedding_setup import ensure_embedding_model

        ensure_embedding_model()
    except Exception as e:
        print(f"[Warn] Embedding model check failed: {e}")

    # 🌟 记忆系统健康检查：配置版本 / SQLite 结构 / FTS / 向量 collection
    # 有问题时自动迁移（写前备份），仍有未修复项只记录日志
    try:
        from src.memory.health import run_startup_check

        await asyncio.to_thread(run_startup_check)
    except Exception as e:
        print(f"[Warn] Memory system check failed: {e}")

    # 3. 释放一下事件循环，防卡顿
    await asyncio.sleep(0.1)

    # 4. 启动传感器 (由于已经将下载改为了后台线程，这里不会阻塞)
    def _start_sensors():
        from src.sensor import auto_discover_and_start

        auto_discover_and_start()

    await asyncio.to_thread(_start_sensors)

    await asyncio.sleep(0.1)

    # 5. 后台慢速加载：计算向量和加载大模型
    def _build_heavy_vectors():
        from src.tool.search.mcp_search import MCPSearcher
        from src.tool.search.skill_search import SkillSearcher

        MCPSearcher().build_vectors_in_background()
        SkillSearcher().build_vectors_in_background()

    # 用独立的 Task 去算矩阵，完全不影响主体
    asyncio.create_task(asyncio.to_thread(_build_heavy_vectors))

    # 后台会话对账 (取代原本开局的耗时操作)
    def _reconcile_sessions():
        from src.agent.session_store import SessionStore
        from src.harness.process import TASK_INSTANCES
        from src.utils.graph_api import migrate_graphs_to_folders
        from src.utils.task_store import reconcile_disk_task_states

        # 旧单文件 graph → 文件夹结构（幂等）
        migrated = migrate_graphs_to_folders()
        if migrated:
            print(f"[Info][Graph] Migrated {len(migrated)} graph(s) to folder layout: {migrated}")

        # 上次进程崩溃/被掐断时留下的 running 一律修正为 interrupted；
        # 跳过本进程内确实还在跑的任务，避免误改活跃状态。
        from src.harness.enums import TaskState

        active_ids = {
            task_id
            for task_id, task in list(TASK_INSTANCES.items())
            if getattr(task, "state", None)
            in (TaskState.RUNNING, TaskState.STARTING)
        }
        fixed = reconcile_disk_task_states(skip_ids=active_ids)
        if fixed:
            print(f"[Info][Task] Reconciled {len(fixed)} stale running task(s): {fixed}")

        from src.agent.manager import manager

        active_agent = manager.get_agent()
        skip_ids = {active_agent.session_id} if active_agent else set()
        SessionStore.background_sync_sessions(skip_ids=skip_ids)

    asyncio.create_task(asyncio.to_thread(_reconcile_sessions))

    # 6. 低频磁盘维护：启动时只读探测一次数据盘空洞（仅缓存，不压缩不提权），
    #    构建缓存超过 7 天未清理则后台清一次（Docker 未运行会自动跳过）
    def _disk_maintenance_probe():
        from src.utils.disk_maintenance import get_disk_status, maybe_weekly_prune

        try:
            get_disk_status()
        except Exception as e:
            print(f"[Warn] Startup disk status probe failed (ignored): {e}")
        maybe_weekly_prune()

    asyncio.create_task(asyncio.to_thread(_disk_maintenance_probe))

    SYSTEM_READY_EVENT.set()
    print("[Info] All background subsystems dispatched.")


async def init_core(cli_session_id: str = None, cli_branch_name: str = None):
    os.environ.pop("HTTP_PROXY", None)
    os.environ.pop("HTTPS_PROXY", None)

    # 1. 核心 Agent 在主线程立即启动，保证 API 秒开
    init_agent(session_id=cli_session_id)

    if cli_branch_name:
        new_id = branch_session(cli_branch_name)
        print(f"[Info] Created and switched to new branch from {cli_session_id or 'latest session'}: {cli_branch_name} ({new_id})")

    # 2. 启动后台异步预热，使用 asyncio.create_task 替代 threading.Thread
    asyncio.create_task(_bg_heavy_init())

    print("[Info][Agent] Agent core initialized; heavy services warming up in background...")


async def shutdown_core():
    # 强制清理遗留的 MCP Server 子进程
    try:
        await mcp_manager.shutdown_all()
    except Exception:
        pass
    await asyncio.to_thread(shutdown_agent)


async def run_api(host: str = DEFAULT_API_HOST, port: int = DEFAULT_API_PORT):
    import logging

    import uvicorn

    from src.server.app import create_app

    app = create_app(port)

    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    
    # 🌟 关键修复：关闭 Uvicorn 的信号处理，统一由外层 main 处理 Ctrl+C
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    # 取消 uvicorn 的 signal handler 注册
    server.install_signal_handlers = lambda: None
    
    try:
        await server.serve()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass


async def main_async(enable_api: bool, api_port: int, cli_session: str = None, cli_branch: str = None):
    # 启动核心
    await init_core(cli_session, cli_branch)

    tasks = []
    if enable_api:
        print(f"[Info] API server: http://{DEFAULT_API_HOST}:{api_port}")
        api_task = asyncio.create_task(run_api(port=api_port))
        tasks.append(api_task)

    try:
        if tasks:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        else:
            print("[Info] Headless mode running; press Ctrl+C to exit...")
            await asyncio.Event().wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        # 清理所有任务
        for t in tasks:
            if not t.done():
                t.cancel()
        await shutdown_core()


def main():
    # 🌟 PyInstaller 打包后 Windows spawn 子进程必需：检测到自己是 spawn 的子进程时
    # 直接执行 multiprocessing 引导协议，而不是重新跑一遍主程序入口（否则会再起一个服务端）
    multiprocessing.freeze_support()

    _setup_warnings()

    parser = argparse.ArgumentParser(description="PurrCat Agent")
    parser.add_argument("--headless", action="store_true", help="兼容保留参数（TUI 已移除，始终无界面运行）")
    parser.add_argument("--session", type=str, help="Specify session ID to load")
    parser.add_argument("--branch", type=str, help="Create new branch with given name on startup")
    parser.add_argument("--api", action="store_true", help="Enable API server")
    parser.add_argument(
        "--api-port",
        type=int,
        default=None,
        help=(
            "API server port (overrides PURRCAT_API_PORT; "
            "defaults to 27182 with automatic fallback)"
        ),
    )
    args = parser.parse_args()

    api_port = DEFAULT_API_PORT
    if args.api:
        requested_api_port = (
            args.api_port
            if args.api_port is not None
            else os.environ.get("PURRCAT_API_PORT")
        )
        try:
            api_port = resolve_api_port(requested_api_port)
        except ValueError as exc:
            parser.error(str(exc))
        print(f"[Info] API port selected: {api_port}")

    try:
        asyncio.run(main_async(
            enable_api=args.api,
            api_port=api_port,
            cli_session=args.session,
            cli_branch=args.branch
        ))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
