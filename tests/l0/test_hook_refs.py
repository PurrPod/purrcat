"""Hook 参数里的 @ 引用解析（SPEC-004）。"""

from __future__ import annotations

import re

from src.agent import hook_handler as hook_mod
from src.agent.hook_handler import HookHandler, _expand_refs


def _handler(hooks: dict | None = None) -> HookHandler:
    return HookHandler(config_dict={"hooks": hooks or {}})


def test_expand_refs_replaces_known_alias():
    assert _expand_refs("前缀 @RULES 后缀", lambda alias: "规则") == "前缀 规则 后缀"


def test_expand_refs_keeps_alias_when_unresolved():
    assert _expand_refs("@UNKNOWN", lambda alias: None) == "@UNKNOWN"


def test_expand_refs_walks_nested_containers():
    value = {"a": ["@X", 3, {"b": "@X"}], "c": None}

    assert _expand_refs(value, lambda alias: "v", re.compile("@X")) == {
        "a": ["v", 3, {"b": "v"}],
        "c": None,
    }


def test_expand_refs_does_not_reprocess_replacement_text():
    pattern = re.compile("@[A-Z]+")

    assert (
        _expand_refs("@A @B", lambda alias: "@B" if alias == "@A" else "x", pattern)
        == "@B x"
    )


def test_user_query_expands_only_user_messages():
    handler = _handler(
        {"on_input_received": [{"injection": {"content": "收到：@USERQUERY"}}]}
    )

    results = handler.execute(
        "on_input_received",
        epoch=0,
        received_messages=[
            {"type": "user", "content": "你好"},
            {"type": "system", "content": "系统注入"},
            {"type": "user", "content": "世界"},
        ],
    )

    assert results[0]["inject_prompt"] == "收到：你好\n世界"


def test_sys_alias_uses_system_info(monkeypatch):
    handler = _handler({"on_loop_start": [{"injection": {"content": "@SYS"}}]})
    monkeypatch.setattr(handler, "_get_system_info", lambda: "SYS-INFO")

    assert handler.execute("on_loop_start", epoch=0)[0]["inject_prompt"] == "SYS-INFO"


def test_plan_alias_falls_back_without_session():
    assert (
        _handler()._ref_content("@PLAN", {"agent": None}, {}) == "暂无 BrainStorm 计划"
    )


def test_budget_alias_uses_agent_context_usage(monkeypatch):
    monkeypatch.setattr(hook_mod, "get_model_max_token", lambda _name: 500_000)
    handler = _handler({"on_loop_epoch": [{"injection": {"content": "@BUDGET"}}]})
    agent = type("A", (), {"name": "main", "window_token": 123_456})()

    assert (
        handler.execute("on_loop_epoch", epoch=10, agent=agent)[0]["inject_prompt"]
        == "当前上下文占用率：25%"
    )


def test_budget_alias_warns_at_70_percent(monkeypatch):
    monkeypatch.setattr(hook_mod, "get_model_max_token", lambda _name: 500_000)
    handler = _handler({"on_loop_epoch": [{"injection": {"content": "@BUDGET"}}]})
    agent = type("A", (), {"name": "main", "window_token": 350_000})()

    text = handler.execute("on_loop_epoch", epoch=10, agent=agent)[0]["inject_prompt"]

    assert text.startswith("当前上下文占用率：70%")
    assert "警告：占用率已达较高水平" in text
    assert "compact" in text


def test_budget_alias_without_agent_returns_zero():
    assert (
        _handler()._ref_content("@BUDGET", {"agent": None}, {})
        == "当前上下文占用率：0%"
    )


def test_file_alias_expands_to_file_content(monkeypatch, tmp_path):
    rules = tmp_path / "RULES.md"
    rules.write_text("规则内容", encoding="utf-8")
    monkeypatch.setitem(hook_mod.PATH_ALIASES, "@RULES", str(rules))
    handler = _handler({"on_loop_start": [{"injection": {"content": "@RULES"}}]})

    assert handler.execute("on_loop_start", epoch=0)[0]["inject_prompt"] == "规则内容"


def test_missing_file_alias_keeps_reference(monkeypatch, tmp_path):
    monkeypatch.setitem(hook_mod.PATH_ALIASES, "@RULES", str(tmp_path / "missing.md"))
    handler = _handler({"on_loop_start": [{"injection": {"content": "@RULES"}}]})

    assert handler.execute("on_loop_start", epoch=0)[0]["inject_prompt"] == "@RULES"


def test_file_operation_uses_raw_path(monkeypatch, tmp_path):
    target = tmp_path / "x.md"
    target.write_text("原文", encoding="utf-8")
    monkeypatch.setitem(hook_mod.PATH_ALIASES, "@RULES", str(target))
    handler = _handler(
        {"on_loop_start": [{"file_operation": {"action": "read", "path": "@RULES"}}]}
    )

    result = handler.execute("on_loop_start", epoch=0)[0]

    assert result["success"] is True
    assert result["content"] == "原文"


