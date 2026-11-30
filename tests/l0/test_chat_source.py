"""聊天输入来源标识（source）的落库语义。"""

from __future__ import annotations

import threading

from src.agent.agent import Agent
from src.server.api.chat import ChatBatchReq, ChatReq


def _bare_agent() -> Agent:
    agent = Agent.__new__(Agent)
    agent._push_lock = threading.Lock()
    agent.pending_force_push = []
    return agent


def test_force_push_keeps_user_type_and_records_source():
    agent = _bare_agent()
    agent.force_push("来自插件", type="user", source="ui:my-plugin")

    event = agent.pending_force_push[-1]
    assert event["type"] == "user"
    assert event["source"] == "ui:my-plugin"
    assert event["content"] == "来自插件"


def test_force_push_without_source_omits_field():
    agent = _bare_agent()
    agent.force_push("真人输入", type="user")

    assert "source" not in agent.pending_force_push[-1]


def test_batch_source_only_applies_to_user_events_and_keeps_explicit_source():
    agent = _bare_agent()
    agent.force_push_batch(
        [
            {"type": "user", "content": "a"},
            {"type": "system", "content": "b"},
            {"type": "user", "content": "c", "source": "ui:explicit"},
        ],
        source="ui:batch",
    )

    assert [e.get("source") for e in agent.pending_force_push] == [
        "ui:batch",
        None,
        "ui:explicit",
    ]


def test_chat_requests_accept_source():
    assert ChatReq(session_id="s", message="m", source="ui:x").source == "ui:x"
    assert ChatBatchReq(events=[], source="ui:y").source == "ui:y"


def test_sensor_push_tags_source_and_keeps_channel_prefix(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "src.agent.agent_force_push",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )

    from src.server.acp.sessions import push_by_entry

    push_by_entry({"follow": True}, "你好", source="feishu")

    assert calls == [(("[feishu] 你好",), {"type": "user", "source": "sensor:feishu"})]
