"""记忆压缩触发与 Memo 缓存同步。"""

from __future__ import annotations

from src.agent.compression import (
    COMPRESSION_INSTRUCTION,
    SUMMARY_FALLBACK,
    main_warning,
    rebuild_main_history,
    run_summary_attempts,
)
from src.agent.session_store import SessionStore
from src.utils.config import get_model_max_token


def _append_memo(agent, memo_data) -> None:
    agent.memo.append(memo_data)
    if len(agent.memo) > 30:
        agent.memo = agent.memo[-30:]
    SessionStore.save_global_memo(agent.memo)


def maybe_update_memo(agent, tool_name: str, arguments: dict) -> None:
    """模型调用 Memo 后同步缓存；add 时按阈值压缩，compact 时强制进入总结循环。"""
    if tool_name != "Memo":
        return
    action = arguments.get("action")
    if action == "compact":
        agent.force_compress_memory(reason="manual")
        return
    if action != "add":
        return
    record_type = arguments.get("type")
    if record_type not in ("short_term", "event"):
        return

    raw_content = arguments.get("content")
    if isinstance(raw_content, list):
        content = [
            item.strip()
            for item in raw_content
            if isinstance(item, str) and item.strip()
        ]
    elif isinstance(raw_content, str):
        content = raw_content.strip() or None
    else:
        content = None
    if not content:
        return

    _append_memo(agent, {record_type: content})

    if record_type == "short_term":
        max_tokens = get_model_max_token(agent.name)
        if agent.window_token >= max_tokens:
            agent._truncate_memory_if_needed(force=True)


def truncate_memory_if_needed(agent, force=False, reason="auto") -> None:
    max_tokens = get_model_max_token(agent.name)
    if not force and agent.window_token < max_tokens:
        return

    print(
        f"[Info][MemCompress] Memory truncation triggered (~{agent.window_token} tokens); requesting global summary..."
    )

    with agent._history_lock:
        raw_history = agent.current_history.copy()
    # 先归档完整窗口，再重建当前窗口；压缩失败也保留原始历史
    SessionStore.save_session_archive(
        agent.session_id, raw_history, reason=reason, branch_id="main"
    )
    temp_history = agent._prepare_history_for_model(raw_history)

    summary_text = run_summary_attempts(
        lambda messages: agent.model.chat(
            messages=messages,
            tools=agent._get_tool_schema(),
            cancel_event=agent._tool_interrupt_event,
        ),
        temp_history,
        instruction=COMPRESSION_INSTRUCTION,
        warning_text=main_warning,
        fallback_text=SUMMARY_FALLBACK,
        warning_prefix="[Warn][MemCompress]",
        error_prefix="[Error][MemCompress] Summary request failed",
        parse_error_prefix="[Warn][MemCompress] Failed to parse Memo arguments",
    )

    try:
        with agent._history_lock:
            # 先构建系统提示词，再落盘本次总结：新系统提示词里的 memo injection
            # 不会包含这条总结，避免与下面重建历史中的总结重复。
            fresh_system_content = agent._build_system_prompt()
            agent.current_history = rebuild_main_history(
                fresh_system_content, summary_text
            )

        if summary_text and summary_text != SUMMARY_FALLBACK:
            _append_memo(agent, {"short_term": summary_text})

        print("[Info][MemCompress] Memory summary and safe truncation complete.")
        agent.window_token = 0
        agent.save_checkpoint()

    except Exception as e:
        print(f"[Error][MemCompress] Memory rebuild failed: {e}")
