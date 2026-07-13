from datetime import datetime, timedelta

from app.services.warmup import compute_ramp_quota, get_daily_quota


def test_ramp_starts_at_start_quota():
    assert compute_ramp_quota(0, start_quota=10, target_quota=150, ramp_days=21) == 10


def test_ramp_reaches_target_at_end():
    assert compute_ramp_quota(21, start_quota=10, target_quota=150, ramp_days=21) == 150
    assert compute_ramp_quota(100, start_quota=10, target_quota=150, ramp_days=21) == 150


def test_ramp_climbs_monotonically():
    values = [compute_ramp_quota(d, 10, 150, 21) for d in range(0, 22)]
    assert values == sorted(values)


def test_ramp_negative_days_clamped_to_start():
    assert compute_ramp_quota(-5, start_quota=10, target_quota=150, ramp_days=21) == 10


def test_get_daily_quota_uses_override():
    now = datetime.utcnow()
    quota = get_daily_quota(now, start_quota=10, target_quota=150, ramp_days=21, daily_quota_override=42, now=now)
    assert quota == 42


def test_get_daily_quota_midway():
    now = datetime.utcnow()
    started = now - timedelta(days=10)
    quota = get_daily_quota(started, start_quota=10, target_quota=150, ramp_days=21, now=now)
    assert 10 < quota < 150
