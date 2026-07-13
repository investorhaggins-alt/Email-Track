"""Inbox warmup ramp math (design doc Stage 4): new inboxes climb from a low
starting quota to their target quota over a fixed ramp period, so a fresh
inbox never bursts to full volume on day one.
"""
from __future__ import annotations

from datetime import datetime


def compute_ramp_quota(
    days_since_start: int,
    start_quota: int,
    target_quota: int,
    ramp_days: int,
) -> int:
    if ramp_days <= 0:
        return target_quota
    days_since_start = max(0, days_since_start)
    if days_since_start >= ramp_days:
        return target_quota
    fraction = days_since_start / ramp_days
    quota = start_quota + (target_quota - start_quota) * fraction
    return max(start_quota, round(quota))


def get_daily_quota(
    warmup_started_at: datetime,
    start_quota: int,
    target_quota: int,
    ramp_days: int,
    daily_quota_override: int | None = None,
    now: datetime | None = None,
) -> int:
    if daily_quota_override is not None:
        return daily_quota_override
    now = now or datetime.utcnow()
    days_since_start = (now - warmup_started_at).days
    return compute_ramp_quota(days_since_start, start_quota, target_quota, ramp_days)
