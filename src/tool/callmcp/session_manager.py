"""MCP 会话管理器 - 处理 MCP Server 长连接维护"""

from __future__ import annotations

import asyncio
import atexit
import shutil
import threading
import time
from typing import TYPE_CHECKING, Dict

from src.tool.callmcp import _shared
from src.utils.config import get_enriched_env, get_mcp_config

if TYPE_CHECKING:
    from mcp import ClientSession

# ── 延迟初始化核心原语 ──
_mcp_loop = None
_mcp_thread = None
_init_lock = threading.Lock()


def _start_mcp_loop(loop):
    """启动 MCP 专用事件循环"""
    asyncio.set_event_loop(loop)
    loop.run_forever()


def ensure_mcp_loop():
    """确保事件循环和后台物理线程已安全拉起"""
    global _mcp_loop, _mcp_thread
    if _mcp_loop is None:
        with _init_lock:
            if _mcp_loop is None:
                _mcp_loop = asyncio.new_event_loop()
                _mcp_thread = threading.Thread(
                    target=_start_mcp_loop,
                    args=(_mcp_loop,),
                    name="MCP_EventLoop_Thread",
                    daemon=True,
                )
                _mcp_thread.start()
    return _mcp_loop


def load_configs() -> dict:
    """加载 MCP Server 配置"""
    try:
        return get_mcp_config().get("mcpServers", {})
    except Exception as e:
        print(f"[Error][MCP] Failed to load config: {e}")
        return {}


def _config_fingerprint(config: dict) -> str:
    """计算启动配置指纹：command/args/env 任一变化即需要重启子进程"""
    return _shared.config_fingerprint(config)


