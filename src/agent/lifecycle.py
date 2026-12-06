"""主 Agent 交互生命周期：开始、主循环、收尾与异常收口。"""

from __future__ import annotations


def process_message(agent) -> None:
    interaction_id = begin_interaction(agent)
    # 先把 force_push 队列落盘（并触发 on_input_received），再执行 on_loop_start：
    # 循环开始钩子需要看到本轮用户输入，注入的提示也应排在用户消息之后。
    pushed = agent._checker()
    if any(msg.get("type") == "user" for msg in pushed):
        agent._inject_hook_results("on_loop_start", epoch=0)

    turn_ended = run_agent_loop(agent, interaction_id)
    finish_turn(agent, turn_ended)


def begin_interaction(agent) -> int:
    current_interaction_id = agent._increment_interaction_id()
    # 清理上一轮遗留的打断信号，避免新交互的工具被误杀
    agent._tool_interrupt_event.clear()
    return current_interaction_id


def run_agent_loop(agent, interaction_id: int) -> bool:
    used_tools = {}
    loop_epoch = 0
    loop_end_retry = 0
    turn_ended = False  # 打断/断层路径已在 _handle_interaction_error 发过 turn_end
    agent._check_and_fix_toolchain()
    while True:
        try:
            loop_epoch += 1
            agent._inject_hook_results("on_loop_epoch", epoch=loop_epoch)
            if agent._get_current_interaction_id() != interaction_id:
                print(
                    "[Warn][Session] Interaction ID expired "
                    f"({interaction_id} != {agent._get_current_interaction_id()}); "
                    "discarding stale response"
                )
                break

            # 硬性阈值：上下文已达 90% 时先总结再请求模型，不依赖模型主动调用 Memo.add。
            agent._truncate_memory_if_needed()
            action = agent._run_epoch(
                interaction_id, loop_epoch, used_tools, loop_end_retry
            )
            if action == "break":
                break
            if action == "retry":
                loop_end_retry += 1

        except (KeyboardInterrupt, InterruptedError):
            # 用户强制打断（含模型调用重试期间被打断）：不写入交互断层，只记录打断标记
            handle_interaction_error(agent, is_interrupt=True)
            turn_ended = True
            break
        except Exception as e:
            handle_interaction_error(agent, e=e)
            turn_ended = True
            break

    return turn_ended


def finish_turn(agent, turn_ended: bool) -> None:
    agent._set_live_phase("idle")
    # 轮次收尾兜底：异常/打断路径可能留下未落盘的流式增量
    agent._live_reasoning = ""
    agent._live_content = ""
    # 🌟 ACP 总线：一轮交互结束，SSE 消费方据此补 prompt 的 stopReason
    if not turn_ended:
        from src.server.acp.bus import get_bus

        get_bus().publish(agent.session_id, "turn_end", {"stopReason": "end_turn"})
    agent.save_checkpoint()


def handle_interaction_error(agent, e=None, is_interrupt=False) -> None:
    agent._live_reasoning = ""
    agent._live_content = ""
    content_msg = (
        "[Warn.Interrupt] 运行被强制中断。"
        if is_interrupt
        else f"[Error.Fault] 交互断层: {e}"
    )
    # 控制台只打英文摘要；content_msg 仍按原文写入历史，保持用户可见文案不变
    print(
        "[Warn][Agent] Interaction interrupted."
        if is_interrupt
        else f"[Error][Agent] Interaction failed: {e}"
    )

    agent._check_and_fix_toolchain()

    agent._append_history({"role": "assistant", "content": content_msg})

    # 🌟 ACP 总线：非正常收尾（打断/断层）也要发 turn_end，SSE 消费方才能补 stopReason
    # 规范 stopReason 枚举无 error：打断→cancelled，故障→end_turn（错误文本已走消息通道）
    from src.server.acp.bus import get_bus

    get_bus().publish(
        agent.session_id,
        "turn_end",
        {
            "stopReason": "cancelled" if is_interrupt else "end_turn",
            "message": content_msg,
        },
    )
