"""Web 搜索：Exa 主路径解析与 Bing 兜底（不触网）。"""

from __future__ import annotations

import base64

import pytest

import src.tool.search.web_search as ws
from src.tool.search.web_search import (
    _bing_search,
    _build_exa_request,
    _build_search_url,
    _decode_bing_url,
    _parse_bing_html,
    _parse_exa_sse,
    _parse_exa_text,
    _query_terms,
    _relevance,
    web_search,
)


def test_exa_request_uses_web_search_exa_tool():
    body = _build_exa_request("langgraph 和 crewai 区别", 3)

    assert body["method"] == "tools/call"
    assert body["params"]["name"] == "web_search_exa"
    assert body["params"]["arguments"] == {
        "query": "langgraph 和 crewai 区别",
        "numResults": 3,
    }


def test_parse_exa_sse_returns_text_payload():
    body = (
        "event: message\n"
        'data: {"result":{"content":[{"type":"text",'
        '"text":"Title: A\\nURL: https://example.com/a"}]}}\n\n'
    )

    assert _parse_exa_sse(body) == "Title: A\nURL: https://example.com/a"


def test_parse_exa_sse_raises_on_tool_error():
    body = (
        'data: {"result":{"content":[{"type":"text",'
        '"text":"Free MCP rate limit reached"}],"isError":true}}\n'
    )

    with pytest.raises(RuntimeError, match="rate limit"):
        _parse_exa_sse(body)


EXA_TEXT = """Title: LangGraph 与 CrewAI 对比
URL: https://example.com/compare
Published Date: 2026-08-30T00:00:00.000Z
Author: Alice
Highlights:
  LangGraph 更偏向状态图编排。

Title: 重复链接
URL: https://example.com/compare

Title: 本地路径
URL: file:///tmp/private

Title: CrewAI 入门
URL: https://example.com/crewai
"""


def test_parse_exa_text_builds_results_with_highlights():
    results = _parse_exa_text(EXA_TEXT, max_results=5)

    assert [item["url"] for item in results] == [
        "https://example.com/compare",
        "https://example.com/crewai",
    ]
    assert results[0]["title"] == "LangGraph 与 CrewAI 对比"
    assert results[0]["snippet"] == "LangGraph 更偏向状态图编排。"


def test_parse_exa_text_respects_max_results():
    assert len(_parse_exa_text(EXA_TEXT, max_results=1)) == 1


def test_parse_exa_text_truncates_long_highlights():
    paragraph = "这是一段很长的正文内容。" * 60
    text = f"Title: 长文\nURL: https://example.com/long\nHighlights:\n  {paragraph}\n"

    snippet = _parse_exa_text(text, max_results=5)[0]["snippet"]

    assert len(snippet) <= ws.SNIPPET_LIMIT + 1
    assert snippet.endswith("…")


def test_parse_bing_html_truncates_long_snippet():
    long_p = "这是一段很长的正文内容。" * 60
    html = (
        '<ol><li class="b_algo"><h2><a href="https://example.com">标题</a></h2>'
        f"<p>{long_p}</p></li></ol>"
    )

    snippet = _parse_bing_html(html, max_results=5)[0]["snippet"]

    assert len(snippet) <= ws.SNIPPET_LIMIT + 1
    assert snippet.endswith("…")


def test_web_search_prefers_exa(monkeypatch):
    monkeypatch.setattr(
        ws,
        "_exa_search",
        lambda q, n: (
            [{"title": "Exa", "url": "https://exa.com", "snippet": ""}],
            None,
        ),
    )
    monkeypatch.setattr(
        ws,
        "_bing_search",
        lambda q, n: pytest.fail("Bing must not run when Exa succeeds"),
    )

    results, error = web_search("query", 5)

    assert error is None
    assert results[0]["title"] == "Exa"


def test_web_search_falls_back_to_bing(monkeypatch):
    monkeypatch.setattr(
        ws, "_exa_search", lambda q, n: ([], "Free MCP rate limit reached")
    )
    monkeypatch.setattr(
        ws,
        "_bing_search",
        lambda q, n: [{"title": "Bing", "url": "https://bing.com", "snippet": ""}],
    )

    results, error = web_search("query", 5)

    assert error is None
    assert results[0]["title"] == "Bing"


def _wrap(real_url: str) -> str:
    payload = base64.urlsafe_b64encode(real_url.encode()).decode().rstrip("=")
    return f"https://www.bing.com/ck/a?!&&p=abc&ptn=3&u=a1{payload}&ntb=1"


HTML = f"""
<html><body><ol>
  <li class="b_algo">
    <h2><a href="https://example.com/direct">直接链接</a></h2>
    <p>直接摘要</p>
  </li>
  <li class="b_algo">
    <h2><a href="{_wrap("https://zhuanlan.zhihu.com/p/1885618917550057149")}">跳转包装链接</a></h2>
    <p>包装摘要</p>
  </li>
  <li class="b_algo"><h2>没有链接</h2></li>
  <li class="b_algo">
    <h2><a href="https://example.com/third">第三条</a></h2>
  </li>
</ol></body></html>
"""


def test_parse_returns_real_urls():
    results = _parse_bing_html(HTML, max_results=5)

    assert [item["url"] for item in results] == [
        "https://example.com/direct",
        "https://zhuanlan.zhihu.com/p/1885618917550057149",
        "https://example.com/third",
    ]
    assert results[0]["title"] == "直接链接"
    assert results[0]["snippet"] == "直接摘要"
    assert results[1]["snippet"] == "包装摘要"
    assert results[2]["snippet"] == ""


