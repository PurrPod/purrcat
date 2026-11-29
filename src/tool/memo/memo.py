"""Memo 工具主入口 - 统一记忆工具，支持写入和搜索"""

import json
import os
import traceback

from src.agent.session_store import SessionStore
from src.memory import (
    add_memory,
    delete_experience,
    reinforce_experience,
    replace_experience,
    search_memory,
)
from src.tool.memo._shared import (
    format_cached_memo,
    format_search_results,
    validate_date_format,
)
from src.tool.utils.format import error_response, text_response


def Memo(
    action: str = None,
    memo_data: dict = None,
    query: dict = None,
    experience_id: str = None,
    content: str = None,
    **kwargs,
) -> str:
    """
    统一记忆工具，支持写入/搜索记忆、主动压缩上下文与查询上下文预算

    Args:
        action: 操作类型，add=写入记忆，search=搜索记忆，
                compact=进入记忆总结循环，get_budget=返回上下文使用率（必填）
        memo_data: 记忆数据（action=add时必填）
        query: 搜索参数（action=search时使用），支持字典格式包含 prompt, date, top_k。
               为空时返回最新全局记忆缓存
    """
    try:
        if action is None:
            return error_response(
                "缺少必需参数: action（操作类型）\naction=add 时：写入记忆，需要 memo_data\naction=search 时：搜索记忆，可选传 query",
                "参数错误：缺少action",
            )

        action = action.strip().lower()

        if action not in [
            "add",
            "search",
            "reinforce",
            "replace",
            "delete",
            "compact",
            "get_budget",
        ]:
            return error_response(
                f"无效的 action 值: {action}。支持的 action: add, search, "
                "reinforce, replace, delete, compact, get_budget",
                "无效的action",
            )

        if action == "compact":
            return text_response(
                "已进入记忆总结循环，系统将重建系统提示并只保留交接摘要。",
                "上下文压缩",
            )
        if action == "get_budget":
            budget = kwargs.get("_budget") or "0% of 0k"
            return text_response(f"当前上下文使用量：{budget}", "上下文预算")
        if action == "add":
            return _handle_add(memo_data)
        if action == "search":
            return _handle_search(query)
        if action == "reinforce":
            return _handle_reinforce(experience_id)
        if action == "replace":
            return _handle_replace(experience_id, content)
        return _handle_delete(experience_id)

    except Exception as e:
        traceback.print_exc()
        return error_response(f"记忆工具运行时异常: {str(e)}", "Memo执行异常")


def _handle_add(memo_data: dict = None) -> str:
    """处理写入记忆：完成后返回统计量而非全量JSON内容"""
    if not isinstance(memo_data, dict):
        return error_response("参数类型错误: memo_data 必须是对象", "参数类型错误")

    try:
        filepath = add_memory(memo_data)
        filename = os.path.splitext(os.path.basename(filepath))[0]

        return text_response(
            f"已归档（{filename}）",
            f"记忆归档成功：{filename}",
        )
    except ValueError as e:
        return error_response(f"参数校验失败: {str(e)}", "参数校验失败")
    except Exception as e:
        return error_response(f"记忆写入异常: {str(e)}", "记忆写入异常")


def _handle_search(query: dict = None) -> str:
    """处理搜索记忆：支持空参数直接获取全局常驻缓存"""

    # 1. 如果不传 query 参数，直接返回全局最新的缓存记忆（只取最近 3 份）
    if not query:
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

    prompt = query.get("prompt", "")
    date_filter = query.get("date")
    top_k = query.get("top_k", 5)

    # 2. 如果传了但 prompt 和 date 都为空，进行报错引导
    if not prompt and not date_filter:
        return error_response(
            "参数缺失: search 操作如果您想全局检索，请在 query 中提供 `prompt` 或 `date`。如果您想获取最近缓存记忆，请不要传递任何 `query` 字段。",
            "搜索参数校验失败",
        )

    if date_filter and not validate_date_format(date_filter):
        return error_response(
            "参数格式错误: date 日期格式不正确，应为 YYYY-MM-DD", "参数格式错误"
        )

    try:
        print(
            f"[MemoSearch] 开始检索 | prompt={prompt!r} | date={date_filter} | top_k={top_k}"
        )
        filters = {"top_k": top_k}
        if date_filter:
            filters["date"] = date_filter
        # 记忆三路（事件/经验/图谱）统一置信度阈值；不传则沿用各自的默认策略
        if query.get("min_score") is not None:
            filters["min_score"] = query.get("min_score")

        print(f"[MemoSearch] 调用 search_memory | query={prompt!r} | filters={filters}")
        result = search_memory(query=prompt, filters=filters)
        print(
            f"[MemoSearch] search_memory 返回 | result长度={len(result) if result else 0}"
        )

        # 底层可能直接返回组装好的文本，也可能是字典列表
        return text_response(format_search_results(result), "记忆检索成功")

    except Exception as e:
        print(f"[MemoSearch] 异常: {e}")
        traceback.print_exc()
        return error_response(f"记忆检索异常: {str(e)}", "MemoSearch执行异常")


def _require_experience_id(experience_id: str):
    if not experience_id or not str(experience_id).strip():
        return None, error_response(
            "参数缺失: 该操作需要提供 experience_id（形如 exp_xxx）",
            "参数缺失",
        )
    return str(experience_id).strip(), None


def _handle_reinforce(experience_id: str = None) -> str:
    """提升一条经验的置信度。"""
    experience_id, error = _require_experience_id(experience_id)
    if error:
        return error

    result = reinforce_experience(experience_id)
    if not result:
        return error_response(f"未找到经验: {experience_id}", "经验不存在")

    return text_response(
        f"已强化经验 {experience_id}\n"
        f"置信度：{result['old_confidence']:.2f}{result['new_confidence']:.2f}",
        "经验已强化",
    )


def _handle_replace(experience_id: str = None, content: str = None) -> str:
    """覆盖经验内容并重置置信度。"""
    experience_id, error = _require_experience_id(experience_id)
    if error:
        return error

    if not content or not str(content).strip():
        return error_response(
            "参数缺失: replace 需要提供新的 content",
            "参数缺失",
        )

    try:
        result = replace_experience(experience_id, str(content).strip())
    except ValueError as e:
        return error_response(str(e), "经验替换失败")

    if not result:
        return error_response(f"未找到经验: {experience_id}", "经验不存在")

    return text_response(
        f"已更新经验 {experience_id}\n置信度：{result['confidence']:.2f}",
        "经验已更新",
    )


def _handle_delete(experience_id: str = None) -> str:
    """硬删除一条经验。"""
    experience_id, error = _require_experience_id(experience_id)
    if error:
        return error

    result = delete_experience(experience_id)
    if not result:
        return error_response(f"未找到经验: {experience_id}", "经验不存在")

    return text_response(
        f"已删除经验 {experience_id}",
        "经验已删除",
    )