class MCPSessionManager:
    """MCP 长连接会话管理器 (解决跨 Task 退出报错问题)"""

    def __init__(self):
        self.sessions: Dict[str, dict] = {}
        self.locks: Dict[str, asyncio.Lock] = {}
        self.lifecycle_tasks: Dict[str, asyncio.Task] = {}
        self.DEFAULT_IDLE_TIMEOUT = 3000
        self._cleaner_started = False
        self._cleaner_lock = threading.Lock()

    def ensure_cleaner_started(self):
        """确保闲置资源回收任务已注册到事件循环"""
        if not self._cleaner_started:
            with self._cleaner_lock:
                if not self._cleaner_started:
                    loop = ensure_mcp_loop()
                    asyncio.run_coroutine_threadsafe(self._idle_cleaner_task(), loop)
                    self._cleaner_started = True

    async def _get_lock(self, server_name: str) -> asyncio.Lock:
        if server_name not in self.locks:
            self.locks[server_name] = asyncio.Lock()
        return self.locks[server_name]

    async def _serve_session(
        self, server_name: str, config: dict, read, write, ready_event: asyncio.Event
    ):
        """握手成功后注册会话槽位，并阻塞到关闭信号或连接断开。"""
        from mcp import ClientSession

        async with ClientSession(read, write) as session:
            await session.initialize()
            close_event = asyncio.Event()

            self.sessions[server_name] = {
                "session": session,
                "last_active": time.time(),
                "close_event": close_event,
                "fingerprint": _config_fingerprint(config),
            }
            ready_event.set()
            print(f"[Info][MCP] Connected to {server_name}")
            await close_event.wait()

    async def _server_lifecycle_task(
        self, server_name: str, config: dict, ready_event: asyncio.Event
    ):
        try:
            if _shared.is_http_config(config):
                await self._run_http_session(server_name, config, ready_event)
            else:
                await self._run_stdio_session(server_name, config, ready_event)

        except Exception as e:
            ready_event.set()
            print(f"[Warn][MCP] Server '{server_name}' failed or disconnected: {e}")
        finally:
            if server_name in self.sessions:
                del self.sessions[server_name]
            if server_name in self.lifecycle_tasks:
                del self.lifecycle_tasks[server_name]

    async def _run_http_session(
        self, server_name: str, config: dict, ready_event: asyncio.Event
    ):
        """Streamable HTTP 传输；trust_env=False 避免系统代理劫持 localhost。"""
        import httpx
        from mcp.client.streamable_http import streamable_http_client

        raw_headers = config.get("headers")
        headers = raw_headers if isinstance(raw_headers, dict) else None
        timeout = httpx.Timeout(connect=30, read=None, write=30, pool=30)

        async with httpx.AsyncClient(
            trust_env=False, headers=headers, timeout=timeout
        ) as client:
            async with streamable_http_client(
                str(config.get("url")).strip(), http_client=client
            ) as (read, write, _get_session_id):
                await self._serve_session(server_name, config, read, write, ready_event)

    async def _run_stdio_session(
        self, server_name: str, config: dict, ready_event: asyncio.Event
    ):
        raw_command = config.get("command", "")
        if not raw_command:
            print(f"[Warn][MCP] Server '{server_name}' config missing command or url")
            ready_event.set()
            return

        # 核心修复：安全处理 env，防止值为 null/None 导致 {**os.environ, **None} 崩溃
        # 合并注册表最新 PATH：用户中途安装 node/npx 后无需重启程序即可连上 MCP
        custom_env = config.get("env")
        if not isinstance(custom_env, dict):
            custom_env = {}

        # 确保 env 值全部转字符串，并剥离父进程（桌面壳 venv）的 Python 变量，
        # 否则 uv/uvx/npx 子进程会复用 PYTHONHOME/PYTHONPATH 导致启动即崩溃。
        safe_env = _shared.build_safe_env(custom_env, get_enriched_env())

        # 用合并后的 PATH 解析命令，新装依赖的安装目录（如 nodejs）才能被 which 到
        resolved_command = (
            shutil.which(raw_command, path=safe_env.get("PATH")) or raw_command
        )

        from mcp import StdioServerParameters
        from mcp.client.stdio import stdio_client

        server_params = StdioServerParameters(
            command=resolved_command,
            args=config.get("args", []),
            env=safe_env,
        )

        async with stdio_client(server_params) as (read, write):
            await self._serve_session(server_name, config, read, write, ready_event)

    async def _idle_cleaner_task(self):
        while True:
            try:
                await asyncio.sleep(5)
                now = time.time()
                servers = load_configs()

                for server_name in list(self.sessions.keys()):
                    ctx = self.sessions.get(server_name)
                    if not ctx:
                        continue

                    config = servers.get(server_name, {})
                    timeout = config.get("idle_timeout", self.DEFAULT_IDLE_TIMEOUT)

                    if now - ctx["last_active"] > timeout:
                        print(
                            f"[Info][MCP] '{server_name}' idle over {timeout}s, closing to release resources"
                        )
                        await self._close_session(server_name)
            except Exception as e:
                print(f"[Warn][MCP] Cleaner error: {e}; continuing")
                await asyncio.sleep(1)

    async def _close_session(self, server_name: str):
        if server_name in self.sessions:
            self.sessions[server_name]["close_event"].set()

    async def shutdown_all(self):
        print("[Info][MCP] Sending shutdown signal to MCP subprocesses")
        tasks = [self._close_session(name) for name in list(self.sessions.keys())]
        if tasks:
            await asyncio.gather(*tasks)
            await asyncio.sleep(0.5)
        print("[Info][MCP] All MCP subprocesses stopped")

    async def get_session(self, server_name: str, config: dict) -> ClientSession:
        lock = await self._get_lock(server_name)
        async with lock:
            if server_name in self.sessions:
                ctx = self.sessions[server_name]
                # 指纹一致复用长连接
                if ctx.get("fingerprint") == _config_fingerprint(config):
                    ctx["last_active"] = time.time()
                    return ctx["session"]

                # 配置已变化（如用户补填了 env / 修改了启动命令）：
                # env 在子进程 spawn 时固化，必须重启进程才能生效
                print(
                    f"[Info][MCP] '{server_name}' config changed, restarting subprocess"
                )
                await self._close_session(server_name)
                old_task = self.lifecycle_tasks.get(server_name)
                if old_task:
                    try:
                        # 等待旧生命周期任务退出（会终止旧子进程并清理 sessions 槽位），
                        # 防止旧任务的 finally 误删新会话
                        await asyncio.wait_for(asyncio.shield(old_task), timeout=15)
                    except Exception:
                        pass

            print(
                f"[Info][MCP] Starting {server_name} and opening persistent connection..."
            )
            ready_event = asyncio.Event()

            task = asyncio.create_task(
                self._server_lifecycle_task(server_name, config, ready_event)
            )
            self.lifecycle_tasks[server_name] = task

            try:
                await asyncio.wait_for(ready_event.wait(), timeout=120.0)
            except asyncio.TimeoutError:
                raise RuntimeError(f"MCP Server '{server_name}' 启动超时 (120s)")

            if server_name not in self.sessions:
                raise RuntimeError(
                    f"无法连接到 MCP Server '{server_name}'，进程可能启动即崩溃。"
                )

            return self.sessions[server_name]["session"]


# 创建轻量级单例（此时内部不会启动任何线程或异步循环）
mcp_manager = MCPSessionManager()


def _on_system_exit():
    """系统退出时清理资源"""
    if _mcp_loop is not None and _mcp_loop.is_running():
        future = asyncio.run_coroutine_threadsafe(mcp_manager.shutdown_all(), _mcp_loop)
        try:
            future.result(timeout=5)
        except Exception:
            pass


atexit.register(_on_system_exit)


def _run_sync(coro_func, *args, **kwargs):
    """同步运行异步函数（在调用时触发懒加载）"""
    loop = ensure_mcp_loop()
    mcp_manager.ensure_cleaner_started()
    future = asyncio.run_coroutine_threadsafe(coro_func(*args, **kwargs), loop)
    return future.result()
