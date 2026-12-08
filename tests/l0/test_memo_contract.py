"""SPEC-049：Memo 工具新契约。"""

from __future__ import annotations

import json

from src.tool.memo import memo as memo_module
from src.tool.memo.schema import MEMO_TOOL_SCHEMA


def _content(result):
    return result["content"] if isinstance(result, dict) else result


def test_schema_exposes_only_new_actions_and_parameters():
    parameters = MEMO_TOOL_SCHEMA["function"]["parameters"]["properties"]

    assert set(parameters["action"]["enum"]) == {
        "add",
        "search",
        "delete",
        "compact",
        "get_budget",
    }
    assert set(parameters["type"]["enum"]) == {"event", "user_profile", "short_term"}
    assert "content" in parameters
    assert "record_id" in parameters
    assert "query" in parameters
    assert "memo_data" not in parameters
    assert "experience_id" not in parameters


def test_get_budget_returns_injected_usage():
    result = _content(
        memo_module.Memo(action="get_budget", _budget="当前上下文占用率：38%")
    )

    assert result == "当前上下文占用率：38%"


def test_compact_acknowledges_summary_loop():
    result = _content(memo_module.Memo(action="compact"))

    assert "记忆总结循环" in result


def test_add_event_calls_store_with_session(monkeypatch):
    calls = []

    def fake_add_event(content, session_id=None):
        calls.append((content, session_id))
        return {"event_id": "evt_1", "is_new": True}

    monkeypatch.setattr(memo_module, "add_event", fake_add_event)

    result = _content(
        memo_module.Memo(
            action="add", type="event", content="用户完成了登录", session_id="s1"
        )
    )

    assert calls == [("用户完成了登录", "s1")]
    assert "evt_1" in result


def test_add_profile_calls_store(monkeypatch):
    calls = []

    def fake_add_profile(content, session_id=None):
        calls.append((content, session_id))
        return {"profile_id": "prf_1", "is_new": True}

    monkeypatch.setattr(memo_module, "add_profile", fake_add_profile)

    result = _content(
        memo_module.Memo(action="add", type="user_profile", content="用户喜欢简洁")
    )

    assert calls == [("用户喜欢简洁", None)]
    assert "prf_1" in result


def test_add_accepts_content_list(monkeypatch):
    calls = []

    def fake_add_event(content, session_id=None):
        calls.append((content, session_id))
        return {"event_id": f"evt_{len(calls)}", "is_new": True}

    monkeypatch.setattr(memo_module, "add_event", fake_add_event)

    result = _content(
        memo_module.Memo(
            action="add",
            type="event",
            content=["第一条事件", "第二条事件"],
            session_id="s1",
        )
    )

    assert calls == [("第一条事件", "s1"), ("第二条事件", "s1")]
    assert "2 条" in result
    assert "evt_1" in result and "evt_2" in result


def test_add_duplicate_is_reported(monkeypatch):
    monkeypatch.setattr(
        memo_module,
        "add_event",
        lambda content, session_id=None: {"event_id": "evt_1", "is_new": False},
    )

    result = _content(memo_module.Memo(action="add", type="event", content="重复"))

    assert "已存在" in result or "跳过" in result
    assert "evt_1" in result


