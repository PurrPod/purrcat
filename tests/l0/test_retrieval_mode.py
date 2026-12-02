"""SPEC-059：本地能力检索的 mode 参数。"""

from __future__ import annotations

import numpy as np

import src.tool.search.search as search_mod
from src.tool.search import _shared
from src.tool.search.search import raw_search


class _FixedDense:
    def __init__(self, dense):
        self.dense = np.asarray(dense, dtype=float)

    def encode(self, texts):
        return np.zeros((1, 1))

    def calculate_similarity(self, query_vector, matrix):
        return self.dense


class _NoEncode:
    def encode(self, texts):
        raise AssertionError("bm25 模式不应编码查询")


class _FakeBM25:
    def __init__(self, scores):
        self.scores = scores

    def get_scores(self, tokens):
        return self.scores


def test_normalize_mode_falls_back_to_hybrid():
    assert _shared.normalize_mode("BM25") == "bm25"
    assert _shared.normalize_mode("regex") == "regex"
    assert _shared.normalize_mode("unknown") == "hybrid"
    assert _shared.normalize_mode(None) == "hybrid"


def test_compile_pattern_rejects_invalid_and_long_patterns():
    assert _shared.compile_pattern("失败|端口") is not None
    assert _shared.compile_pattern("(") is None
    assert _shared.compile_pattern("a" * 201) is None


def test_regex_top_k_keeps_corpus_order():
    pattern = _shared.compile_pattern("失败|端口")

    indices = _shared.regex_top_k(
        pattern, ["部署失败", "部署成功", "端口占用", "无关内容"], 10
    )

    assert indices == [0, 2]
    assert _shared.regex_top_k(None, ["部署失败"], 10) == []


def test_semantic_mode_ignores_bm25():
    scores, indices = _shared.score_top_k(
        _FixedDense([0.10, 0.20]),
        "查询",
        np.zeros((2, 1)),
        _FakeBM25([1000.0, 0.0]),
        2,
        clamp_negative=False,
        mode="semantic",
    )

    assert indices[0] == 1
    assert list(scores) == [0.10, 0.20]


def test_hybrid_mode_still_uses_bm25():
    _, indices = _shared.score_top_k(
        _FixedDense([0.10, 0.20]),
        "查询",
        np.zeros((2, 1)),
        _FakeBM25([1000.0, 0.0]),
        2,
        clamp_negative=False,
    )

    assert indices[0] == 0


def test_bm25_mode_does_not_encode_query():
    scores, indices = _shared.score_top_k(
        _NoEncode(),
        "查询",
        None,
        _FakeBM25([0.0, 10.0]),
        2,
        clamp_negative=False,
        mode="bm25",
    )

    assert list(scores) == [0.0, 10.0]
    assert indices[0] == 1


def _patch_facades(monkeypatch, skills=None, mcps=None, calls=None):
    def fake_skills(query, top_k, mode):
        if calls is not None:
            calls.append(mode)
        return list(skills or []), None

    def fake_mcps(query, top_k, mode):
        if calls is not None:
            calls.append(mode)
        return list(mcps or []), None

    monkeypatch.setattr(search_mod, "search_skills", fake_skills)
    monkeypatch.setattr(search_mod, "mcp_search", fake_mcps)


def test_mode_is_forwarded_to_capability_searchers(monkeypatch):
    calls = []
    _patch_facades(monkeypatch, calls=calls)

    raw_search("local", "查询", mode="bm25")

    assert calls == ["bm25", "bm25"]


def test_bm25_skips_min_score(monkeypatch):
    skills = [{"skill": {"name": "low", "description": ""}, "score": 0.01}]
    _patch_facades(monkeypatch, skills=skills)

    data = raw_search("skill", "查询", min_score=0.9, mode="bm25")["data"]

    assert [item["skill"]["name"] for item in data["skills"]] == ["low"]


def test_regex_mode_skips_min_score(monkeypatch):
    skills = [{"skill": {"name": "match", "description": ""}, "score": 1.0}]
    _patch_facades(monkeypatch, skills=skills)

    data = raw_search("skill", "匹配", min_score=0.99, mode="regex")["data"]

    assert [item["skill"]["name"] for item in data["skills"]] == ["match"]


def test_invalid_regex_returns_warning_without_calling_searchers(monkeypatch):
    calls = []
    _patch_facades(monkeypatch, calls=calls)

    response = raw_search("skill", "(", mode="regex")

    assert response["status"] == "warning"
    assert calls == []


def test_web_route_ignores_mode(monkeypatch):
    monkeypatch.setattr(
        search_mod,
        "web_search",
        lambda q, k: ([{"title": "t", "url": "u", "snippet": "s"}], None),
    )

    response = raw_search("web", "(", mode="regex")

    assert response["status"] == "success"
    assert len(response["data"]["results"]) == 1
