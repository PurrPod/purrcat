"""检查类动作的 max_count：一轮内多次不通过后放弃拦截。"""

from __future__ import annotations

from src.agent.hook_handler import HookHandler


def _handler(max_count=None):
    check = {"name": "Memo", "failed_prompt": "还没调用 Memo"}
    if max_count is not None:
        check["max_count"] = max_count
    return HookHandler(
        config_dict={
            "loop_end_max_retry": 10,
            "hooks": {
                "on_loop_epoch": [{"injection": {"content": "tick"}}],
                "on_loop_end": [{"tool_use_check": check}],
            },
        }
    )


def test_max_count_defaults_to_one_failure():
    handler = _handler()

    first = handler.execute("on_loop_end", epoch=1, used_tools={}, loop_end_retry=0)
    assert first[0]["success"] is False

    second = handler.execute("on_loop_end", epoch=2, used_tools={}, loop_end_retry=1)
    assert second[0]["success"] is True
    assert second[0]["inject_prompt"] == ""


def test_max_count_two_allows_two_failures():
    handler = _handler(max_count=2)

    for epoch in (1, 2):
        res = handler.execute(
            "on_loop_end", epoch=epoch, used_tools={}, loop_end_retry=epoch - 1
        )
        assert res[0]["success"] is False

    third = handler.execute("on_loop_end", epoch=3, used_tools={}, loop_end_retry=2)
    assert third[0]["success"] is True


def test_failure_count_resets_on_new_turn():
    handler = _handler()

    handler.execute("on_loop_end", epoch=1, used_tools={}, loop_end_retry=0)
    # 第二次失败本应放弃；但新交互从 epoch=1 重新开始，计数先清零
    handler.execute("on_loop_epoch", epoch=1)

    fresh = handler.execute("on_loop_end", epoch=1, used_tools={}, loop_end_retry=0)
    assert fresh[0]["success"] is False


def test_loop_end_default_retry_is_one():
    handler = HookHandler(
        config_dict={
            "hooks": {
                "on_loop_end": [
                    {
                        "tool_use_check": {
                            "name": "Memo",
                            "failed_prompt": "还没调用 Memo",
                            "max_count": 10,
                        }
                    }
                ]
            }
        }
    )

    first = handler.execute("on_loop_end", epoch=1, used_tools={}, loop_end_retry=0)
    assert first[0]["success"] is False

    second = handler.execute("on_loop_end", epoch=2, used_tools={}, loop_end_retry=1)
    assert second[0]["success"] is True
