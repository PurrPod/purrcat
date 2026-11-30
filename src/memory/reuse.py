"""事件复用度：初始 0.6，命中后提升，长期未命中按先快后慢的曲线衰减（SPEC-051）。"""

from __future__ import annotations

from datetime import datetime

from .purrmemo.core.clock import parse_iso

INITIAL_REUSE = 0.6
REUSE_MAX = 1.0
REUSE_HIT_INCREMENT = 0.1
REUSE_DECAY_DAYS = 90.0
LOW_REUSE_THRESHOLD = 0.1

_DAY_SECONDS = 86400.0


def _clamp(value: float) -> float:
    return max(0.0, min(REUSE_MAX, float(value)))


def effective_reuse(
    base: float, anchor: str, now: datetime | None = None
) -> float:
    """按最后一次命中时间惰性计算复用度。

    曲线为 ``base * (1 - days / 90) ** 2``：前段下降快、后段趋缓，
    第 90 天归零。锚点缺失或非法时直接返回基线。
    """
    base = _clamp(base if base is not None else INITIAL_REUSE)
    if not anchor:
        return base
    try:
        started = parse_iso(anchor)
    except (TypeError, ValueError):
        return base

    current = now or datetime.now()
    days = max(0.0, (current - started).total_seconds() / _DAY_SECONDS)
    ratio = 1.0 - days / REUSE_DECAY_DAYS
    if ratio <= 0:
        return 0.0
    return round(_clamp(base * ratio * ratio), 6)


def reuse_after_hit(
    base: float, anchor: str, now: datetime | None = None
) -> float:
    """被检索命中后的新基线：先按曲线结算，再加固定增量。"""
    return round(_clamp(effective_reuse(base, anchor, now) + REUSE_HIT_INCREMENT), 6)
