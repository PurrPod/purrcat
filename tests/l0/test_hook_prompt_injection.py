"""检查类动作的成功分支也要能产出提示；command_run 只转发到终端（SPEC-058）。"""

from __future__ import annotations

import sys

from src.agent.hook_handler import HookHandler


def _handler() -> HookHandler:
    return HookHandler(config_dict={"hooks": {}})


def test_file_exist_check_success_injects_nothing(tmp_path):
    target = tmp_path / "draft.md"
    target.write_text("draft", encoding="utf-8")

    result = _handler()._file_operation(
        {
            "action": "exist_check",
            "path": str(target),
            "successed_prompt": "文件仍在，继续处理。",
            "failed_prompt": "文件已清理。",
        }
    )

    assert result == {"success": True, "inject_prompt": ""}


def test_file_exist_check_failure_injects_failed_prompt(tmp_path):
    target = tmp_path / "missing.md"

    result = _handler()._file_operation(
        {
            "action": "exist_check",
            "path": str(target),
            "successed_prompt": "文件仍在，继续处理。",
            "failed_prompt": "文件已清理。",
        }
    )

    assert result == {"success": False, "inject_prompt": "文件已清理。"}


def test_command_run_sends_argv_to_terminal(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "src.agent.hook_handler.run_command",
        lambda line: calls.append(line) or True,
    )

    result = _handler()._command_run({"command": "git", "args": ["status", "--short"]})

    assert result == {"success": True, "inject_prompt": ""}
    assert calls == ["git status --short"]


def test_command_run_ignores_legacy_prompts(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "src.agent.hook_handler.run_command",
        lambda line: calls.append(line) or True,
    )

    result = _handler()._command_run(
        {
            "command": "git",
            "successed_prompt": "命令执行成功。",
            "failed_prompt": "命令执行失败。",
        }
    )

    assert result == {"success": True, "inject_prompt": ""}
    assert calls == ["git"]


def test_command_run_skips_non_array_args(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "src.agent.hook_handler.run_command",
        lambda line: calls.append(line) or True,
    )

    result = _handler()._command_run({"command": sys.executable, "args": "-c pass"})

    assert result == {"success": True, "inject_prompt": ""}
    assert calls == []
