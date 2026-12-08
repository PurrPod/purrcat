"""插件后端子进程运行时的纯辅助：进程定位、依赖指纹与就绪判定。

不做进程启动，便于用 tmp_path 直接单测。
"""

from __future__ import annotations

import hashlib
import os
import shutil
from dataclasses import dataclass

from src.utils._fs import read_json

# 旧插件约定：插件目录下的 server/server.js 视为 Node 后端
LEGACY_BACKEND_REL = os.path.join("server", "server.js")

# 继承父进程环境时剥离的 venv 变量，避免 uv/pyenv 干扰子进程解释器定位
_VENV_ENV_PREFIXES = (
    "PYTHONHOME",
    "PYTHONPATH",
    "PYTHONSTARTUP",
    "PYTHONUSERBASE",
    "VIRTUAL_ENV",
)


class PluginProcessError(Exception):
    """插件进程层错误（找不到解释器/启动失败/超时/未就绪等）。"""


@dataclass(frozen=True)
class BackendSpec:
    """后端启动规格：已解析好的工作目录与 argv。"""

    cwd: str
    argv: tuple[str, ...]
    legacy_npm: bool = False
    startup_timeout: float = 15.0


def strip_venv_env(env: dict) -> dict:
    """复制环境变量并去掉 venv 相关项。"""
    return {k: v for k, v in env.items() if not k.startswith(_VENV_ENV_PREFIXES)}


def _looks_like_path(command: str) -> bool:
    return (
        command.startswith(".")
        or os.path.isabs(command)
        or "/" in command
        or "\\" in command
    )


def _within(base: str, target: str) -> bool:
    """target 是否落在 base 目录内（大小写不敏感，兼容 Windows）。"""
    try:
        norm_base = os.path.normcase(base)
        return os.path.commonpath([norm_base, os.path.normcase(target)]) == norm_base
    except ValueError:  # 不同盘符
        return False


def normalize_backend_declaration(backend) -> dict | None:
    """把 plugin.json 的 backend 归一化为 {command, args, cwd}。

    未声明 command（例如旧写法 ``{"kind": "npm"}``）或 args 非数组时返回 None，
    由调用方回退到 server/server.js 的旧约定。
    """
    if not isinstance(backend, dict):
        return None
    command = backend.get("command")
    if not isinstance(command, str) or not command.strip():
        return None
    raw_args = backend.get("args")
    if raw_args is None:
        args: list[str] = []
    elif isinstance(raw_args, list) and all(
        isinstance(a, (str, int, float)) for a in raw_args
    ):
        args = [str(a) for a in raw_args]
    else:
        return None
    raw_cwd = backend.get("cwd")
    cwd = raw_cwd.strip() if isinstance(raw_cwd, str) else ""
    raw_timeout = backend.get("startup_timeout")
    timeout = 15.0
    if isinstance(raw_timeout, (int, float)) and not isinstance(raw_timeout, bool):
        timeout = max(5.0, min(float(raw_timeout), 600.0))
    return {
        "command": command.strip(),
        "args": args,
        "cwd": cwd,
        "startup_timeout": timeout,
    }


def resolve_backend_command(command: str, plugin_dir: str) -> str:
    """解析可执行命令：路径写法定位文件，普通名字走 PATH。"""
    if _looks_like_path(command):
        expanded = os.path.expanduser(command)
        if os.path.isabs(expanded):
            target = os.path.normpath(expanded)
        else:
            base = os.path.realpath(plugin_dir)
            target = os.path.realpath(os.path.join(base, expanded))
            if not _within(base, target):
                raise PluginProcessError(f"插件后端 command 越出插件目录: {command}")
        if not os.path.isfile(target):
            raise PluginProcessError(f"插件后端 command 不存在: {command}")
        return target
    found = shutil.which(command)
    if not found:
        raise PluginProcessError(f"未找到插件后端 command: {command}")
    return found


def _resolve_backend_cwd(plugin_dir: str, rel: str) -> str:
    base = os.path.realpath(plugin_dir)
    target = os.path.realpath(os.path.join(base, rel))
    if not _within(base, target):
        raise PluginProcessError(f"插件后端 cwd 越出插件目录: {rel}")
    if not os.path.isdir(target):
        raise PluginProcessError(f"插件后端 cwd 不存在: {rel}")
    return target


def build_spawn_argv(command: str, args, *, platform: str | None = None) -> list[str]:
    """构建子进程 argv；Windows 下 .cmd/.bat 必须经 cmd.exe 运行。"""
    plat = platform or os.name
    argv = [command, *[str(a) for a in (args or [])]]
    if plat == "nt" and command.lower().endswith((".cmd", ".bat")):
        comspec = os.environ.get("COMSPEC") or "cmd.exe"
        return [comspec, "/c", *argv]
    return argv


def locate_plugin_backend(plugin_dir: str) -> BackendSpec:
    """根据 plugin.json 的 backend 声明定位启动方式；未声明时回退旧约定。"""
    plugin_dir = os.path.realpath(plugin_dir)
    descriptor = read_json(os.path.join(plugin_dir, "plugin.json"))
    backend = descriptor.get("backend") if isinstance(descriptor, dict) else None
    declaration = normalize_backend_declaration(backend)
    if declaration is not None:
        command = resolve_backend_command(declaration["command"], plugin_dir)
        cwd = (
            _resolve_backend_cwd(plugin_dir, declaration["cwd"])
            if declaration["cwd"]
            else plugin_dir
        )
        return BackendSpec(
            cwd=cwd,
            argv=tuple(build_spawn_argv(command, declaration["args"])),
            startup_timeout=declaration["startup_timeout"],
        )

    legacy_entry = os.path.join(plugin_dir, LEGACY_BACKEND_REL)
    if os.path.isfile(legacy_entry):
        node = resolve_backend_command("node", plugin_dir)
        return BackendSpec(cwd=plugin_dir, argv=(node, legacy_entry), legacy_npm=True)

    raise PluginProcessError(
        f"插件 {os.path.basename(plugin_dir)} 无后端"
        "（plugin.json 未声明 backend.command，且缺少 server/server.js）"
    )


def hash_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def deps_fingerprint(server_dir: str) -> str:
    """package.json 与 lockfile 的内容指纹；任一变化即视为需要重装。"""
    parts = []
    for name in ("package.json", "package-lock.json", "npm-shrinkwrap.json"):
        path = os.path.join(server_dir, name)
        if os.path.isfile(path):
            parts.append(f"{name}:{hash_file(path)}")
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def has_runtime_deps(server_dir: str) -> bool:
    """package.json 是否声明了运行时依赖（devDependencies 已在安装时排除）。"""
    data = read_json(os.path.join(server_dir, "package.json"))
    deps = data.get("dependencies") if isinstance(data, dict) else None
    return bool(isinstance(deps, dict) and deps)


def deps_ready(server_dir: str, fingerprint: str, state: dict) -> bool:
    if state.get("fingerprint") != fingerprint:
        return False
    if os.path.isdir(os.path.join(server_dir, "node_modules")):
        return True
    # 没有依赖时 npm 不会生成 node_modules，指纹一致即视为就绪。
    return not has_runtime_deps(server_dir)