def test_add_short_term_does_not_persist(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("short_term 不应写入长期库")

    monkeypatch.setattr(memo_module, "add_event", fail)
    monkeypatch.setattr(memo_module, "add_profile", fail)

    result = _content(
        memo_module.Memo(action="add", type="short_term", content="交接摘要")
    )

    assert "短期" in result


def test_add_requires_type_and_content():
    assert "type" in _content(memo_module.Memo(action="add", content="内容"))
    assert "content" in _content(memo_module.Memo(action="add", type="event"))


def test_add_rejects_unknown_type():
    result = _content(memo_module.Memo(action="add", type="work_exp", content="x"))

    assert "type" in result


def test_old_actions_are_rejected():
    for action in ("reinforce", "replace"):
        result = _content(memo_module.Memo(action=action))
        assert "无效的 action" in result


def test_old_memo_data_is_not_accepted():
    result = _content(
        memo_module.Memo(action="add", memo_data={"short_term": "旧参数"})
    )

    assert "type" in result


def test_search_without_query_returns_only_latest_cache(monkeypatch):
    entries = [{"short_term": f"cache-{i}"} for i in range(7)]
    monkeypatch.setattr(
        memo_module.SessionStore, "load_global_memo", staticmethod(lambda: entries)
    )

    result = _content(memo_module.Memo(action="search"))

    for entry in entries[:-3]:
        assert entry["short_term"] not in result
    for entry in entries[-3:]:
        assert entry["short_term"] in result


def test_schema_exposes_retrieval_mode():
    """SPEC-059 AC-7：search 的 query 暴露五种检索方式，默认 hybrid。"""
    query = MEMO_TOOL_SCHEMA["function"]["parameters"]["properties"]["query"]
    mode = query["properties"]["mode"]

    assert mode["enum"] == ["hybrid", "semantic", "bm25", "regex", "date"]
    assert mode.get("default") == "hybrid"
    assert "date" not in query["properties"]


def test_search_forwards_mode_filter(monkeypatch):
    """SPEC-059 AC-7：Memo 把 mode 透传给事件检索。"""
    captured = {}

    def fake_search_events(query="", filters=None):
        captured.update({"query": query, "filters": filters})
        return []

    monkeypatch.setattr(memo_module, "search_events", fake_search_events)

    memo_module.Memo(
        action="search", query=json.dumps({"prompt": "端口", "mode": "regex"})
    )

    assert captured["query"] == "端口"
    assert captured["filters"]["mode"] == "regex"


def test_regex_mode_requires_prompt():
    """SPEC-059 AC-4：正则模式必须提供模式串。"""

    result = _content(
        memo_module.Memo(action="search", query=json.dumps({"mode": "regex"}))
    )

    assert "prompt" in result or "pattern" in result


def test_date_mode_forwards_prompt_as_date(monkeypatch):
    """SPEC-059：mode=date 时 prompt 即日期。"""
    captured = {}

    def fake_search_events(query="", filters=None):
        captured.update({"query": query, "filters": filters})
        return []

    monkeypatch.setattr(memo_module, "search_events", fake_search_events)

    memo_module.Memo(action="search", query={"prompt": "2026-02-02", "mode": "date"})

    assert captured["query"] == "2026-02-02"
    assert captured["filters"]["mode"] == "date"


def test_date_mode_accepts_minute(monkeypatch):
    """SPEC-059：mode=date 允许精确到分钟。"""
    captured = {}

    def fake_search_events(query="", filters=None):
        captured.update({"query": query, "filters": filters})
        return []

    monkeypatch.setattr(memo_module, "search_events", fake_search_events)

    memo_module.Memo(
        action="search", query={"prompt": "2026-02-02 12:30", "mode": "date"}
    )

    assert captured["query"] == "2026-02-02 12:30"


def test_date_mode_rejects_invalid_minute():
    result = _content(
        memo_module.Memo(
            action="search",
            query={"prompt": "2026-02-02 25:00", "mode": "date"},
        )
    )

    assert "YYYY-MM-DD" in result


def test_search_with_query_only_formats_events(monkeypatch):
    calls = []

    def fake_search_events(query="", filters=None):
        calls.append((query, filters))
        return [
            {
                "event_id": "evt_1",
                "created_at": "2026-11-30T10:00:00",
                "content": "用户完成了登录",
                "score": 0.9,
            }
        ]

    monkeypatch.setattr(memo_module, "search_events", fake_search_events)

    result = _content(
        memo_module.Memo(action="search", query={"prompt": "登录", "top_k": 3})
    )

    assert calls == [("登录", {"top_k": 3, "mode": "hybrid"})]
    assert "## 历史事件" in result
    assert "evt_1" in result
    assert "用户完成了登录" in result


def test_search_rejects_empty_query_object():
    result = _content(memo_module.Memo(action="search", query={}))

    assert "prompt" in result or "date" in result


def test_search_rejects_invalid_date():
    result = _content(
        memo_module.Memo(
            action="search",
            query={"prompt": "2026-02-30", "mode": "date"},
        )
    )

    assert "date" in result or "YYYY-MM-DD" in result


def test_delete_reports_success_and_missing(monkeypatch):
    monkeypatch.setattr(
        memo_module,
        "delete_record",
        lambda record_id: {"event_id": record_id} if record_id == "evt_1" else None,
    )

    assert "evt_1" in _content(memo_module.Memo(action="delete", record_id="evt_1"))
    assert "未找到" in _content(
        memo_module.Memo(action="delete", record_id="evt_missing")
    )


def test_delete_requires_record_id():
    result = _content(memo_module.Memo(action="delete"))

    assert "record_id" in result
