"""事件与用户画像记忆（SPEC-049）。

事件参与 FTS + 向量检索；画像只做全量读取。
旧经验库/图谱/MEMORY.md 的读取路径不再从这里暴露。
"""

from __future__ import annotations

import threading
import time

from .search import format_event_results
from .search import search_events as _search_events
from .store import MemoryStore, get_store

_index_daemon_started = False


def init_memory():
    """启动轻量事件索引线程：把 events outbox 同步到 Chroma。"""
    global _index_daemon_started
    if _index_daemon_started:
        return True

    def _loop():
        try:
            from .purrmemo.core.storage.vector_engine import VectorEngine

            vector_engine = VectorEngine()
        except Exception as exc:
            print(f"[Memory] VectorEngine 不可用，事件向量暂不索引: {exc}")
            return

        from .purrmemo.core.index_worker import process_event_outbox

        while True:
            try:
                process_event_outbox(get_store(), vector_engine)
            except Exception as exc:
                print(f"[Memory] 事件索引失败: {exc}")
            time.sleep(5)

    threading.Thread(target=_loop, daemon=True).start()
    _index_daemon_started = True
    return True


def add_event(content: str, session_id: str | None = None) -> dict:
    record = get_store().add_event(content, session_id=session_id)
    if record.get("is_new"):
        init_memory()
    return record


def add_profile(content: str, session_id: str | None = None) -> dict:
    return get_store().add_profile(content, session_id=session_id)


def delete_record(record_id: str) -> dict | None:
    return get_store().delete_record(record_id)


def update_record(record_id: str, content: str) -> dict | None:
    return get_store().update_record(record_id, content)


def search_events(query: str = "", filters: dict | None = None) -> list[dict]:
    return _search_events(query, filters, store=get_store())


def search_memory(query: str = "", filters: dict | None = None) -> str:
    return format_event_results(search_events(query=query, filters=filters))


def list_profiles() -> list[dict]:
    return get_store().all_profiles()


def get_profiles_text() -> str:
    return get_store().profiles_text()


def get_recent_events(limit: int = 30) -> list[dict]:
    return get_store().list_events(limit=limit)


def get_recent_experiences(limit: int = 30) -> list[dict]:
    """历史接口名保留：现在返回用户画像。"""
    return get_store().list_profiles(limit=limit)


def get_memory_graph() -> dict:
    return {"nodes": [], "edges": []}


def delete_experience(record_id: str) -> dict | None:
    return delete_record(record_id)


__all__ = [
    "MemoryStore",
    "get_store",
    "init_memory",
    "add_event",
    "add_profile",
    "delete_record",
    "update_record",
    "search_events",
    "search_memory",
    "list_profiles",
    "get_profiles_text",
    "get_recent_events",
    "get_recent_experiences",
    "get_memory_graph",
    "delete_experience",
    "format_event_results",
]
