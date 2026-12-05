"""KernelUpgrade 的 create/upgrade 不应写入 trace2skill 会话 Token 快照。

会话 Token 快照只属于用户在聊天区主动点击 trace2skill 的入口（API trace=true）；
Agent 通过 KernelUpgrade 建厂时不应携带当前会话成本。
"""

from __future__ import annotations

import src.evolve
from src.agent.manager import manager
from src.tool.kernelupgrade import create, upgrade


def _patch_create(monkeypatch):
    monkeypatch.setattr(create, "skill_improve_init", lambda *a, **k: ("note", "wp"))
    monkeypatch.setattr(manager, "get_active_session_id", lambda: "sid")
    calls = []
    monkeypatch.setattr(
        src.evolve, "record_trace_meta", lambda *a, **k: calls.append(a)
    )
    return calls


def test_create_skill_does_not_record_session_trace(monkeypatch):
    calls = _patch_create(monkeypatch)

    create.create_module("skill", "demo")

    assert calls == []


def test_upgrade_skill_does_not_record_session_trace(monkeypatch):
    monkeypatch.setattr(upgrade, "skill_improve_init", lambda *a, **k: ("note", "wp"))
    monkeypatch.setattr(manager, "get_active_session_id", lambda: "sid")
    calls = []
    monkeypatch.setattr(
        src.evolve, "record_trace_meta", lambda *a, **k: calls.append(a)
    )

    upgrade.upgrade_module("skill", "demo")

    assert calls == []
