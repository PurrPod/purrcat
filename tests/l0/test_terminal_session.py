"""持久终端会话的注册与命令转发（不真正拉起 PTY，SPEC-058）。"""

from __future__ import annotations

from src.utils import terminal_session


def test_run_command_delegates_to_session(monkeypatch):
    class FakeSession:
        def __init__(self):
            self.lines: list[str] = []

        def run(self, line: str):
            self.lines.append(line)

    fake = FakeSession()
    monkeypatch.setattr(terminal_session, "get_session", lambda sid: fake)

    assert terminal_session.run_command("git status") is True
    assert fake.lines == ["git status"]


def test_get_session_reuses_alive_instance(monkeypatch):
    created = []

    class FakeSession:
        def __init__(self, sid):
            self.id = sid
            self.alive = True
            created.append(sid)

    monkeypatch.setattr(terminal_session, "TerminalSession", FakeSession)
    monkeypatch.setattr(terminal_session, "_sessions", {})

    first = terminal_session.get_session("main")
    second = terminal_session.get_session("main")

    assert first is second
    assert created == ["main"]


def test_get_session_rebuilds_dead_instance(monkeypatch):
    class FakeSession:
        def __init__(self, sid):
            self.id = sid
            self.alive = True

    monkeypatch.setattr(terminal_session, "TerminalSession", FakeSession)
    monkeypatch.setattr(terminal_session, "_sessions", {})

    first = terminal_session.get_session("main")
    first.alive = False
    second = terminal_session.get_session("main")

    assert second is not first
    assert second.alive is True
