"""按当前嵌入模型全量重建事件向量库。

事实源是 ``memory.db`` 的 events 表；这里只清空并重写 Chroma 的 events
collection。用于嵌入模型更换后（旧向量的维度或语义空间已不兼容）的一次性重建。
"""

from __future__ import annotations

import time

from src.utils.embedding_manifest import MODEL_NAME, MODEL_TAG


def rebuild_vector_index(vector_engine=None, store=None, log=None) -> dict:
    """重建事件向量，并写入模型版本标记。"""
    from .purrmemo.core.storage.vector_engine import VectorEngine
    from .store import get_store

    log = log or print
    started = time.perf_counter()

    vector_engine = vector_engine or VectorEngine()
    store = store or get_store()

    # 先加载编码器：模型缺失时直接失败，不破坏现有向量
    vector_engine.embedding_model

    events = [
        {
            "id": item["event_id"],
            "content": item["content"],
            "timestamp": item.get("created_at"),
        }
        for item in store.list_events_for_index()
        if item.get("event_id") and item.get("content")
    ]
    log(f"待重建：事件 {len(events)}（{MODEL_NAME}）")

    vector_engine.reset_collections()
    counts = {"events": vector_engine.rebuild_event_vectors(events)}
    marked = vector_engine.mark_index_model()

    elapsed = round(time.perf_counter() - started, 2)
    log(f"重建完成：{counts}，用时 {elapsed}s")
    return {
        "model": MODEL_TAG,
        "counts": counts,
        "marked_collections": marked,
        "elapsed_seconds": elapsed,
    }
