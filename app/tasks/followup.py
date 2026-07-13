"""Stage 4c: follow-ups. Beat checks each sequence step's wait timer; a lead
that replied, bounced, or unsubscribed at ANY point in this campaign is
excluded from every later step, not just the one it hit at.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import LLMAdapter
from app.adapters.llm import AnthropicLLMAdapter
from app.celery_app import celery_app
from app.config import get_settings
from app.db import SessionLocal
from app.models import Campaign, Lead, Message, MessageState, SequenceStep
from app.tasks.generation import generate_and_gate_message

STOPPING_STATES = (MessageState.REPLIED, MessageState.BOUNCED, MessageState.UNSUBSCRIBED)


def _lead_sequence_stopped(db: Session, lead_id: str, campaign_id: str) -> bool:
    stmt = select(Message.id).where(
        Message.lead_id == lead_id, Message.campaign_id == campaign_id, Message.state.in_(STOPPING_STATES)
    )
    return db.execute(stmt).first() is not None


def due_leads_for_step(
    db: Session, campaign: Campaign, step: SequenceStep, prior_step: SequenceStep, now: datetime
) -> list[Lead]:
    stmt = select(Message).where(
        Message.campaign_id == campaign.id,
        Message.sequence_step_id == prior_step.id,
        Message.state == MessageState.SENT,
    )
    candidates = db.execute(stmt).scalars().all()

    due: list[Lead] = []
    for msg in candidates:
        if msg.sent_at is None:
            continue
        if (now - msg.sent_at).days < step.wait_offset_days:
            continue
        if _lead_sequence_stopped(db, msg.lead_id, campaign.id):
            continue
        due.append(msg.lead)
    return due


def process_followups(db: Session, llm_adapter: LLMAdapter, tracking_domain: str, now: datetime | None = None) -> int:
    now = now or datetime.utcnow()
    campaigns = db.execute(select(Campaign).where(Campaign.active.is_(True))).scalars().all()

    generated = 0
    for campaign in campaigns:
        if campaign.sequence is None or len(campaign.sequence.steps) < 2:
            continue
        steps = campaign.sequence.steps  # ordered by step_number
        for i in range(1, len(steps)):
            step, prior_step = steps[i], steps[i - 1]
            for lead in due_leads_for_step(db, campaign, step, prior_step, now):
                generate_and_gate_message(db, lead, campaign, step, llm_adapter, tracking_domain)
                generated += 1
    return generated


@celery_app.task(name="app.tasks.followup.process_followups_task")
def process_followups_task() -> int:
    settings = get_settings()
    llm_adapter = AnthropicLLMAdapter(
        api_key=settings.anthropic_api_key,
        model_default=settings.llm_model_default,
        model_quality=settings.llm_model_quality,
    )
    db = SessionLocal()
    try:
        count = process_followups(db, llm_adapter, settings.tracking_domain)
        db.commit()
        return count
    finally:
        db.close()
