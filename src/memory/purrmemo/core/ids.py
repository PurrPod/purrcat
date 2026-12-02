"""记忆子系统共享的 ID 生成（SPEC-049）。"""

from __future__ import annotations

import hashlib

# 记忆记录 ID 只需短前缀便于阅读；去重仍由完整 content_hash 唯一约束保证
_RECORD_HASH_CHARS = 12


def _record_hash(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()[:_RECORD_HASH_CHARS]


def event_id_for(content: str) -> str:
    """由事件内容生成稳定的事件 ID。"""
    return f"evt_{_record_hash(content)}"


def profile_id_for(content: str) -> str:
    """由画像内容生成稳定的画像 ID。"""
    return f"prf_{_record_hash(content)}"


def content_hash_for(content: str) -> str:
    """由内容生成 MD5 摘要，用于唯一约束与去重。"""
    return hashlib.md5(content.encode()).hexdigest()
