"""SPEC-051：事件复用度衰减曲线（L0）。"""

from datetime import datetime, timedelta

from src.memory import reuse


def test_reuse_starts_at_initial_value():
    assert reuse.effective_reuse(reuse.INITIAL_REUSE, "") == reuse.INITIAL_REUSE


def test_reuse_decays_fast_then_slow_and_reaches_zero_at_90_days():
    now = datetime(2026, 11, 30, 12, 0, 0)
    values = [
        reuse.effective_reuse(0.6, (now - timedelta(days=day)).isoformat(), now=now)
        for day in (0, 30, 45, 60, 90)
    ]

    assert values[0] == 0.6
    assert values[1] == 0.266667
    assert values[2] == 0.15
    assert values[3] == 0.066667
    assert values[4] == 0.0
    assert values == sorted(values, reverse=True)


def test_reuse_hit_adds_increment_and_caps_at_one():
    now = datetime(2026, 11, 30, 12, 0, 0)
    assert reuse.reuse_after_hit(0.6, now.isoformat(), now=now) == 0.7
    assert reuse.reuse_after_hit(0.98, now.isoformat(), now=now) == 1.0
