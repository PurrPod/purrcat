"""上下文预算的展示格式（供 @BUDGET 与 Memo.get_budget 共用）。"""

from __future__ import annotations


def format_context_budget(used_tokens, max_tokens) -> str:
    """把用量格式化成 ``xx% of xxk``；异常或上限缺失时回退 0%。"""

    def _as_int(value):
        try:
            return max(0, int(value or 0))
        except (TypeError, ValueError):
            return 0

    used = _as_int(used_tokens)
    limit = _as_int(max_tokens)
    if limit <= 0:
        return "0% of 0k"

    percent = max(0, min(100, round(used * 100 / limit)))
    return f"{percent}% of {limit / 1000:g}k"
