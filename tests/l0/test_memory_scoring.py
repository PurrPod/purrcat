"""记忆检索的纯打分、过滤、时间与 ID 逻辑（SPEC-049）。"""

from __future__ import annotations

from datetime import datetime

import pytest

from src.memory.purrmemo.core import clock, filters, ids, scoring


def test_rrf_merges_and_orders_by_fused_rank():
    """SPEC-049：同时出现在两路结果中的条目排名优先。"""
    vector = [
        {"id": "a", "data": {"source": "vector"}, "score": 0.9},
        {"id": "b", "data": {"source": "vector"}, "score": 0.5},
    ]
    bm25 = [
        {"id": "b", "data": {"source": "bm25"}, "score": 9.0},
        {"id": "c", "data": {"source": "bm25"}, "score": 1.0},
    ]

    fused = scoring.reciprocal_rank_fusion(vector, bm25, k=60, top_k=2)

    assert [item["id"] for item in fused] == ["b", "a"]
    assert set(fused[0]) == {"id", "data", "rrf_score"}
    assert fused[0]["data"] == {"source": "bm25"}


def test_rrf_truncates_to_top_k():
    vector = [{"id": str(i), "data": i, "score": 1.0 - i / 10} for i in range(5)]

    assert len(scoring.reciprocal_rank_fusion(vector, [], top_k=3)) == 3


@pytest.mark.parametrize(
    "distance, expected",
    [(0.0, 1.0), (0.2, 0.8), (0.5, 0.5), (1.0, 0.0)],
)
def test_similarity_from_distance(distance, expected):
    """ChromaDB 距离转相似度。"""
    assert scoring.similarity_from_distance(distance) == pytest.approx(expected)


@pytest.mark.parametrize(
    "top_k, available, expected",
    [(5, 10, 5), (10, 5, 5), (0, 0, 0), (3, 3, 3)],
)
def test_clamp_top_k(top_k, available, expected):
    """请求条数不超过集合实际数量。"""
    assert filters.clamp_top_k(top_k, available) == expected


@pytest.mark.parametrize(
    "query, expected",
    [
        ("苹果", '"苹果"*'),
        (" 苹果   香蕉 ", '"苹果"* AND "香蕉"*'),
        ('he said "hi"', '"he"* AND "said"* AND "hi"*'),
        ("it's ok", '"its"* AND "ok"*'),
    ],
)
def test_build_fts_query(query, expected):
    """FTS5 前缀 AND 查询。"""
    assert filters.build_fts_query(query) == expected


@pytest.mark.parametrize("query", ["", "   ", '"""', "''"])
def test_build_fts_query_returns_none_without_tokens(query):
    """无有效词时不构造查询。"""
    assert filters.build_fts_query(query) is None


def test_date_range_for_day_bounds():
    """日期转当天起止时间。"""
    assert filters.date_range_for(" 2026-05-15 ") == (
        "2026-05-15T00:00:00",
        "2026-05-15T23:59:59.999999",
    )


@pytest.mark.parametrize("raw_date", ["2026/05/15", "2026-13-01", "not-a-date"])
def test_date_range_for_rejects_invalid(raw_date):
    """非法日期抛 ValueError，由调用方决定提示。"""
    with pytest.raises(ValueError):
        filters.date_range_for(raw_date)


@pytest.mark.parametrize(
    "func, value, prefix, hash_len",
    [
        (ids.event_id_for, "杯子掉在地上", "evt_", 12),
        (ids.profile_id_for, "用户喜欢蓝色", "prf_", 12),
    ],
)
def test_content_ids_are_stable_and_prefixed(func, value, prefix, hash_len):
    """内容 ID 可复现且前缀固定。"""
    first = func(value)
    assert first == func(value)
    assert first.startswith(prefix)
    assert len(first) == len(prefix) + hash_len


def test_content_hash_is_md5_hex():
    digest = ids.content_hash_for("先检查网络")

    assert len(digest) == 32
    assert digest == ids.content_hash_for("先检查网络")


def test_clock_helpers():
    """共享时间原语的格式与相对天数。"""
    now = datetime(2026, 5, 15, 12, 0, 0)

    assert clock.parse_iso(clock.now_iso()) <= datetime.now()
    assert clock.iso_days_ago(7, now=now) == "2026-05-08T12:00:00"


def test_tokenize_for_fts_splits_chinese_with_jieba():
    """中文按 jieba 分词写入 FTS token。"""
    tokens = filters.tokenize_for_fts("路径包含空格导致启动失败").split()

    assert "路径" in tokens
    assert "启动" in tokens
    assert "失败" in tokens
    assert '"路径"*' in filters.build_fts_query("路径 空格 启动失败")


def test_build_fts_query_or_degrades_by_tokens():
    """零结果时使用 OR 降级查询。"""
    assert filters.build_fts_query_or("苹果 香蕉") == '"苹果"* OR "香蕉"*'
    assert filters.build_fts_query_or("   ") is None
