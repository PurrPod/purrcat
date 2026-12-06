"""Agent Loop 配置文件的读写工具。

所有 Agent Loop 配置存放于 ~/.purrcat/paradigms/ 下，一个文件一个 loop：
  - default.yaml 为默认 Agent Loop；
  - 其它文件为可切换编辑的备选 loop。
首次访问时若无 default.yaml，用 src/utils/initial.py 里的默认模板就地生成一份再读取。
"""

import os
import re

import yaml

from src.utils.config import PARADIGMS_DIR

DEFAULT_FILE_NAME = "default.yaml"
DEFAULT_FILE_BASE = "default"  # 前端展示/路由用的 base 名
LEGACY_DEFAULT_FILE_NAME = "PARADIGM.yaml"  # 旧默认文件名，仅用于一次性迁移

# 顶层 enable 取值；缺省按 main（聊天范式）处理
MODE_MAIN = "main"
MODE_WORKER = "worker"
BUILTIN_WORKER_NAME = "default_worker"
# 内置 Worker 模板：目标名（paradigms/<name>.yaml）→ 随包模板文件名
BUILTIN_WORKERS = (
    (BUILTIN_WORKER_NAME, "DEFAULT_WORKER.yaml"),
    ("visual_worker", "VISUAL_WORKER.yaml"),
)

# 仅限制危险字符，允许中文等普通文件名
_INVALID_NAME = re.compile(r"[/\\:\x00-\x1f]")


def _worker_template_path(filename: str = "DEFAULT_WORKER.yaml") -> str:
    """内置 worker 模板与 default.yaml 同目录，随包分发。"""
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "agent",
        "system_rules",
        filename,
    )


def normalize_enable(raw) -> list:
    """把 enable 归一成去重后的列表；缺省或非法值一律回落 [main]。"""
    if isinstance(raw, str):
        values = [raw]
    elif isinstance(raw, (list, tuple, set)):
        values = list(raw)
    else:
        values = []
    modes = []
    for value in values:
        mode = str(value or "").strip()
        if mode in (MODE_MAIN, MODE_WORKER) and mode not in modes:
            modes.append(mode)
    return modes or [MODE_MAIN]


def paradigm_enable(data: dict) -> list:
    return normalize_enable((data or {}).get("enable"))


def paradigm_is_worker(data: dict) -> bool:
    return MODE_WORKER in paradigm_enable(data)


def assert_chat_paradigm(name) -> None:
    """聊天入口校验：worker 范式不允许被会话选中/切换。"""
    if not name:
        return
    try:
        data = load_paradigm(str(name))
    except (OSError, ValueError):
        return
    if paradigm_is_worker(data):
        raise ValueError(
            f"AgentLoop '{name}' 是后台 Worker（enable: worker），不能作为聊天范式使用"
        )


def builtin_worker_text(filename: str = "DEFAULT_WORKER.yaml") -> str:
    """读取内置 worker 的 YAML 模板文本。"""
    with open(_worker_template_path(filename), "r", encoding="utf-8") as f:
        return f.read()


def ensure_builtin_worker_paradigms() -> list[str]:
    """确保内置 worker 与随包模板一致，返回其路径。

    内置 worker 由系统维护：启动时内容不一致直接覆盖，避免旧模板长期驻留。
    需要自定义 worker 请改用其它文件名。
    """
    os.makedirs(PARADIGMS_DIR, exist_ok=True)
    paths = []
    for name, filename in BUILTIN_WORKERS:
        target = os.path.join(PARADIGMS_DIR, f"{name}.yaml")
        content = builtin_worker_text(filename)
        existing = None
        if os.path.exists(target):
            with open(target, "r", encoding="utf-8") as f:
                existing = f.read()
        if existing != content:
            with open(target, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"[Info][Init] Builtin worker paradigm synced: {target}")
        paths.append(target)
    return paths


def ensure_builtin_worker_paradigm() -> str:
    """兼容入口：确保全部内置 worker 已播种，返回 default_worker 路径。"""
    return ensure_builtin_worker_paradigms()[0]


def reset_default_paradigm() -> str:
    """把默认 default.yaml 覆盖为随包模板，返回路径（用户其它 loop 不受影响）。"""
    os.makedirs(PARADIGMS_DIR, exist_ok=True)
    target = os.path.join(PARADIGMS_DIR, DEFAULT_FILE_NAME)
    # 模板定义在 initial.py（懒加载，避免 import 环）
    from src.utils.initial import DEFAULT_PARADIGM_YAML

    with open(target, "w", encoding="utf-8") as f:
        f.write(DEFAULT_PARADIGM_YAML)
    return target


def ensure_default_paradigm() -> str:
    """确保 paradigms 目录与默认 default.yaml 与随包模板一致，返回其路径。

    default.yaml 由系统维护，不再允许用户定制：启动时内容不一致直接覆盖。
    """
    target = os.path.join(PARADIGMS_DIR, DEFAULT_FILE_NAME)
    legacy = os.path.join(PARADIGMS_DIR, LEGACY_DEFAULT_FILE_NAME)
    # 旧版本把默认范式写成 PARADIGM.yaml；先迁移到新文件名再统一覆盖
    if os.path.exists(legacy):
        if not os.path.exists(target):
            os.replace(legacy, target)
        else:
            # 新默认文件已存在时，旧文件只是迁移残留：清掉，避免它以独立 loop
            # 出现在列表里又因 "paradigm" 名称受保护而无法删除
            try:
                os.remove(legacy)
            except OSError:
                pass

    from src.utils.initial import DEFAULT_PARADIGM_YAML

    current = None
    if os.path.exists(target):
        try:
            with open(target, "r", encoding="utf-8") as f:
                current = f.read()
        except OSError:
            current = None
    if current != DEFAULT_PARADIGM_YAML:
        return reset_default_paradigm()
    return target


