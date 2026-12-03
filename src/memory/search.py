"""事件检索：FTS + 向量融合，画像不参与（SPEC-049 / SPEC-059）。"""

from __future__ import annotations

import re
from datetime import datetime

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

RETRIEVAL_MODES = ("hybrid", "semantic", "bm25", "regex", "date")
DEFAULT_MODE = "hybrid"
# 正则检索只扫描最近的事件，避免全表回溯
REGEX_SCAN_LIMIT = 1000
REGEX_PATTERN_MAX_LEN = 200


def normalize_mode(raw) -> str:
    """未知或空值回退默认混合检索。"""
    mode = str(raw or "").strip().lower()
    return mode if mode in RETRIEVAL_MODES else DEFAULT_MODE


def _compile_pattern(raw: str):
    """编译用户正则；超长或非法时返回 ``None``，不抛异常。"""
    if not raw or len(raw) > REGEX_PATTERN_MAX_LEN:
        return None
    try:
        return re.compile(raw, re.IGNORECASE)
    except re.error:
        return None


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
        print(f"[Warn][Memory] VectorEngine unavailable, falling back to FTS: {exc}")
        return None


def _fts_records(hits: list[dict], store: MemoryStore, top_k: int) -> list[dict]:
    records = []
    for hit in hits[:top_k]:
        record = store.get_event(hit["event_id"])
        if record:
            records.append({**record, "score": None})
    return records


def _semantic_records(
    filters: dict,
    store: MemoryStore,
    query_embedding,
    vector_results: list[dict],
    top_k: int,
) -> list[dict]:
    """纯向量召回：没有向量能力时返回空，不静默回退 FTS。"""
    if not query_embedding:
        return []

    records = []
    for item in sorted(
        vector_results, key=lambda hit: hit.get("score", 0.0), reverse=True
    ):
        record = store.get_event(item["id"])
        if record:
            records.append({**record, "score": item.get("score")})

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
        records = [
            item for item in records if (item["score"] or 0.0) >= MIN_VECTOR_SCORE
        ]
        scores = [item["score"] for item in records if item["score"] is not None]
        if scores and max(scores) < MIN_EVENT_VECTOR_SCORE:
            records = []

    final = records[:top_k]
    store.touch_events([item["event_id"] for item in final])
    return final


def _regex_records(pattern_text: str, store: MemoryStore, top_k: int) -> list[dict]:
    """正则过滤：扫描最近事件，匹配正文或备注；非法模式返回空。"""
    pattern = _compile_pattern(pattern_text)
    if pattern is None:
        return []

    records = []
    for record in store.list_events(limit=REGEX_SCAN_LIMIT):
        if pattern.search(record.get("content") or "") or pattern.search(
            record.get("remark") or ""
        ):
            records.append({**record, "score": None})
            if len(records) >= top_k:
                break

    store.touch_events([item["event_id"] for item in records])
    return records


def _date_range_for(raw_date):
    """解析 ``YYYY-MM-DD`` 或 ``YYYY-MM-DD HH:MM``；后者截止到该分钟末。"""
    text = str(raw_date or "").strip().replace("T", " ")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            return date_range_for(text)
        except (TypeError, ValueError):
            return None

    try:
        parsed = datetime.strptime(text, "%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return None

    day = parsed.strftime("%Y-%m-%d")
    minute_end = parsed.strftime("%Y-%m-%dT%H:%M:59.999999")
    return f"{day}T00:00:00", minute_end


def _date_records(raw_date: str, store: MemoryStore, top_k: int) -> list[dict]:
    """取指定日期（可精确到分钟）的事件；非法日期返回空。"""
    date_range = _date_range_for(raw_date)
    if date_range is None:
        return []
    start_time, end_time = date_range

    records = store.list_events(limit=top_k, start_time=start_time, end_time=end_time)
    store.touch_events([item["event_id"] for item in records])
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
    mode = normalize_mode(filters.get("mode"))

    if mode == "date":
        return _date_records(query, store, top_k)

    if not query:
        return store.list_events(limit=top_k)

    if mode == "regex":
        return _regex_records(query, store, top_k)
    if mode == "bm25":
        hits = store.search_fts(query, limit=CANDIDATE_LIMIT)
        records = _fts_records(hits, store, top_k)
        store.touch_events([item["event_id"] for item in records])
        return records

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
            print(
                f"[Warn][Memory] Event vector search failed, falling back to FTS: {exc}"
            )
            vector_results = []

    if mode == "semantic":
        return _semantic_records(
            filters,
            store,
            query_embedding,
            vector_results,
            top_k,
        )

    bm25_hits = store.search_fts(query, limit=CANDIDATE_LIMIT)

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
