"""SPEC-059：事件检索的 mode 参数。"""

from __future__ import annotations

import pytest

from src.memory.search import search_events
from src.memory.store import MemoryStore


class _NoVector:
    def embed_query(self, text):
        return None

    def search_events_vector(self, query, top_k=200, query_embedding=None):
        return []

    def event_similarities(self, event_ids, query_embedding):
        return {}


class _FixedVector:
    def __init__(self, hits):
        self.hits = hits

    def embed_query(self, text):
        return [1.0]

    def search_events_vector(self, query, top_k=200, query_embedding=None):
        return list(self.hits)

    def event_similarities(self, event_ids, query_embedding):
        return {hit["id"]: hit["score"] for hit in self.hits}


def _hit(event: dict, score: float) -> dict:
    return {
        "id": event["event_id"],
        "data": {"event_id": event["event_id"], "timestamp": event["created_at"]},
        "score": score,
    }


def _ids(results):
    return [item["event_id"] for item in results]


@pytest.fixture()
def store(tmp_path):
    instance = MemoryStore(db_path=str(tmp_path / "memory.db"))
    yield instance
    instance.close()


def test_hybrid_default_matches_explicit_hybrid(store):
    apple = store.add_event("苹果派很好吃")
    store.add_event("香蕉也很甜")
    vector = _FixedVector([_hit(apple, 0.92)])

    default = search_events("苹果", {"top_k": 5}, store=store, vector_engine=vector)
    explicit = search_events(
        "苹果", {"top_k": 5, "mode": "hybrid"}, store=store, vector_engine=vector
    )

    assert [(item["event_id"], item["score"]) for item in default] == [
        (item["event_id"], item["score"]) for item in explicit
    ]


def test_unknown_mode_falls_back_to_hybrid(store):
    apple = store.add_event("苹果派很好吃")
    vector = _FixedVector([_hit(apple, 0.92)])

    expected = search_events("苹果", {"top_k": 5}, store=store, vector_engine=vector)
    actual = search_events(
        "苹果", {"top_k": 5, "mode": "no-such-mode"}, store=store, vector_engine=vector
    )

    assert _ids(actual) == _ids(expected)


def test_semantic_mode_ignores_fts_hits(store):
    store.add_event("苹果派很好吃")
    banana = store.add_event("香蕉也很甜")
    vector = _FixedVector([_hit(banana, 0.91)])

    results = search_events(
        "苹果", {"top_k": 5, "mode": "semantic"}, store=store, vector_engine=vector
    )

    assert _ids(results) == [banana["event_id"]]
    assert results[0]["score"] == 0.91


def test_semantic_mode_returns_empty_without_vector(store):
    store.add_event("苹果派很好吃")

    results = search_events(
        "苹果", {"top_k": 5, "mode": "semantic"}, store=store, vector_engine=_NoVector()
    )

    assert results == []


def test_bm25_mode_ignores_vector_scores(store):
    apple = store.add_event("苹果派很好吃")
    banana = store.add_event("香蕉也很甜")
    vector = _FixedVector([_hit(banana, 0.95)])

    results = search_events(
        "苹果", {"top_k": 5, "mode": "bm25"}, store=store, vector_engine=vector
    )

    assert _ids(results) == [apple["event_id"]]
    assert results[0]["score"] is None


def test_bm25_mode_ignores_min_score(store):
    apple = store.add_event("苹果派很好吃")

    results = search_events(
        "苹果",
        {"top_k": 5, "mode": "bm25", "min_score": 0.99},
        store=store,
        vector_engine=_NoVector(),
    )

    assert _ids(results) == [apple["event_id"]]


def test_regex_mode_matches_content_and_remark(store):
    failed = store.add_event("部署失败：端口被占用")
    by_remark = store.add_event("部署完成", remark="端口 8080")
    store.add_event("与检索无关的内容")

    results = search_events(
        "端口", {"top_k": 10, "mode": "regex"}, store=store, vector_engine=_NoVector()
    )

    assert set(_ids(results)) == {failed["event_id"], by_remark["event_id"]}
    assert all(item["score"] is None for item in results)


def test_regex_mode_returns_empty_for_invalid_pattern(store):
    store.add_event("部署失败：端口被占用")

    assert (
        search_events(
            "(", {"top_k": 5, "mode": "regex"}, store=store, vector_engine=_NoVector()
        )
        == []
    )


def test_regex_mode_returns_empty_for_long_pattern(store):
    store.add_event("部署失败：端口被占用")

    assert (
        search_events(
            "a" * 201,
            {"top_k": 5, "mode": "regex"},
            store=store,
            vector_engine=_NoVector(),
        )
        == []
    )


def test_date_mode_lists_events_on_that_day(store):
    old = store.add_event("旧事件", created_at="2026-01-01T10:00:00")
    new = store.add_event("新事件", created_at="2026-02-02T10:00:00")

    results = search_events(
        "2026-02-02", {"mode": "date"}, store=store, vector_engine=_NoVector()
    )

    assert _ids(results) == [new["event_id"]]
    assert old["event_id"] not in _ids(results)


def test_date_mode_returns_empty_for_invalid_date(store):
    store.add_event("某天的事件")

    assert (
        search_events(
            "2026-02-30", {"mode": "date"}, store=store, vector_engine=_NoVector()
        )
        == []
    )


def test_date_mode_can_limit_to_minute(store):
    early = store.add_event("上午事件", created_at="2026-02-02T09:00:00")
    late = store.add_event("下午事件", created_at="2026-02-02T15:00:00")

    results = search_events(
        "2026-02-02 12:00", {"mode": "date"}, store=store, vector_engine=_NoVector()
    )

    assert _ids(results) == [early["event_id"]]
    assert late["event_id"] not in _ids(results)


def test_date_mode_minute_boundary_is_inclusive(store):
    boundary = store.add_event("整点后事件", created_at="2026-02-02T12:00:30")

    results = search_events(
        "2026-02-02 12:00", {"mode": "date"}, store=store, vector_engine=_NoVector()
    )

    assert _ids(results) == [boundary["event_id"]]
