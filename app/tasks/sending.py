"""Stage 4a: sending. Enforces warmup ramp, daily quota, rotation across
inboxes, a suppression re-check immediately before each send, and a circuit
breaker that auto-pauses an inbox whose bounce/complaint rate breaches
threshold. A repeatedly-failing inbox (SMTP errors, not bounces) is also
auto-paused rather than retried forever.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import SmtpAdapter
from app.adapters.smtp_client import SmtpEmailAdapter
from app.celery_app import celery_app
from app.config import Settings, get_settings
from app.db import SessionLocal
from app.models import Event, EventType, Inbox, Message, MessageState
from app.services.suppression import is_suppressed
from app.services.warmup import get_daily_quota

CONSECUTIVE_FAILURE_LIMIT = 5


def default_smtp_adapter_factory(inbox: Inbox, message_id_domain: str) -> SmtpAdapter:
    return SmtpEmailAdapter(
        host=inbox.smtp_host,
        port=inbox.smtp_port,
        username=inbox.smtp_username,
        password=os.environ.get(inbox.smtp_password_env, ""),
        message_id_domain=message_id_domain,
    )


def _reset_daily_counter_if_needed(inbox: Inbox, today: str) -> None:
    if inbox.sent_today_date != today:
        inbox.sent_today = 0
        inbox.sent_today_date = today


def check_circuit_breaker(inbox: Inbox, settings: Settings) -> bool:
    """Returns True (and pauses the inbox) if bounce/complaint rate breaches
    threshold once enough volume has gone out to make the rate meaningful.
    """
    if inbox.total_sent < settings.circuit_breaker_min_sends:
        return False

    bounce_rate = inbox.total_bounced / inbox.total_sent
    complaint_rate = inbox.total_complaints / inbox.total_sent

    if bounce_rate > settings.bounce_rate_circuit_breaker:
        inbox.paused = True
        inbox.paused_reason = f"circuit breaker: bounce rate {bounce_rate:.2%} exceeded threshold"
        return True
    if complaint_rate > settings.complaint_rate_circuit_breaker:
        inbox.paused = True
        inbox.paused_reason = f"circuit breaker: complaint rate {complaint_rate:.2%} exceeded threshold"
        return True
    return False


def send_for_inbox(
    db: Session,
    inbox: Inbox,
    smtp_adapter: SmtpAdapter,
    settings: Settings,
    now: datetime,
) -> int:
    today = now.date().isoformat()
    _reset_daily_counter_if_needed(inbox, today)

    quota = get_daily_quota(
        inbox.warmup_started_at,
        settings.warmup_start_quota,
        settings.warmup_target_quota,
        settings.warmup_ramp_days,
        inbox.daily_quota_override,
        now,
    )
    remaining = quota - inbox.sent_today
    if remaining <= 0:
        return 0

    stmt = (
        select(Message)
        .where(Message.state == MessageState.QUEUED, Message.inbox_id.is_(None))
        .order_by(Message.created_at)
        .limit(remaining)
    )
    messages = db.execute(stmt).scalars().all()

    sent_count = 0
    for message in messages:
        if inbox.paused:
            break

        lead = message.lead
        if is_suppressed(db, lead.email):
            message.state = MessageState.BLOCKED
            message.block_reason = "suppressed before send (re-checked at send time)"
            db.add(Event(message_id=message.id, lead_id=lead.id, event_type=EventType.BLOCKED, payload={}))
            continue

        result = smtp_adapter.send(
            inbox.email_address, lead.email, message.subject, message.body, tracking_token=message.tracking_token
        )
        message.inbox_id = inbox.id

        if result.success:
            message.state = MessageState.SENT
            message.sent_at = now
            inbox.sent_today += 1
            inbox.total_sent += 1
            inbox.consecutive_send_failures = 0
            sent_count += 1
            db.add(Event(message_id=message.id, lead_id=lead.id, inbox_id=inbox.id, event_type=EventType.SENT, payload={}))
            check_circuit_breaker(inbox, settings)
        else:
            inbox.consecutive_send_failures += 1
            message.inbox_id = None  # leave unassigned so it's retried on another cycle/inbox
            if inbox.consecutive_send_failures >= CONSECUTIVE_FAILURE_LIMIT:
                inbox.paused = True
                inbox.paused_reason = f"repeated SMTP failures: {result.error}"
                db.add(Event(inbox_id=inbox.id, event_type=EventType.INBOX_PAUSED, payload={"reason": inbox.paused_reason}))

    return sent_count


def send_due_messages(
    db: Session,
    settings: Settings,
    smtp_adapter_factory: Callable[[Inbox], SmtpAdapter],
    now: datetime | None = None,
) -> int:
    now = now or datetime.utcnow()
    inboxes = db.execute(select(Inbox).where(Inbox.paused.is_(False))).scalars().all()

    total_sent = 0
    for inbox in inboxes:
        adapter = smtp_adapter_factory(inbox)
        total_sent += send_for_inbox(db, inbox, adapter, settings, now)

    db.flush()
    return total_sent


@celery_app.task(name="app.tasks.sending.send_due_messages_task")
def send_due_messages_task() -> int:
    settings = get_settings()
    db = SessionLocal()
    try:
        count = send_due_messages(
            db,
            settings,
            lambda inbox: default_smtp_adapter_factory(inbox, settings.tracking_domain),
        )
        db.commit()
        return count
    finally:
        db.close()
