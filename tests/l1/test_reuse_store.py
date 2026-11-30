"""SPEC-051：事件复用度存储、检索命中与 Dreaming 重置（L1）。"""

import json
from types import SimpleNamespace

import pytest

from src.memory import dreaming
from src.memory.store import MemoryStore


def _response(content=None, calls=None):
    message = SimpleNamespace(content=content, tool_calls=calls, model_dump=lambda: {})
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _tool_call(name, arguments, call_id="call_1"):
    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


class FakeModel:
    def __init__(self, responses):
        self.responses = list(responses)

    def chat(self, messages=None, tools=None):
        return self.responses.pop(0)


def test_touch_events_increases_reuse(tmp_path):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    event = store.add_event("旧事件", created_at="2026-01-01T00:00:00")

    assert store.get_event(event["event_id"])["reuse_score"] == 0.0

    store.touch_events([event["event_id"]])
    assert store.get_event(event["event_id"])["reuse_score"] == pytest.approx(
        0.1, abs=1e-3
    )
    store.close()


def test_update_event_can_reset_reuse(tmp_path):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    event = store.add_event("旧事件", created_at="2026-01-01T00:00:00")
    assert store.get_event(event["event_id"])["reuse_score"] == 0.0

    updated = store.update_event(
        event["event_id"], "新的可检索事件", remark="dreaming 整理", reset_reuse=True
    )
    assert updated["reuse_score"] == pytest.approx(0.6, abs=1e-6)
    assert updated["created_at"] == event["created_at"]
    assert updated["remark"] == "dreaming 整理"
    store.close()


def test_low_reuse_events_are_sorted_and_filtered(tmp_path):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    old = store.add_event("很旧的事件", created_at="2026-01-01T00:00:00")
    fresh = store.add_event("新事件")

    low = store.list_low_reuse_events(threshold=0.1)

    assert [item["event_id"] for item in low] == [old["event_id"]]
    assert fresh["event_id"] not in [item["event_id"] for item in low]
    store.close()


def test_dreaming_updates_low_reuse_event_and_resets_reuse(tmp_path, monkeypatch):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    event = store.add_event("旧事件", created_at="2026-01-01T00:00:00")
    monkeypatch.setattr(dreaming, "update_memory_state", lambda values: None)

    model = FakeModel(
        [
            _response(
                calls=[
                    _tool_call(
                        "Memo",
                        {
                            "action": "update",
                            "record_id": event["event_id"],
                            "content": "登录接口联调时发现旧事件",
                        },
                    )
                ]
            ),
            _response(content="检查 1 条事件，修改 1 条。"),
        ]
    )

    result = dreaming.run_dreaming_once(model=model, store=store)

    assert result["tool_calls"] == 1
    updated = store.get_event(event["event_id"])
    assert updated["content"] == "登录接口联调时发现旧事件"
    assert updated["reuse_score"] == pytest.approx(0.6, abs=1e-3)
    assert updated["created_at"] == event["created_at"]
    store.close()
