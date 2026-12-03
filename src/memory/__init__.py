"""事件与用户画像记忆（SPEC-049）。

事件参与 FTS + 向量检索；画像只做全量读取。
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
            print(
                f"[Warn][Memory] VectorEngine unavailable, event indexing paused: {exc}"
            )
            return

        from .purrmemo.core.index_worker import process_event_outbox

        while True:
            try:
                process_event_outbox(get_store(), vector_engine)
            except Exception as exc:
                print(f"[Warn][Memory] Event indexing failed: {exc}")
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


def get_recent_events(limit: int = 30) -> list[dict]:
    return get_store().list_events(limit=limit)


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
    "get_recent_events",
    "format_event_results",
]
