"""事件检索：FTS + 向量融合，画像不参与（SPEC-049）。"""

from __future__ import annotations

from .purrmemo.core.filters import date_range_for
from .purrmemo.core.schema import (
    CANDIDATE_LIMIT,
    EVENT_RRF_K,
    EVENT_RRF_VECTOR_WEIGHT,
    MIN_EVENT_VECTOR_SCORE,
    MIN_VECTOR_SCORE,
)
from .purrmemo.core.scoring import reciprocal_rank_fusion
from .store import MemoryStore, get_store


def format_event_results(events: list[dict] | None) -> str:
    """把事件结果格式化为带 id 与时间的 Markdown。"""
    if not events:
        return "未检索到相关事件。"

    lines = ["## 历史事件"]
    for event in events:
        score = event.get("score")
        prefix = f"[{score:.2f}] " if isinstance(score, (int, float)) else ""
        lines.append(
            f"- {prefix}[{event['event_id']}] [{event['created_at']}] {event['content']}"
        )
    return "\n".join(lines)


def _get_vector_engine():
    try:
        from .purrmemo.core.storage.vector_engine import VectorEngine

        return VectorEngine()
    except Exception as exc:
        print(f"[MemorySearch] VectorEngine 不可用，退回 FTS: {exc}")
        return None


def _fts_records(hits: list[dict], store: MemoryStore, top_k: int) -> list[dict]:
    records = []
    for hit in hits[:top_k]:
        record = store.get_event(hit["event_id"])
        if record:
            records.append({**record, "score": None})
    return records


def search_events(
    query: str = "",
    filters: dict | None = None,
    *,
    store: MemoryStore | None = None,
    vector_engine=None,
) -> list[dict]:
    """只检索事件；无 query 时返回最近事件。"""
    store = store or get_store()
    filters = filters or {}
    top_k = int(filters.get("top_k", 5))

    start_time = end_time = None
    raw_date = filters.get("date")
    if raw_date:
        start_time, end_time = date_range_for(raw_date)

    if not query:
        return store.list_events(limit=top_k, start_time=start_time, end_time=end_time)

    bm25_hits = store.search_fts(query, start_time, end_time, limit=CANDIDATE_LIMIT)

    if vector_engine is None:
        vector_engine = _get_vector_engine()

    query_embedding = None
    vector_results: list[dict] = []
    if vector_engine is not None:
        try:
            query_embedding = vector_engine.embed_query(query)
            if query_embedding:
                vector_results = vector_engine.search_events_vector(
                    query, top_k=CANDIDATE_LIMIT, query_embedding=query_embedding
                )
        except Exception as exc:
            print(f"[MemorySearch] 事件向量检索失败，退回 FTS: {exc}")
            vector_results = []

    if not query_embedding:
        records = _fts_records(bm25_hits, store, top_k)
        store.touch_events([item["event_id"] for item in records])
        return records

    bm25_items = [
        {"id": hit["event_id"], "data": hit, "score": hit["score"]} for hit in bm25_hits
    ]
    bm25_ids = {item["id"] for item in bm25_items}
    fused = reciprocal_rank_fusion(
        vector_results,
        bm25_items,
        k=EVENT_RRF_K,
        top_k=CANDIDATE_LIMIT,
        vector_weight=EVENT_RRF_VECTOR_WEIGHT,
    )

    vector_scores = {item["id"]: item["score"] for item in vector_results}
    missing_ids = [item["id"] for item in fused if item["id"] not in vector_scores]
    if missing_ids:
        try:
            vector_scores.update(
                vector_engine.event_similarities(missing_ids, query_embedding)
            )
        except Exception:
            pass

    records = []
    for item in fused:
        record = store.get_event(item["id"])
        if not record:
            continue
        if (
            start_time
            and end_time
            and not (start_time <= record["created_at"] <= end_time)
        ):
            continue
        score = vector_scores.get(item["id"])
        if score is None or item["id"] in bm25_ids:
            # FTS 命中优先：向量尚未索引或分数偏低时也保留，避免关键词明确命中被拒
            records.append({**record, "score": score})
            continue
        if score < MIN_VECTOR_SCORE:
            continue
        records.append({**record, "score": score})

    if "min_score" in filters:
        try:
            threshold = float(filters["min_score"])
        except (TypeError, ValueError):
            threshold = MIN_EVENT_VECTOR_SCORE
        records = [
            item
            for item in records
            if item["score"] is not None and item["score"] >= threshold
        ]
    else:
        scores = [item["score"] for item in records if item["score"] is not None]
        if scores and max(scores) < MIN_EVENT_VECTOR_SCORE:
            # 全局向量分数偏低时只清理向量独有结果，FTS 命中仍然保留
            records = [
                item
                for item in records
                if item["score"] is None or item["event_id"] in bm25_ids
            ]

    final = records[:top_k]
    store.touch_events([item["event_id"] for item in final])
    return final
