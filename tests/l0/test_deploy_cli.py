"""安装器部署 CLI 的行协议与日志旁路（SPEC-047）。"""

from __future__ import annotations

import json

import pytest

from src.utils import deploy_cli, deploy_installers, deploy_tasks


def _parse_events(output: str) -> list:
    events = []
    for line in output.splitlines():
        if line.startswith("@@"):
            events.append(json.loads(line[2:]))
    return events


def test_check_deps_emits_single_deps_event(monkeypatch, capsys):
    monkeypatch.setattr(
        "src.utils.deploy_probe.check_all",
        lambda: {"uv": {"ready": True, "detail": "uv 0.5.0"}},
    )

    code = deploy_cli.main(["--check-deps"])

    assert code == 0
    events = _parse_events(capsys.readouterr().out)
    assert len(events) == 1
    assert events[0]["type"] == "deps"
    assert events[0]["items"]["uv"]["ready"] is True


def test_unknown_deploy_item_returns_nonzero(capsys):
    code = deploy_cli.main(["--deploy", "not-a-real-item"])

    assert code == 2
    events = _parse_events(capsys.readouterr().out)
    assert events[-1]["type"] == "done"
    assert events[-1]["ok"] is False


def test_deploy_streams_logs_through_sink(monkeypatch, capsys):
    def fake_installer(item):
        deploy_tasks.append_log(item, "[+] fake deploy")
        return True

    monkeypatch.setitem(deploy_installers.INSTALLERS, "uv", fake_installer)

    code = deploy_cli.main(["--deploy", "uv"])

    assert code == 0
    output = capsys.readouterr().out
    assert "[+] fake deploy" in output
    events = _parse_events(output)
    assert events[0]["type"] == "start"
    assert events[-1]["type"] == "done"
    assert events[-1]["ok"] is True


def test_log_sink_can_be_cleared():
    captured = []
    deploy_tasks.set_log_sink(captured.append)
    deploy_tasks.append_log("uv", "first")
    deploy_tasks.set_log_sink(None)
    deploy_tasks.append_log("uv", "second")

    assert captured == ["first"]


@pytest.mark.parametrize("argv", [[], ["--check-deps", "--deploy", "uv"]])
def test_argument_validation(argv, capsys):
    with pytest.raises(SystemExit):
        deploy_cli.main(argv)