def test_dynamic_content_alias_expands_without_file():
    handler = _handler({"on_loop_start": [{"injection": {"content": "@TASKSPACE"}}]})
    handler.add_alias("@TASKSPACE", content="/agent_vm/tasks")

    assert (
        handler.execute("on_loop_start", epoch=0)[0]["inject_prompt"]
        == "/agent_vm/tasks"
    )


def _memo_items(count: int) -> list[dict]:
    return [{"short_term": f"片段{i}"} for i in range(1, count + 1)]


def test_memo_ref_uses_last_five_short_term_by_default(monkeypatch):
    monkeypatch.setattr(
        hook_mod.SessionStore, "load_global_memo", lambda: _memo_items(7)
    )
    monkeypatch.setattr("src.memory.get_recent_events", lambda limit=30: [])
    handler = _handler(
        {"on_build_system_prompt": [{"injection": {"content": "@MEMO"}}]}
    )

    out = handler.execute("on_build_system_prompt", epoch=0)[0]["inject_prompt"]

    assert "片段3" in out and "片段7" in out
    assert "片段1" not in out and "片段2" not in out


def test_memo_ref_accepts_explicit_count(monkeypatch):
    monkeypatch.setattr(
        hook_mod.SessionStore, "load_global_memo", lambda: _memo_items(7)
    )
    monkeypatch.setattr("src.memory.get_recent_events", lambda limit=30: [])
    handler = _handler(
        {"on_build_system_prompt": [{"injection": {"content": "@MEMO2"}}]}
    )

    out = handler.execute("on_build_system_prompt", epoch=0)[0]["inject_prompt"]

    assert "片段6" in out and "片段7" in out
    assert "片段5" not in out


def test_memory_ref_reads_profiles_and_is_not_shadowed_by_memo_ref(monkeypatch):
    class _Store:
        def profiles_text(self):
            return "画像内容"

    monkeypatch.setattr("src.memory.get_store", lambda: _Store())
    handler = _handler(
        {"on_build_system_prompt": [{"injection": {"content": "@MEMORY"}}]}
    )

    assert (
        handler.execute("on_build_system_prompt", epoch=0)[0]["inject_prompt"]
        == "画像内容"
    )


def test_memo_ref_flattens_list_entries(monkeypatch):
    """memo.json 的 short_term 可能是列表（一次 add 多个），@MEMO 要逐条展开。"""
    monkeypatch.setattr(
        hook_mod.SessionStore,
        "load_global_memo",
        lambda: [{"short_term": ["摘要A", "摘要B"]}],
    )
    monkeypatch.setattr("src.memory.get_recent_events", lambda limit=30: [])
    handler = _handler(
        {"on_build_system_prompt": [{"injection": {"content": "@MEMO"}}]}
    )

    out = handler.execute("on_build_system_prompt", epoch=0)[0]["inject_prompt"]

    assert "- 摘要A" in out
    assert "- 摘要B" in out


def test_memo_ref_prefers_cached_events_over_event_store(monkeypatch):
    """memo.json 已有 event 时不再查询事件库，避免重复注入。"""
    monkeypatch.setattr(
        hook_mod.SessionStore,
        "load_global_memo",
        lambda: [{"short_term": "摘要"}, {"event": ["事件A", "事件B"]}],
    )
    calls = []
    monkeypatch.setattr(
        "src.memory.get_recent_events", lambda limit=30: calls.append(limit) or []
    )
    handler = _handler(
        {"on_build_system_prompt": [{"injection": {"content": "@MEMO3"}}]}
    )

    out = handler.execute("on_build_system_prompt", epoch=0)[0]["inject_prompt"]

    assert "- 事件A" in out and "- 事件B" in out
    assert "【短期记忆缓存】" in out
    assert calls == []


def test_memo_ref_falls_back_to_event_store(monkeypatch):
    """@MEMO 除 memo.json 的 short_term 外，还要注入最近的事件库记录。"""
    monkeypatch.setattr(hook_mod.SessionStore, "load_global_memo", lambda: [])
    events = [
        {"event_id": "evt_1", "content": "事件一", "created_at": "2026-01-01T10:00"},
        {"event_id": "evt_2", "content": "事件二", "created_at": "2026-01-02T10:00"},
    ]
    monkeypatch.setattr("src.memory.get_recent_events", lambda limit=30: events)
    handler = _handler(
        {"on_build_system_prompt": [{"injection": {"content": "@MEMO2"}}]}
    )

    out = handler.execute("on_build_system_prompt", epoch=0)[0]["inject_prompt"]

    assert "【事件记忆】" in out
    assert "事件一" in out and "事件二" in out
