"""KernelUpgrade 各 action 模块共享的常量与工具函数"""

# action × type 全矩阵：create/upgrade 建沙盒，merge/test 由本工具代发 Request
# （Agent 不再直接向 Request 传 test/merge）。
ACTIONS = ("create", "upgrade", "merge", "test")
TYPES = ("skill", "sensor", "graph", "agentloop", "ui-plugin")

# 合并请求类型映射（ui-plugin 无合并概念：直接写盘即生效）
MERGE_REQUEST_TYPES = {
    "skill": "skill_merge",
    "sensor": "sensor_merge",
    "agentloop": "agentloop_merge",
    "graph": "graph_merge",
}


def data_root() -> str:
    from src.utils.config import DATA_ROOT

    return DATA_ROOT


def parse_workplace_target(
    target: str, *, strip: bool = False
) -> tuple[str, str] | None:
    """解析 `uuid/名字`；strip=True 时逐段去空白，兼容手写空格。"""
    parts = [p.strip() for p in target.split("/")] if strip else target.split("/")
    if len(parts) != 2 or not all(parts):
        return None
    return parts[0], parts[1]
