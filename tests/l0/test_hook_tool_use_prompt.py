"""tool_use_check 命中时应给出可见提示，而不是静默通过。"""

from __future__ import annotations

from src.agent.hook_handler import HookHandler


def _handler() -> HookHandler:
    return HookHandler(config_dict={"hooks": {}})


def test_tool_use_check_success_has_default_prompt():
    result = _handler()._tool_use_check(
        {"name": "Memo"}, used_tools={"Memo": [{"action": "add"}]}
    )

    assert result["success"] is True
    assert "Memo" in result["inject_prompt"]


def test_tool_use_check_success_keeps_custom_prompt():
    result = _handler()._tool_use_check(
        {"name": "Memo", "successed_prompt": "已记录经验。"},
        used_tools={"Memo": [{"action": "add"}]},
    )

    assert result == {"success": True, "inject_prompt": "已记录经验。"}


def test_tool_use_check_parameter_match_mentions_condition():
    result = _handler()._tool_use_check(
        {
            "name": "CallMCP",
            "parameter_check": [{"tool_name": "chrome_navigate"}],
        },
        used_tools={"CallMCP": [{"tool_name": "chrome_navigate"}]},
    )

    assert result["success"] is True
    assert "CallMCP" in result["inject_prompt"]
    assert "参数" in result["inject_prompt"]


def test_on_tools_executed_tool_use_check_ignores_failure_prompt():
    handler = HookHandler(
        config_dict={
            "hooks": {
                "on_tools_executed": [
                    {"tool_use_check": {"name": "Memo", "failed_prompt": "还没用 Memo"}}
                ]
            }
        }
    )

    results = handler.execute("on_tools_executed", epoch=1, used_tools={})

    assert results == [{"success": True, "inject_prompt": ""}]


def test_on_tools_executed_tool_use_check_injects_usage_prompt():
    handler = HookHandler(
        config_dict={
            "hooks": {
                "on_tools_executed": [
                    {
                        "tool_use_check": {
                            "name": "Memo",
                            "successed_prompt": "已记录经验。",
                        }
                    }
                ]
            }
        }
    )

    results = handler.execute(
        "on_tools_executed", epoch=1, used_tools={"Memo": [{"action": "add"}]}
    )

    assert results == [{"success": True, "inject_prompt": "已记录经验。"}]
