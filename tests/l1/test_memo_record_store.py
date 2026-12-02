"""SPEC-049：events / profiles 存储与事件检索。"""

from __future__ import annotations

import pytest

from src.memory.search import search_events
from src.memory.store import MemoryStore


class _NoVector:
    """无向量能力的替身：只验证 FTS 与 SQLite 回表。"""

    def embed_query(self, text):
        return None

    def search_events_vector(self, query, top_k=200, query_embedding=None):
        return []

    def event_similarities(self, event_ids, query_embedding):
        return {}


class _EmptyVector:
    """有编码能力但向量库为空：FTS 命中不应被丢弃。"""

    def embed_query(self, text):
        return [1.0]

    def search_events_vector(self, query, top_k=200, query_embedding=None):
        return []

    def event_similarities(self, event_ids, query_embedding):
        return {}


class _LowScoreVector:
    """向量仍有结果但分数很低：强 FTS 命中不应因此被丢弃。"""

    def __init__(self, event_id: str, score: float = 0.05):
        self.event_id = event_id
        self.score = score

    def embed_query(self, text):
        return [1.0]

    def search_events_vector(self, query, top_k=200, query_embedding=None):
        return [
            {
                "id": self.event_id,
                "data": {"event_id": self.event_id},
                "score": self.score,
            }
        ]

    def event_similarities(self, event_ids, query_embedding):
        return {self.event_id: self.score}


@pytest.fixture()
def store(tmp_path):
    instance = MemoryStore(db_path=str(tmp_path / "memory.db"))
    yield instance
    instance.close()


def test_add_event_generates_system_fields(store):
    record = store.add_event("今天完成了登录接口", session_id="abc123")

    assert record["is_new"] is True
    assert record["event_id"].startswith("evt_")
    assert record["content_hash"]
    assert record["remark"] == "来源于 session_abc123"
    assert record["created_at"]
    assert store.get_event(record["event_id"])["content"] == "今天完成了登录接口"


def test_add_profile_generates_system_fields_without_retrieval_channels(store):
    record = store.add_profile("用户偏好使用 PowerShell", session_id="s1")

    assert record["is_new"] is True
    assert record["profile_id"].startswith("prf_")
    assert store.get_profile(record["profile_id"])["remark"] == "来源于 session_s1"
    assert store.search_fts("PowerShell") == []


def test_duplicate_content_is_skipped_and_keeps_original_remark(store):
    first = store.add_event("重复内容", session_id="s1")
    second = store.add_event("重复内容", session_id="s2")

    assert second["is_new"] is False
    assert second["event_id"] == first["event_id"]
    assert store.get_event(first["event_id"])["remark"] == "来源于 session_s1"
    assert store.count_events() == 1


def test_event_writes_fts_and_outbox(store):
    record = store.add_event("路径包含空格导致启动失败", session_id="s1")

    hits = store.search_fts("路径 启动失败")
    assert [hit["event_id"] for hit in hits] == [record["event_id"]]

    row = store.conn.execute(
        "SELECT op FROM index_outbox WHERE memory_id = ?", (record["event_id"],)
    ).fetchone()
    assert row["op"] == "upsert"


def test_delete_record_removes_event_and_queues_vector_delete(store):
    record = store.add_event("待删除事件")

    deleted = store.delete_record(record["event_id"])

    assert deleted["event_id"] == record["event_id"]
    assert store.get_event(record["event_id"]) is None
    row = store.conn.execute(
        "SELECT op FROM index_outbox WHERE memory_id = ?", (record["event_id"],)
    ).fetchone()
    assert row["op"] == "delete"


def test_delete_record_removes_profile(store):
    record = store.add_profile("待删除画像")

    assert (
        store.delete_record(record["profile_id"])["profile_id"] == record["profile_id"]
    )
    assert store.get_profile(record["profile_id"]) is None
    assert store.delete_record("prf_missing") is None


def test_profiles_text_is_full_content_ordered_by_created_at(store):
    store.add_profile("第一条画像", created_at="2026-01-01T08:00:00")
    store.add_profile("第二条画像", created_at="2026-02-01T08:00:00")

    assert store.profiles_text() == "第一条画像\n第二条画像"


def test_search_events_only_returns_events(store):
    event = store.add_event("用户喜欢蓝色")
    store.add_profile("用户喜欢蓝色")

    results = search_events("蓝色", store=store, vector_engine=_NoVector())

    assert [item["event_id"] for item in results] == [event["event_id"]]


