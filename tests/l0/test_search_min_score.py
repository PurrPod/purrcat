"""Search 工具：skill / mcp / local 的置信度过滤（min_score）。"""

from __future__ import annotations

import json

import src.tool.search.search as search_mod
from src.tool.search.search import (
    DEFAULT_MIN_SCORE,
    Search,
    parse_min_score,
    raw_search,
)

SKILLS = [
    {"skill": {"name": "keep", "description": "keep me"}, "score": 0.52},
    {"skill": {"name": "drop", "description": "drop me"}, "score": 0.25},
]
MCPS = [
    {"server_name": "svr", "tool_name": "keep", "description": "", "score": 0.35},
    {"server_name": "svr", "tool_name": "drop", "description": "", "score": 0.25},
]


def _patch(monkeypatch, skills=None, mcps=None):
    monkeypatch.setattr(
        search_mod,
        "search_skills",
        lambda q, k, mode="hybrid": (list(skills or []), None),
    )
    monkeypatch.setattr(
        search_mod,
        "mcp_search",
        lambda q, k, mode="hybrid": (list(mcps or []), None),
    )


def test_default_threshold_is_035():
    assert DEFAULT_MIN_SCORE == 0.30


def test_parse_min_score_clamps_and_falls_back():
    assert parse_min_score("bad") == DEFAULT_MIN_SCORE
    assert parse_min_score(None) == DEFAULT_MIN_SCORE
    assert parse_min_score("-1") == 0.0
    assert parse_min_score("3") == 1.0


def test_local_search_filters_by_default_threshold(monkeypatch):
    _patch(monkeypatch, SKILLS, MCPS)

    data = raw_search("local", "q")["data"]

    assert [item["skill"]["name"] for item in data["skills"]] == ["keep"]
    assert [item["tool_name"] for item in data["mcp_tools"]] == ["keep"]


def test_min_score_can_be_lowered(monkeypatch):
    _patch(monkeypatch, SKILLS, MCPS)

    data = raw_search("local", "q", min_score=0.2)["data"]

    assert len(data["skills"]) == 2
    assert len(data["mcp_tools"]) == 2


def test_min_score_can_be_raised(monkeypatch):
    _patch(monkeypatch, SKILLS, MCPS)

    data = raw_search("local", "q", min_score=0.9)["data"]

    assert data["skills"] == []
    assert data["mcp_tools"] == []


def test_search_tool_applies_default_filter(monkeypatch):
    _patch(monkeypatch, SKILLS, MCPS)

    text = Search("skill", "q")["content"]

    assert "keep" in text
    assert "drop" not in text


def test_local_route_returns_structured_json(monkeypatch):
    """SPEC-039 AC-10：local 路由返回结构化 JSON，供前端渲染能力卡片。"""
    _patch(monkeypatch, SKILLS, MCPS)

    payload = json.loads(Search("local", "q")["content"])

    assert payload["query"] == "q"
    assert payload["route"] == "local"
    assert payload["skills"] == [
        {"name": "keep", "description": "keep me", "score": 0.52}
    ]
    assert payload["mcp_tools"] == [
        {"server": "svr", "tool": "keep", "description": "", "score": 0.35}
    ]
    assert payload["hint"]


def test_skill_route_returns_only_skills(monkeypatch):
    """skill / mcp 单路由只返回对应分组。"""
    _patch(monkeypatch, SKILLS, MCPS)

    skill_payload = json.loads(Search("skill", "q")["content"])
    mcp_payload = json.loads(Search("mcp", "q")["content"])

    assert "skills" in skill_payload and "mcp_tools" not in skill_payload
    assert "mcp_tools" in mcp_payload and "skills" not in mcp_payload


def test_web_route_is_not_filtered(monkeypatch):
    monkeypatch.setattr(
        search_mod,
        "web_search",
        lambda q, k: ([{"title": "t", "url": "u", "snippet": "s"}], None),
    )

    data = raw_search("web", "q", min_score=0.99)["data"]

    assert len(data["results"]) == 1


def test_web_route_returns_structured_json(monkeypatch):
    """SPEC-039 AC-9：web 路由返回结构化 JSON，供前端渲染链接卡片。"""
    monkeypatch.setattr(
        search_mod,
        "web_search",
        lambda q, k: (
            [{"title": "标题", "url": "https://example.com/a", "snippet": "摘要"}],
            None,
        ),
    )

    payload = json.loads(Search("web", "q", topk=3)["content"])

    assert payload["query"] == "q"
    assert payload["results"] == [
        {"title": "标题", "url": "https://example.com/a", "snippet": "摘要"}
    ]
    assert payload["hint"]


def test_search_schema_exposes_retrieval_mode():
    """SPEC-059 AC-7：Search 暴露四种检索方式，默认 hybrid。"""
    from src.tool.search.schema import SEARCH_TOOL_SCHEMA

    mode = SEARCH_TOOL_SCHEMA["function"]["parameters"]["properties"]["mode"]

    assert mode["enum"] == ["hybrid", "semantic", "bm25", "regex"]
    assert mode.get("default") == "hybrid"


def test_mode_is_forwarded_by_search_wrapper(monkeypatch):
    """SPEC-059 AC-6：Search 包装层把 mode 透传给 raw_search。"""
    captured = {}

    def fake_raw(route, query, topk=5, min_score=DEFAULT_MIN_SCORE, **kwargs):
        captured.update(kwargs)
        return {
            "status": "success",
            "message": "",
            "route": "skill",
            "data": {"skills": [], "mcp_tools": []},
        }

    monkeypatch.setattr(search_mod, "raw_search", fake_raw)

    Search("skill", "q", mode="regex")

    assert captured["mode"] == "regex"
