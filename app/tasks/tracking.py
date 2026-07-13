"""Stage 4b: reply/bounce tracking. Polls each inbox's IMAP, classifies
inbound mail, and updates lead/message state accordingly:
  - genuine reply    -> message REPLIED (sequence stops advancing for this lead)
  - auto-reply/OOO   -> logged only, no suppression
  - bounce           -> immediate suppression + circuit breaker check
  - unsubscribe      -> immediate suppression
"""
from __future__ import annotations

import os
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import ImapAdapter, InboundClassification
from app.adapters.imap_client import ImapPollerAdapter
from app.celery_app import celery_app
from app.config import Settings, get_settings
from app.db import SessionLocal
from app.models import Event, EventType, Inbox, Lead, LeadState, Message, MessageState
from app.services.suppression import add_suppression
from app.tasks.sending import check_circuit_breaker


def default_imap_adapter_factory(inbox: Inbox) -> ImapAdapter:
    return ImapPollerAdapter(
        host=inbox.imap_host,
        port=inbox.imap_port,
        username=inbox.imap_username,
        password=os.environ.get(inbox.imap_password_env, ""),
    )


def _find_message(db: Session, classification: InboundClassification) -> Message | None:
    if classification.in_reply_to_token:
        stmt = select(Message).where(Message.tracking_token == classification.in_reply_to_token)
        msg = db.execute(stmt).scalar_one_or_none()
        if msg is not None:
            return msg
    stmt = (
        select(Message)
        .join(Lead, Message.lead_id == Lead.id)
        .where(Lead.email == classification.from_address.strip().lower(), Message.state == MessageState.SENT)
        .order_by(Message.sent_at.desc())
    )
    return db.execute(stmt).scalar_one_or_none()


def process_inbound_event(db: Session, inbox: Inbox, classification: InboundClassification) -> None:
    message = _find_message(db, classification)
    lead = message.lead if message else None

    if classification.kind == "bounce":
        if lead:
            add_suppression(db, lead.email, reason="bounce", source="bounce")
            lead.state = LeadState.SUPPRESSED
        if message:
            message.state = MessageState.BOUNCED
        inbox.total_bounced += 1
        db.add(Event(message_id=message.id if message else None, lead_id=lead.id if lead else None,
                      inbox_id=inbox.id, event_type=EventType.BOUNCE, payload={}))
        check_circuit_breaker(inbox, get_settings())

    elif classification.kind == "unsubscribe":
        if lead:
            add_suppression(db, lead.email, reason="unsubscribe (reply)", source="unsubscribe_reply")
            lead.state = LeadState.SUPPRESSED
        if message:
            message.state = MessageState.UNSUBSCRIBED
        db.add(Event(message_id=message.id if message else None, lead_id=lead.id if lead else None,
                      inbox_id=inbox.id, event_type=EventType.UNSUBSCRIBE, payload={}))

    elif classification.kind == "auto_reply":
        db.add(Event(message_id=message.id if message else None, lead_id=lead.id if lead else None,
                      inbox_id=inbox.id, event_type=EventType.AUTO_REPLY, payload={"subject": classification.raw_subject}))

    else:  # genuine reply
        if message:
            message.state = MessageState.REPLIED
        db.add(Event(message_id=message.id if message else None, lead_id=lead.id if lead else None,
                      inbox_id=inbox.id, event_type=EventType.REPLY, payload={"subject": classification.raw_subject}))


def poll_inbox(db: Session, inbox: Inbox, imap_adapter: ImapAdapter) -> int:
    classifications = imap_adapter.fetch_new_inbound()
    for classification in classifications:
        process_inbound_event(db, inbox, classification)
    db.flush()
    return len(classifications)


def poll_all_inboxes(db: Session, imap_adapter_factory: Callable[[Inbox], ImapAdapter], settings: Settings) -> int:
    inboxes = db.execute(select(Inbox).where(Inbox.paused.is_(False))).scalars().all()
    total = 0
    for inbox in inboxes:
        total += poll_inbox(db, inbox, imap_adapter_factory(inbox))
    return total


@celery_app.task(name="app.tasks.tracking.poll_all_inboxes_task")
def poll_all_inboxes_task() -> int:
    settings = get_settings()
    db = SessionLocal()
    try:
        count = poll_all_inboxes(db, default_imap_adapter_factory, settings)
        db.commit()
        return count
    finally:
        db.close()
