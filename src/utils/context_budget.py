"""上下文预算的展示格式（供 @BUDGET 与 Memo.get_budget 共用）。"""

from __future__ import annotations

BUDGET_WARN_PERCENT = 70
BUDGET_WARN_SUFFIX = (
    "（警告：占用率已达较高水平，请及时对手头工作进行收尾并写好上下文交接文档，"
    "完成后使用compact进入记忆总结循环）"
)


def _as_int(value) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _percent(used: int, limit: int) -> int:
    if limit <= 0:
        return 0
    return max(0, min(100, round(used * 100 / limit)))


def format_context_budget(used_tokens, max_tokens) -> str:
    """把用量格式化成 ``xx% of xxk``；异常或上限缺失时回退 0%。"""
    used = _as_int(used_tokens)
    limit = _as_int(max_tokens)
    if limit <= 0:
        return "0% of 0k"
    return f"{_percent(used, limit)}% of {limit / 1000:g}k"


def format_context_notice(used_tokens, max_tokens) -> str:
    """@BUDGET 注入文案：低于 70% 只报占用率，达到 70% 追加收尾与 compact 警告。"""
    used = _as_int(used_tokens)
    limit = _as_int(max_tokens)
    percent = _percent(used, limit)
    text = f"当前上下文占用率：{percent}%"
    if limit > 0 and percent >= BUDGET_WARN_PERCENT:
        text += BUDGET_WARN_SUFFIX
    return text
