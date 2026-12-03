"""持久 PTY 终端会话。

agent 的 `command_run` 与「文件管理」终端共用同一个 shell：
后端把命令行写入会话，前端通过 WebSocket 订阅同一会话的输出，
因此命令、输出和手动输入都出现在同一个终端里。

会话不依赖 WebSocket 存活：没有前端连接时输出仍写入历史缓冲，
前端连上后先回放历史，再接收实时输出。
"""

from __future__ import annotations

import atexit
import os
import signal
import subprocess
import sys
import threading
import time

from src.utils.config import AGENT_VM_DIR

DEFAULT_SESSION_ID = "main"
_HISTORY_LIMIT = 200_000

_sessions: dict[str, "TerminalSession"] = {}
_registry_lock = threading.Lock()

if sys.platform.startswith("win"):
    import winpty  # type: ignore
else:
    import fcntl
    import pty as _pty_module
    import select
    import struct
    import termios

_PS_PATH = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"


def _ensure_cwd() -> str:
    """确保终端工作目录存在，失败时回退用户主目录。"""
    try:
        os.makedirs(AGENT_VM_DIR, exist_ok=True)
        return AGENT_VM_DIR
    except Exception:
        return os.path.expanduser("~")


def _kill_pid_tree(pid: int) -> None:
    try:
        if sys.platform.startswith("win"):
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                timeout=5,
            )
        else:
            os.kill(pid, signal.SIGKILL)
    except Exception:
        pass


class TerminalSession:
    """一个常驻的 shell 会话，可被多个 WebSocket 订阅。"""

    def __init__(self, session_id: str, cols: int = 120, rows: int = 30):
        self.id = session_id
        self.cols = cols
        self.rows = rows
        self._lock = threading.Lock()
        self._subscribers: set = set()
        self._loop = None
        self._history = ""
        self._alive = True
        self._pid: int | None = None
        self._master_fd: int | None = None
        self._pty = None
        self._start()
        threading.Thread(
            target=self._read_loop,
            daemon=True,
            name=f"terminal-{session_id}",
        ).start()

    @property
    def alive(self) -> bool:
        return self._alive

    # ── 启动 ──────────────────────────────────────────────
    def _start(self) -> None:
        cwd = _ensure_cwd()
        if sys.platform.startswith("win"):
            self._pty = winpty.PTY(cols=self.cols, rows=self.rows)
            cmdline = f'"{_PS_PATH}" -NoLogo'
            self._pty.spawn(_PS_PATH, cmdline=cmdline, cwd=cwd)
            try:
                self._pid = self._pty.pid or None
            except Exception:
                self._pid = None
            return

        program = os.environ.get("SHELL", "/bin/bash")
        master_fd, slave_fd = _pty_module.openpty()
        pid = os.fork()
        if pid == 0:  # pragma: no cover - 子进程
            os.close(master_fd)
            os.setsid()
            _pty_module.setraw(slave_fd)
            fcntl.ioctl(slave_fd, termios.TIOCSCTTY, 0)
            os.dup2(slave_fd, 0)
            os.dup2(slave_fd, 1)
            os.dup2(slave_fd, 2)
            os.close(slave_fd)
            try:
                os.chdir(cwd)
                os.execvp(program, [program])
            except Exception:
                os._exit(127)
        os.close(slave_fd)
        self._master_fd = master_fd
        self._pid = pid

    # ── 读取与广播 ────────────────────────────────────────
    def _read_loop(self) -> None:
        if sys.platform.startswith("win"):
            self._read_loop_win()
        else:
            self._read_loop_unix()
        self._alive = False
        self._finish()

    def _read_loop_win(self) -> None:
        while self._alive:
            try:
                data = self._pty.read()
            except Exception:
                break
            if data:
                self._emit(data)
                continue
            try:
                if self._pty.iseof():
                    break
            except Exception:
                break
            time.sleep(0.01)

    def _read_loop_unix(self) -> None:
        fd = self._master_fd
        pid = self._pid
        while self._alive and fd is not None:
            try:
                ready, _, _ = select.select([fd], [], [], 0.05)
                if not ready:
                    if pid is not None and os.waitpid(pid, os.WNOHANG)[0] != 0:
                        break
                    continue
                data = os.read(fd, 4096)
                if not data:
                    break
                self._emit(data.decode("utf-8", errors="replace"))
            except Exception:
                break

    def _emit(self, text: str) -> None:
        with self._lock:
            self._history = (self._history + text)[-_HISTORY_LIMIT:]
            subscribers = list(self._subscribers)
        for queue in subscribers:
            self._post(queue, text)

    def _post(self, queue, text) -> None:
        loop = self._loop
        if loop is None:
            return
        try:
            loop.call_soon_threadsafe(queue.put_nowait, text)
        except Exception:
            pass

    def _finish(self) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
            self._subscribers.clear()
        for queue in subscribers:
            self._post(queue, None)
        if sys.platform.startswith("win"):
            try:
                self._pty.cancel_io()
            except Exception:
                pass
        elif self._master_fd is not None:
            try:
                os.close(self._master_fd)
            except Exception:
                pass
        if self._pid:
            _kill_pid_tree(self._pid)

    # ── 订阅 / 写入 ───────────────────────────────────────
    def attach(self, loop):
        """在事件循环线程调用；返回 (queue, 历史输出)。"""
        import asyncio

        queue = asyncio.Queue()
        with self._lock:
            self._loop = loop
            history = self._history
            self._subscribers.add(queue)
        return queue, history

    def detach(self, queue) -> None:
        with self._lock:
            self._subscribers.discard(queue)

    def write(self, text: str) -> None:
        if not self._alive:
            return
        try:
            if sys.platform.startswith("win"):
                self._pty.write(text)
            elif self._master_fd is not None:
                os.write(self._master_fd, text.encode("utf-8"))
        except Exception:
            pass

    def run(self, command: str) -> None:
        """把一条命令行写进 shell（由 shell 负责解析与执行）。"""
        newline = "\r\n" if sys.platform.startswith("win") else "\n"
        self.write(command.rstrip("\r\n") + newline)

    def resize(self, cols: int, rows: int) -> None:
        self.cols, self.rows = cols, rows
        try:
            if sys.platform.startswith("win"):
                self._pty.set_size(cols, rows)
            elif self._master_fd is not None:
                winsize = struct.pack("HHHH", rows, cols, 0, 0)
                fcntl.ioctl(self._master_fd, termios.TIOCSWINSZ, winsize)
        except Exception:
            pass

    def close(self) -> None:
        self._alive = False
        if self._pid:
            _kill_pid_tree(self._pid)
            self._pid = None


def get_session(session_id: str = DEFAULT_SESSION_ID) -> TerminalSession:
    """获取或创建会话；已退出的会话会重建。"""
    with _registry_lock:
        session = _sessions.get(session_id)
        if session is None or not session.alive:
            session = TerminalSession(session_id)
            _sessions[session_id] = session
        return session


def run_command(command: str, session_id: str = DEFAULT_SESSION_ID) -> bool:
    """把命令行交给持久终端执行；失败只记日志，不向上抛。"""
    if not command.strip():
        return False
    try:
        get_session(session_id).run(command)
        return True
    except Exception as e:
        print(f"[Warn][Terminal] Session '{session_id}' command failed: {e}")
        return False


def close_all() -> None:
    with _registry_lock:
        sessions = list(_sessions.values())
        _sessions.clear()
    for session in sessions:
        try:
            session.close()
        except Exception:
            pass


atexit.register(close_all)
