"""Memo 工具主入口：事件/画像/短期记忆的统一写入与事件检索（SPEC-049）。"""

from __future__ import annotations

import json
import traceback

from src.agent.session_store import SessionStore
from src.memory import (
    add_event,
    add_profile,
    delete_record,
    format_event_results,
    search_events,
)
from src.tool.memo._shared import (
    format_cached_memo,
    validate_date_or_minute_format,
)
from src.tool.utils.format import error_response, text_response
from src.utils.context_budget import format_context_notice

_ALLOWED_ACTIONS = ("add", "search", "delete", "compact", "get_budget")
_ALLOWED_TYPES = ("event", "user_profile", "short_term")


def Memo(
    action: str = None,
    content: str = None,
    record_id: str = None,
    query: dict = None,
    **kwargs,
) -> str:
    """统一记忆工具：add / search / delete / compact / get_budget。"""
    try:
        if action is None:
            return error_response(
                "缺少必需参数: action（操作类型）\n"
                "action=add 时需要 type 与 content；action=search 可选 query；"
                "action=delete 需要 record_id",
                "参数错误：缺少action",
            )

        action = str(action).strip().lower()
        if action not in _ALLOWED_ACTIONS:
            return error_response(
                f"无效的 action 值: {action}。支持的 action: "
                + ", ".join(_ALLOWED_ACTIONS),
                "无效的action",
            )

        if action == "compact":
            return text_response(
                "已进入记忆总结循环，系统将重建系统提示并只保留交接摘要。",
                "上下文压缩",
            )
        if action == "get_budget":
            return text_response(
                kwargs.get("_budget") or format_context_notice(0, 0),
                "上下文预算",
            )
        if action == "add":
            return _handle_add(
                record_type=kwargs.get("type"),
                content=content,
                session_id=kwargs.get("session_id"),
            )
        if action == "search":
            return _handle_search(query)
        return _handle_delete(record_id)

    except Exception as exc:
        traceback.print_exc()
        return error_response(f"记忆工具运行时异常: {exc}", "Memo执行异常")


def _normalize_contents(content) -> list[str]:
    if isinstance(content, str):
        raw = [content]
    elif isinstance(content, list):
        raw = content
    else:
        return []
    return [item.strip() for item in raw if isinstance(item, str) and item.strip()]


def _handle_add(record_type: str = None, content=None, session_id: str = None):
    record_type = str(record_type or "").strip().lower()
    if record_type not in _ALLOWED_TYPES:
        return error_response(
            "参数错误: type 必须是 event、user_profile 或 short_term",
            "参数校验失败",
        )

    contents = _normalize_contents(content)
    if not contents:
        return error_response(
            "参数缺失: content 必须是非空字符串或字符串数组",
            "参数校验失败",
        )

    if record_type == "short_term":
        return text_response(
            "已记录短期记忆，将在后续上下文中保留。",
            "短期记忆",
        )

    label, id_key = "事件", "event_id"
    if record_type == "user_profile":
        label, id_key = "画像", "profile_id"

    added: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []
    writer = add_event if record_type == "event" else add_profile

    for item in contents:
        try:
            record = writer(item, session_id=session_id)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        except Exception as exc:
            return error_response(f"记忆写入异常: {exc}", "记忆写入异常")

        record_id = record.get(id_key, "")
        if record.get("is_new"):
            added.append(record_id)
        else:
            skipped.append(record_id)

    parts = []
    if added:
        parts.append(f"已新增{label} {len(added)} 条：" + "、".join(added))
    if skipped:
        parts.append(
            f"内容已存在，跳过 {len(skipped)} 条（" + "、".join(skipped) + "）"
        )
    if errors:
        parts.append("失败：" + "；".join(errors))
    if not parts:
        return error_response("记忆写入失败", "记忆写入异常")

    return text_response("；".join(parts), f"{label}已记录")


def _handle_search(query: dict = None) -> str:
    if query is None:
        memo_list = SessionStore.load_global_memo()
        cache_str = format_cached_memo((memo_list or [])[-3:])
        return text_response(f"最新缓存记忆：\n{cache_str}", "缓存记忆")

    if isinstance(query, str):
        try:
            query = json.loads(query)
        except json.JSONDecodeError:
            query = {"prompt": query}

    if not isinstance(query, dict):
        return error_response(
            "参数错误: query 参数必须是 JSON 对象格式", "参数类型错误"
        )

    prompt = str(query.get("prompt") or "").strip()
    top_k = query.get("top_k", 5)
    mode = str(query.get("mode") or "hybrid").strip().lower()

    if not prompt:
        return error_response(
            "参数缺失: 请在 query.prompt 中提供检索词；"
            "mode=date 时填写日期（YYYY-MM-DD）。"
            "如果想获取最近缓存记忆，请不要传递 query 字段。",
            "搜索参数校验失败",
        )

    if mode == "date" and not validate_date_or_minute_format(prompt):
        return error_response(
            "参数格式错误: mode=date 时 prompt 应为 YYYY-MM-DD 或 YYYY-MM-DD HH:MM",
            "参数格式错误",
        )

    result = search_events(query=prompt, filters={"top_k": top_k, "mode": mode})
    return text_response(format_event_results(result), "事件检索成功")


def _handle_delete(record_id: str = None) -> str:
    record_id = str(record_id or "").strip()
    if not record_id:
        return error_response(
            "参数缺失: delete 需要提供 record_id（形如 evt_xxx / prf_xxx）",
            "参数缺失",
        )

    result = delete_record(record_id)
    if not result:
        return error_response(f"未找到记录: {record_id}", "记录不存在")

    return text_response(f"已删除记录 {record_id}", "记录已删除")