PIN_FILE_NAME = ".pinned"


def get_pinned_paradigm() -> str:
    """读取新建会话优先使用的 AgentLoop；文件缺失或目标已删除时返回空串。"""
    path = os.path.join(PARADIGMS_DIR, PIN_FILE_NAME)
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read().strip()
    except OSError:
        return ""
    if not raw:
        return ""
    try:
        base = _safe_name(raw)
    except ValueError:
        return ""
    if not os.path.exists(os.path.join(PARADIGMS_DIR, f"{base}.yaml")):
        return ""
    return base


def set_pinned_paradigm(name: str | None) -> str:
    """设置新建会话优先使用的 AgentLoop；空值或默认范式表示取消固定。"""
    os.makedirs(PARADIGMS_DIR, exist_ok=True)
    path = os.path.join(PARADIGMS_DIR, PIN_FILE_NAME)
    base = ""
    if name and str(name).strip():
        base = _safe_name(str(name).strip())
        if base.lower() in (DEFAULT_FILE_BASE, "paradigm"):
            base = ""
        elif not os.path.exists(os.path.join(PARADIGMS_DIR, f"{base}.yaml")):
            raise ValueError(f"paradigm 不存在: {base}")
    if base:
        with open(path, "w", encoding="utf-8") as f:
            f.write(base)
    elif os.path.exists(path):
        os.remove(path)
    return base


def resolve_paradigm_path(name=None) -> str:
    """把范式名（不带 .yaml）解析为绝对路径；name 为空或缺文件时回落到默认 default.yaml。"""
    if name:
        try:
            base = _safe_name(name)
        except ValueError:
            base = DEFAULT_FILE_BASE
        target = os.path.join(PARADIGMS_DIR, f"{base}.yaml")
        if os.path.exists(target):
            return target
    return ensure_default_paradigm()


def _safe_name(name: str) -> str:
    name = (name or "").strip().removesuffix(".yaml").removesuffix(".yml")
    if not name:
        raise ValueError("paradigm 名称不能为空")
    if name in {".", ".."} or name.startswith("."):
        raise ValueError("paradigm 名称不合法")
    if _INVALID_NAME.search(name) or len(name) > 60:
        raise ValueError("paradigm 名称包含不支持的字符")
    return name


safe_name = _safe_name  # 对外公开的别名，避免 API 层触碰私有函数


def _path_of(name: str) -> str:
    base = _safe_name(name)
    # 旧会话可能仍绑定 "PARADIGM"；统一落回新的默认文件
    if base.lower() == "paradigm":
        base = DEFAULT_FILE_BASE
    return os.path.join(PARADIGMS_DIR, f"{base}.yaml")


def _is_chat_paradigm(base: str) -> bool:
    """enable 含 main 的 YAML 才进入聊天范式列表；解析失败时保守放行。"""
    try:
        data = load_paradigm(base)
    except (OSError, ValueError):
        return True
    return MODE_MAIN in paradigm_enable(data)


def list_paradigms(include_workers: bool = False) -> list:
    """返回 {name, is_default, description} 列表，默认文件排在首位。

    description 取 YAML 顶层字段，供列表卡片展示用途；读不到时为空串。
    `include_workers=False` 时只列出 enable 含 main 的 YAML，
    `enable: worker` 的 agentloop 不出现在聊天范式选择里。
    """
    ensure_default_paradigm()
    pinned = get_pinned_paradigm()
    files = []
    for f in sorted(os.listdir(PARADIGMS_DIR)):
        if not f.endswith(".yaml"):
            continue
        base = f[: -len(".yaml")]
        if not include_workers and not _is_chat_paradigm(base):
            continue
        try:
            description = str(
                (load_paradigm(base) or {}).get("description") or ""
            ).strip()
        except (OSError, ValueError):
            description = ""
        item = {
            "name": base,
            "is_default": base == DEFAULT_FILE_BASE,
            "pinned": base == pinned,
            "description": description,
        }
        if item["is_default"]:
            files.insert(0, item)
        else:
            files.append(item)
    if not files:
        ensure_default_paradigm()
        files = [{"name": DEFAULT_FILE_BASE, "is_default": True, "description": ""}]
    return files


def load_paradigm(name: str) -> dict:
    """读取并解析指定 paradigm，返回完整 dict（含顶层元信息与 hooks）。"""
    path = _path_of(name)
    if not os.path.exists(path):
        raise FileNotFoundError(name)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"YAML 解析失败: {e}") from e
    return data if isinstance(data, dict) else {}


def save_paradigm(name: str, data: dict) -> str:
    """整体写回 paradigm 文件（保留键顺序）。返回写回后的路径。"""
    if _safe_name(name).lower() in (DEFAULT_FILE_BASE, "paradigm"):
        raise ValueError("默认 default.yaml 由系统维护，不支持修改")
    path = _path_of(name)
    os.makedirs(PARADIGMS_DIR, exist_ok=True)
    try:
        with open(path, "w", encoding="utf-8") as f:
            yaml.safe_dump(
                data if isinstance(data, dict) else {},
                f,
                allow_unicode=True,
                sort_keys=False,
                default_flow_style=False,
            )
    except yaml.YAMLError as e:
        raise ValueError(f"YAML 序列化失败: {e}") from e
    return path


def delete_paradigm(name: str) -> None:
    base = _safe_name(name)
    if base.lower() in (DEFAULT_FILE_BASE, "paradigm"):
        raise ValueError("默认 default.yaml 不允许删除")
    path = _path_of(base)
    if os.path.exists(path):
        os.remove(path)
