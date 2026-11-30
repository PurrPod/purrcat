"""SPEC-050：Dreaming 管理员循环与画像整理（L1）。"""

import json
import threading
from types import SimpleNamespace

from src.memory import dreaming
from src.memory.store import MemoryStore
from src.memory.purrmemo.client import PurrMemoClient


def _response(content=None, calls=None):
    message = SimpleNamespace(
        content=content,
        tool_calls=calls,
        model_dump=lambda: {},
    )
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
        self.tool_snapshots = []

    def chat(self, messages=None, tools=None):
        self.tool_snapshots.append(tools)
        return self.responses.pop(0)


def test_dreaming_updates_profile_and_keeps_identity(tmp_path, monkeypatch):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    created = store.add_profile("用户喜欢蓝色", session_id="abc")
    states = []
    monkeypatch.setattr(
        dreaming, "update_memory_state", lambda values: states.append(values)
    )

    model = FakeModel(
        [
            _response(
                calls=[
                    _tool_call(
                        "Memo",
                        {
                            "action": "update",
                            "record_id": created["profile_id"],
                            "content": "用户喜欢深蓝色",
                            "remark": "session_abc:用户说喜欢深蓝色",
                        },
                    )
                ]
            ),
            _response(content="检查 1 条，修改 1 条。"),
        ]
    )

    result = dreaming.run_dreaming_once(model=model, store=store)

    assert result["started"] is True
    assert result["tool_calls"] == 1
    updated = store.get_profile(created["profile_id"])
    assert updated["content"] == "用户喜欢深蓝色"
    assert updated["created_at"] == created["created_at"]
    assert updated["remark"] == "session_abc:用户说喜欢深蓝色"
    assert states and states[-1]["last_dreaming_at"]
    assert states[-1]["last_dreaming_summary"] == "检查 1 条，修改 1 条。"
    store.close()


def test_dreaming_without_profiles_skips_model(tmp_path, monkeypatch):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    states = []
    monkeypatch.setattr(
        dreaming, "update_memory_state", lambda values: states.append(values)
    )

    class ExplodingModel:
        def chat(self, messages=None, tools=None):
            raise AssertionError("没有画像时不应调用模型")

    result = dreaming.run_dreaming_once(model=ExplodingModel(), store=store)

    assert result["tool_calls"] == 0
    assert result["summary"] == "没有需要整理的画像或低复用度事件"
    assert states and states[-1]["last_dreaming_summary"] == result["summary"]
    store.close()


def test_dreaming_filesystem_uses_tool_route(monkeypatch):
    calls = {}

    def fake_dispatch(tool_name, arguments, available_tokens=None, **kwargs):
        calls["tool"] = tool_name
        calls["available"] = available_tokens
        return json.dumps({"content": "路由结果", "metadata": {}})

    monkeypatch.setattr("src.tool.utils.route.dispatch_tool", fake_dispatch)

    result = dreaming._dispatch_tool(
        "FileSystem", {"action": "search", "path": "x", "pattern": "y"}, None
    )

    assert result == "路由结果"
    assert calls == {"tool": "filesystem", "available": dreaming.MAX_TOOL_RESULT_TOKENS}


def test_purrmemo_client_no_longer_starts_pending_worker():
    client = PurrMemoClient(search_tool=object(), auto_start=True)

    assert client.init() is True
    assert not hasattr(client, "_daemon_started")


def test_dreaming_memo_uses_remark_as_evidence(tmp_path):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    created = store.add_profile("用户喜欢蓝色", session_id="abc")

    dreaming._admin_memo(
        {
            "action": "update",
            "record_id": created["profile_id"],
            "content": "用户喜欢深蓝色",
            "remark": "session_abc:用户说喜欢深蓝色",
        },
        store,
    )
    assert (
        store.get_profile(created["profile_id"])["remark"]
        == "session_abc:用户说喜欢深蓝色"
    )

    dreaming._admin_memo(
        {
            "action": "add",
            "type": "profile",
            "content": "用户住在上海",
            "remark": "session_abc:我住在上海",
        },
        store,
    )
    added = next(
        item for item in store.all_profiles() if item["content"] == "用户住在上海"
    )
    assert added["remark"] == "session_abc:我住在上海"
    store.close()


def test_dreaming_memo_requires_remark_for_profile_writes(tmp_path):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    created = store.add_profile("用户喜欢蓝色", session_id="abc")

    added = dreaming._admin_memo(
        {"action": "add", "type": "profile", "content": "用户住在上海"}, store
    )
    updated = dreaming._admin_memo(
        {
            "action": "update",
            "record_id": created["profile_id"],
            "content": "用户喜欢深蓝色",
        },
        store,
    )

    assert "remark" in added["content"]
    assert "remark" in updated["content"]
    assert store.count_profiles() == 1
    store.close()


def test_cancel_dreaming_reports_not_running():
    assert dreaming.cancel_dreaming() == {"cancelled": False, "reason": "not_running"}


def test_dreaming_cancel_stops_before_tool_dispatch(tmp_path, monkeypatch):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    created = store.add_profile("用户喜欢蓝色", session_id="abc")
    states = []
    monkeypatch.setattr(
        dreaming, "update_memory_state", lambda values: states.append(values)
    )

    class CancellingModel:
        def __init__(self):
            self.calls = 0

        def chat(self, messages=None, tools=None, cancel_event=None):
            self.calls += 1
            cancel_event.set()
            return _response(
                calls=[
                    _tool_call(
                        "Memo",
                        {
                            "action": "delete",
                            "record_id": created["profile_id"],
                        },
                    )
                ]
            )

    result = dreaming.run_dreaming_once(model=CancellingModel(), store=store)

    assert result["cancelled"] is True
    assert result["summary"] == "Dreaming 已取消"
    assert result["tool_calls"] == 0
    assert store.count_profiles() == 1
    assert states and states[-1]["last_dreaming_summary"] == "Dreaming 已取消"
    store.close()


def test_dreaming_preset_cancel_event_skips_model(tmp_path):
    store = MemoryStore(db_path=str(tmp_path / "memory.db"))
    store.add_profile("用户喜欢蓝色", session_id="abc")

    class ExplodingModel:
        def chat(self, messages=None, tools=None, cancel_event=None):
            raise AssertionError("已取消时不应调用模型")

    event = threading.Event()
    event.set()
    result = dreaming.run_dreaming_once(
        model=ExplodingModel(), store=store, cancel_event=event
    )

    assert result["cancelled"] is True
    assert result["tool_calls"] == 0
    store.close()
