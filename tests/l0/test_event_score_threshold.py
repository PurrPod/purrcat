"""事件检索的默认拒识策略（e5 校准）。"""

from __future__ import annotations

from src.memory import search


class _FakeVectorEngine:
    def __init__(self, scores=None):
        self.scores = scores or {"high": 0.90, "mid": 0.82, "low": 0.55}

    def embed_query(self, query):
        return [1.0]

    def search_events_vector(self, query, top_k=200, query_embedding=None):
        return [
            {
                "id": event_id,
                "data": {"event_id": event_id, "content": event_id},
                "score": score,
            }
            for event_id, score in self.scores.items()
        ]

    def event_similarities(self, event_ids, query_embedding):
        return {}


class _FakeStore:
    def __init__(self, bm25_ids=None):
        self.bm25_ids = bm25_ids or []
        self.touched = []

    def search_fts(self, query, limit=200):
        return [
            {
                "event_id": event_id,
                "content": event_id,
                "created_at": "2026-01-01T00:00:00",
                "remark": "",
                "score": 10.0 - rank,
            }
            for rank, event_id in enumerate(self.bm25_ids)
        ]

    def get_event(self, event_id):
        return {
            "event_id": event_id,
            "content": event_id,
            "created_at": "2026-01-01T00:00:00",
            "remark": "",
        }

    def touch_events(self, event_ids):
        self.touched.extend(event_ids)
        return event_ids

    def list_events(self, limit=30, offset=0, start_time=None, end_time=None):
        return []


def _run(scores=None, bm25_ids=None, filters=None):
    return search.search_events(
        "查询",
        filters or {"top_k": 10},
        store=_FakeStore(bm25_ids),
        vector_engine=_FakeVectorEngine(scores),
    )


def test_default_keeps_secondary_matches_when_top1_passes_gate():
    """top1 达标时保留次级相关事件，保证多命中场景的召回。"""

    result = _run()

    assert [event["event_id"] for event in result] == ["high", "mid", "low"]


def test_default_rejects_whole_query_when_top1_below_gate():
    """top1 低于 0.80 视为无匹配对象，整次查询不返回事件。"""

    result = _run({"weak": 0.62, "weaker": 0.41})

    assert result == []


def test_explicit_min_score_still_overrides_default():
    result = _run(filters={"top_k": 10, "min_score": 0.5})

    assert len(result) == 3


def test_ranking_follows_weighted_rrf_not_vector_score():
    """向量首位与 BM25 首位不同时，最终顺序按加权 RRF 排列。"""

    result = _run({"high": 0.90, "mid": 0.85}, bm25_ids=["mid"])

    assert [event["event_id"] for event in result] == ["mid", "high"]


def test_output_score_stays_vector_cosine():
    """对外分数仍是向量余弦，不是 RRF 分数。"""

    result = _run({"high": 0.90, "mid": 0.85}, bm25_ids=["mid"])

    scores = {event["event_id"]: event["score"] for event in result}
    assert scores == {"mid": 0.85, "high": 0.90}


def test_gate_uses_best_vector_score_not_fused_first():
    """融合首位低于 0.80 时，只要候选中存在达标向量就不误拒。"""

    result = _run({"low": 0.79, "high": 0.90}, bm25_ids=["low"])

    assert [event["event_id"] for event in result] == ["low", "high"]