def test_parse_respects_max_results():
    assert len(_parse_bing_html(HTML, max_results=2)) == 2


def test_decode_passthrough_for_plain_url():
    assert _decode_bing_url("https://example.com/a") == "https://example.com/a"


def test_decode_keeps_wrapper_when_payload_invalid():
    broken = "https://www.bing.com/ck/a?!&&u=a1!!!notbase64!!!"
    assert _decode_bing_url(broken) == broken


def test_build_search_url_matches_browser_shape():
    """与浏览器一致：cn.bing.com、只有 q 参数。"""
    url = _build_search_url("2025年 开源大模型排行")

    assert url.startswith("https://cn.bing.com/search?q=")
    assert "mkt=" not in url
    assert "2025%E5%B9%B4" in url


def test_overlap_detects_relevant_results():
    results = [{"title": "PurrCat Agent 框架", "url": "", "snippet": ""}]

    assert _relevance(results, "PurrCat Agent 框架") >= 0.5


def test_overlap_flags_bing_fallback_page():
    """兜底页示例：查开源大模型排行却返回日历、统计公报。"""
    results = [
        {
            "title": "万年历2025年日历表",
            "url": "https://www.rili.com.cn/",
            "snippet": "",
        },
        {"title": "抖音-记录美好生活", "url": "https://www.douyin.com/", "snippet": ""},
    ]

    assert _relevance(results, "开源大模型排行") < 0.5


def test_overlap_skips_single_char_terms():
    results = [{"title": "任意结果", "url": "https://example.com", "snippet": ""}]

    assert _relevance(results, "a 的") == 1.0


def test_query_terms_split_unspaced_cjk_query():
    terms = _query_terms("langgraph和crewai的区别")

    assert "langgraph" in terms
    assert "crewai" in terms
    assert "区别" in terms


def test_head_term_results_are_low_relevance():
    """头词降级页：query 里只有 langgraph 出现在结果中。"""
    results = [
        {
            "title": "LangGraph - LangChain 框架",
            "url": "https://langgraph.com.cn",
            "snippet": "",
        },
        {
            "title": "LangGraph 入门教程 | 菜鸟教程",
            "url": "https://runoob.com",
            "snippet": "",
        },
    ]

    assert _relevance(results, "langgraph 和 crewai 区别") < 0.5
    assert _relevance(results, "langgraph 和 crewai 区别") < 0.5


GOOD_HTML = """
<html><body><ol>
  <li class="b_algo">
    <h2><a href="https://github.com/PurrPod/purrcat">PurrCat Agent 框架</a></h2>
  </li>
</ol></body></html>
"""

BAD_HTML = """
<html><body><ol>
  <li class="b_algo"><h2><a href="https://www.douyin.com/">抖音-记录美好生活</a></h2></li>
  <li class="b_algo"><h2><a href="https://www.rili.com.cn/">万年历2025年日历表</a></h2></li>
</ol></body></html>
"""


PROXY = "http://127.0.0.1:7897"


def test_bing_search_uses_direct_route_first(monkeypatch):
    calls = []

    def fake_fetch(url, proxy):
        calls.append(proxy)
        return GOOD_HTML

    monkeypatch.setattr(ws, "_detect_proxy", lambda: PROXY)
    monkeypatch.setattr(ws, "_fetch_html", fake_fetch)

    results = _bing_search("PurrCat Agent 框架", 5)

    assert calls == [""]
    assert results[0]["url"] == "https://github.com/PurrPod/purrcat"


def test_bing_search_retries_through_proxy_when_direct_degrades(monkeypatch):
    calls = []

    def fake_fetch(url, proxy):
        calls.append(proxy)
        return GOOD_HTML if proxy else BAD_HTML

    monkeypatch.setattr(ws, "_detect_proxy", lambda: PROXY)
    monkeypatch.setattr(ws, "_fetch_html", fake_fetch)

    results = _bing_search("PurrCat Agent 框架", 5)

    assert calls == ["", PROXY]
    assert results[0]["title"] == "PurrCat Agent 框架"


def test_bing_search_skips_proxy_when_none_is_available(monkeypatch):
    calls = []

    def fake_fetch(url, proxy):
        calls.append(proxy)
        return BAD_HTML

    monkeypatch.setattr(ws, "_detect_proxy", lambda: "")
    monkeypatch.setattr(ws, "_fetch_html", fake_fetch)

    _bing_search("PurrCat Agent 框架", 5)

    assert calls == [""]


def test_bing_search_returns_best_attempt_when_every_route_degrades(monkeypatch):
    def fake_fetch(url, proxy):
        return BAD_HTML

    monkeypatch.setattr(ws, "_detect_proxy", lambda: PROXY)
    monkeypatch.setattr(ws, "_fetch_html", fake_fetch)

    results = _bing_search("PurrCat Agent 框架", 5)

    assert [item["title"] for item in results] == [
        "抖音-记录美好生活",
        "万年历2025年日历表",
    ]


def test_web_search_returns_error_when_nothing_is_parsed(monkeypatch):
    monkeypatch.setattr(
        ws, "_exa_search", lambda q, n: ([], "Free MCP rate limit reached")
    )
    monkeypatch.setattr(ws, "_bing_search", lambda q, n: [])

    results, error = web_search("PurrCat Agent 框架", 5)

    assert results == []
    assert "Exa" in error
