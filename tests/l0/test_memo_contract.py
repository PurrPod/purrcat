"""SPEC-049：Memo 工具新契约。"""

from __future__ import annotations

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
    assert set(parameters["type"]["enum"]) == {"event", "profile", "short_term"}
    assert "content" in parameters
    assert "record_id" in parameters
    assert "query" in parameters
    assert "memo_data" not in parameters
    assert "experience_id" not in parameters


def test_get_budget_returns_injected_usage():
    result = _content(memo_module.Memo(action="get_budget", _budget="38% of 500k"))

    assert "38% of 500k" in result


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
        memo_module.Memo(action="add", type="profile", content="用户喜欢简洁")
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

    assert calls == [("登录", {"top_k": 3})]
    assert "## 历史事件" in result
    assert "evt_1" in result
    assert "用户完成了登录" in result


def test_search_rejects_empty_query_object():
    result = _content(memo_module.Memo(action="search", query={}))

    assert "prompt" in result or "date" in result


def test_search_rejects_invalid_date():
    result = _content(
        memo_module.Memo(action="search", query={"prompt": "x", "date": "2026-02-30"})
    )

    assert "date" in result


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
