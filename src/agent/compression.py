"""记忆压缩（大总结）的提示词、模型交互与历史重建。

主 Agent 与子代理共用同一套重试与校验逻辑，差异只在提示词文案与日志标签。
"""

from __future__ import annotations

import datetime
import json
from typing import Callable

from src.agent.history import system_event

AUTO_COMPRESS_PERCENT = 90


def should_auto_compress(used_tokens, max_tokens) -> bool:
    """达到模型窗口的 90% 时，即使模型没调用 Memo.add 也应强制压缩。"""
    try:
        used = max(0, int(used_tokens or 0))
        limit = max(0, int(max_tokens or 0))
    except (TypeError, ValueError):
        return False
    return limit > 0 and used * 100 >= limit * AUTO_COMPRESS_PERCENT


COMPRESSION_INSTRUCTION = (
    "You are performing a CONTEXT CHECKPOINT COMPACTION.\n"
    "Create a handoff summary for another LLM that will resume the task.\n\n"
    "Include:\n\n"
    "- Current progress and key decisions made\n\n"
    "- Important context, constraints, or user preferences\n\n"
    "- The most important recent user requirements, quoted verbatim\n\n"
    "- The original user goal that drives this session\n\n"
    "- What remains to be done (clear next steps)\n\n"
    "- Any critical data, examples, or references needed to continue\n\n"
    "- Files involved, marked with their importance and any notes\n\n"
    "Be concise, structured, and focused on helping the next LLM seamlessly continue the work.\n\n"
    "Call the Memo tool (action='add', type='short_term') and put this handoff summary in content; "
    "the system will keep only this summary as the old context."
)

SUMMARY_HEADER = "【历史记忆总结】"

SUMMARY_FALLBACK = "（模型未能成功生成有效总结，上下文已强行截断）"


def main_warning(attempt: int) -> str:
    return (
        f"【第{attempt}次警告】未使用Memo工具进行记忆总结(或 action 不为 'add')！"
        "请只调用 Memo 工具并将 action 设为 'add'，不要调用其他任何无关工具。"
    )


def compression_prompt(instruction: str, now: datetime.datetime | None = None) -> dict:
    """把压缩指令包装成模型可读的 system 事件消息。"""
    return system_event(instruction, now=now)


def extract_memo_summary(
    msg_resp, *, parse_error_prefix: str | None = None
) -> tuple[str | None, bool]:
    """从模型回复的 Memo(action=add) 调用中提取总结文本。"""
    if not getattr(msg_resp, "tool_calls", None):
        return None, False
    for tc in msg_resp.tool_calls:
        if tc.function.name != "Memo":
            continue
        try:
            args = json.loads(tc.function.arguments)
        except Exception as e:
            if parse_error_prefix:
                print(f"{parse_error_prefix}: {e}")
            continue
        if args.get("action") != "add":
            continue
        content = args.get("content")
        if isinstance(content, list):
            content = "\n".join(
                item.strip()
                for item in content
                if isinstance(item, str) and item.strip()
            )
        if isinstance(content, str) and content.strip():
            return content.strip(), True
    return None, False


def run_summary_attempts(
    chat_fn: Callable[[list[dict]], object],
    messages: list[dict],
    *,
    instruction: str,
    warning_text: Callable[[int], str],
    fallback_text: str,
    warning_prefix: str,
    error_prefix: str,
    parse_error_prefix: str | None = None,
    max_retries: int = 3,
    now: datetime.datetime | None = None,
) -> str:
    """反复请求模型产出 Memo 总结，失败时追加警告重试。

    会就地修改 messages（追加 warning）。返回最终总结文本。
    """
    messages.append(compression_prompt(instruction, now=now))

    summary_text = None
    msg_resp = None

    for attempt in range(1, max_retries + 1):
        try:
            response = chat_fn(messages)
            msg_resp = response.choices[0].message
            summary_text, valid = extract_memo_summary(
                msg_resp, parse_error_prefix=parse_error_prefix
            )
            if valid:
                break

            warning_msg = warning_text(attempt)
            messages.append(system_event(warning_msg))
            print(f"{warning_prefix} {warning_msg}")
        except Exception as e:
            print(f"{error_prefix}: {e}")
            break

    if not summary_text:
        if msg_resp is not None and msg_resp.content:
            summary_text = msg_resp.content
        else:
            summary_text = fallback_text
    return summary_text


def rebuild_main_history(
    system_prompt: str,
    summary_text: str,
    now: datetime.datetime | None = None,
) -> list[dict]:
    """主 Agent 压缩后的历史：新系统提示词 + 总结。"""
    return [
        {"role": "system", "content": system_prompt},
        system_event(f"{SUMMARY_HEADER}\n{summary_text}", now=now),
    ]
