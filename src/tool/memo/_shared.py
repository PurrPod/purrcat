"""Memo 的纯文案与缓存格式化。"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def validate_date_format(date_str: str) -> bool:
    """验证日期格式 YYYY-MM-DD 且为真实日期。"""
    if not _DATE_RE.match(date_str or ""):
        return False
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def validate_date_or_minute_format(value: str) -> bool:
    """验证 YYYY-MM-DD 或 YYYY-MM-DD HH:MM（也接受 T 分隔）。"""
    text = str(value or "").strip().replace("T", " ")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", text):
        try:
            datetime.strptime(text, "%Y-%m-%d %H:%M")
            return True
        except ValueError:
            return False
    return validate_date_format(text)


def format_cached_memo(memo_list: Any) -> str:
    """无查询参数时返回的缓存记忆文本。"""
    if not memo_list:
        return "当前无缓存记忆"
    import yaml

    return yaml.dump(memo_list, allow_unicode=True)