def test_search_events_filters_by_created_date(store):
    old = store.add_event("旧事件", created_at="2026-01-01T10:00:00")
    new = store.add_event("新事件", created_at="2026-02-02T10:00:00")

    results = search_events(
        "2026-02-02", {"mode": "date"}, store=store, vector_engine=_NoVector()
    )

    assert [item["event_id"] for item in results] == [new["event_id"]]
    assert old["event_id"] not in [item["event_id"] for item in results]


def test_search_events_keeps_fts_hits_when_vectors_are_missing(store):
    event = store.add_event("向量索引尚未完成的事件")

    results = search_events("向量索引", store=store, vector_engine=_EmptyVector())

    assert [item["event_id"] for item in results] == [event["event_id"]]
    assert results[0]["score"] is None


def test_search_events_keeps_strong_fts_hit_even_if_vector_score_low(store):
    event = store.add_event("团队确认事件库统一命名为 events，不再使用 facts。")

    results = search_events(
        "facts",
        store=store,
        vector_engine=_LowScoreVector(event["event_id"]),
    )

    assert [item["event_id"] for item in results] == [event["event_id"]]


def test_search_events_empty_when_nothing_matches(store):
    store.add_event("今天完成了登录接口")

    results = search_events("完全无关", store=store, vector_engine=_NoVector())

    assert results == []


def test_list_events_and_profiles_support_pagination(store):
    for day in ("01", "02", "03"):
        store.add_event(f"事件-{day}", created_at=f"2026-01-{day}T10:00:00")
        store.add_profile(f"画像-{day}", created_at=f"2026-01-{day}T10:00:00")

    first = store.list_events(limit=2, offset=0)
    second = store.list_events(limit=2, offset=2)

    assert [item["content"] for item in first] == ["事件-03", "事件-02"]
    assert [item["content"] for item in second] == ["事件-01"]
    assert store.count_events() == 3

    profiles = store.list_profiles(limit=2, offset=1)
    assert [item["content"] for item in profiles] == ["画像-02", "画像-01"]
    assert store.count_profiles() == 3


def test_update_event_keeps_identity_and_refreshes_indexes(store):
    record = store.add_event(
        "旧内容", session_id="s1", created_at="2026-01-01T10:00:00"
    )

    updated = store.update_event(record["event_id"], "新的检索关键字")

    assert updated["event_id"] == record["event_id"]
    assert updated["remark"] == "用户手动修改"
    assert updated["created_at"] == "2026-01-01T10:00:00"
    assert updated["content"] == "新的检索关键字"
    assert store.search_fts("旧内容") == []
    assert store.search_fts("关键字")[0]["event_id"] == record["event_id"]
    row = store.conn.execute(
        "SELECT op FROM index_outbox WHERE memory_id = ?", (record["event_id"],)
    ).fetchone()
    assert row["op"] == "upsert"


def test_update_event_rejects_duplicate_content(store):
    first = store.add_event("第一条事件")
    store.add_event("第二条事件")

    with pytest.raises(ValueError):
        store.update_event(first["event_id"], "第二条事件")


def test_update_profile_keeps_identity(store):
    record = store.add_profile("旧画像", session_id="s1")

    updated = store.update_profile(record["profile_id"], "新画像")

    assert updated["profile_id"] == record["profile_id"]
    assert updated["content"] == "新画像"
    assert updated["remark"] == "用户手动修改"
    assert store.update_profile("prf_missing", "x") is None


def test_update_record_dispatches_by_prefix(store):
    event = store.add_event("事件原文")
    profile = store.add_profile("画像原文")

    assert store.update_record(event["event_id"], "事件新文")["content"] == "事件新文"
    assert (
        store.update_record(profile["profile_id"], "画像新文")["content"] == "画像新文"
    )


def test_list_events_supports_pagination(store):
    for i in range(5):
        store.add_event(f"分页事件-{i}", created_at=f"2026-01-0{i + 1}T00:00:00")

    first = store.list_events(limit=2, offset=0)
    second = store.list_events(limit=2, offset=2)

    assert len(first) == 2
    assert len(second) == 2
    assert {row["event_id"] for row in first}.isdisjoint(
        {row["event_id"] for row in second}
    )
    assert store.count_events() == 5
