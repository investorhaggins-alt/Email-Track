"""Stage 2 + Stage 3: per-lead LLM copy generation, then the compliance gate.
Every message passes through both before it can ever reach `queued`.

Generated output is cached per (lead, campaign, sequence_step) — a retry of
this task never re-bills the LLM for a message that already exists in a
non-blocked state.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.base import LLMAdapter
from app.adapters.llm import AnthropicLLMAdapter
from app.celery_app import celery_app
from app.config import get_settings
from app.db import SessionLocal
from app.models import Campaign, Lead, LeadState, Message, MessageState, SequenceStep
from app.schemas import GeneratedEmailSchema
from app.services.compliance import check_compliance, is_region_allowed
from app.services.tracking_links import build_unsubscribe_url

MAX_GENERATION_ATTEMPTS = 2


def _find_cached_message(
    db: Session, lead: Lead, campaign: Campaign, sequence_step: SequenceStep | None
) -> Message | None:
    step_id = sequence_step.id if sequence_step else None
    stmt = select(Message).where(
        Message.lead_id == lead.id,
        Message.campaign_id == campaign.id,
        Message.sequence_step_id == step_id,
        Message.state != MessageState.BLOCKED,
    )
    return db.execute(stmt).scalar_one_or_none()


def _build_prompt(
    lead: Lead, campaign: Campaign, tracking_token: str, tracking_domain: str, is_followup: bool, prior_subject: str | None
) -> dict:
    hook_bits = [b for b in (lead.title, lead.company, lead.industry) if b]
    hook = f"{lead.title or 'your team'} at {lead.company or 'your company'}" if hook_bits else None
    return {
        "lead": {
            "first_name": lead.first_name,
            "last_name": lead.last_name,
            "title": lead.title,
            "company": lead.company,
            "industry": lead.industry,
        },
        "campaign": {
            "brief": campaign.brief,
            "tone": campaign.tone,
            "cta": campaign.cta,
            "offer": campaign.offer or "",
            "sender_name": "The Team",
        },
        "personalization_hook": hook,
        "physical_address": campaign.physical_address,
        "unsubscribe_url": build_unsubscribe_url(tracking_domain, tracking_token),
        "is_followup": is_followup,
        "prior_subject": prior_subject,
    }


def generate_and_gate_message(
    db: Session,
    lead: Lead,
    campaign: Campaign,
    sequence_step: SequenceStep | None,
    llm_adapter: LLMAdapter,
    tracking_domain: str,
) -> Message:
    cached = _find_cached_message(db, lead, campaign, sequence_step)
    if cached is not None:
        return cached

    is_followup = bool(sequence_step and sequence_step.step_number > 0)
    prior_subject = None
    if is_followup:
        prior_stmt = (
            select(Message.subject)
            .where(Message.lead_id == lead.id, Message.campaign_id == campaign.id, Message.subject.is_not(None))
            .order_by(Message.created_at.desc())
        )
        prior_subject = db.execute(prior_stmt).scalars().first()

    tracking_token = str(uuid.uuid4())
    prompt = _build_prompt(lead, campaign, tracking_token, tracking_domain, is_followup, prior_subject)

    message = Message(
        lead_id=lead.id,
        campaign_id=campaign.id,
        sequence_step_id=sequence_step.id if sequence_step else None,
        tracking_token=tracking_token,
        state=MessageState.DRAFT,
    )

    subject = body = None
    model_used = None
    for attempt in range(1, MAX_GENERATION_ATTEMPTS + 1):
        message.generation_attempts = attempt
        use_quality_model = attempt > 1
        generated = llm_adapter.generate_email(prompt, use_quality_model=use_quality_model)
        try:
            validated = GeneratedEmailSchema.model_validate(
                {"subject": generated.subject, "body": generated.body}
            )
            subject, body, model_used = validated.subject, validated.body, generated.model_used
            break
        except Exception:  # noqa: BLE001 - any schema failure triggers a retry, then block
            continue

    if subject is None:
        message.state = MessageState.BLOCKED
        message.block_reason = "LLM output failed schema validation after retry"
        db.add(message)
        db.flush()
        return message

    message.subject = subject
    message.body = body
    message.llm_model_used = model_used

    result = check_compliance(
        db, lead, campaign, subject, body, tracking_token, tracking_domain, is_followup=is_followup
    )
    if result.passed:
        message.state = MessageState.QUEUED
    else:
        message.state = MessageState.BLOCKED
        message.block_reason = "; ".join(result.reasons)

    db.add(message)
    db.flush()
    return message


def select_eligible_leads_for_campaign(db: Session, campaign: Campaign, limit: int = 200) -> list[Lead]:
    stmt = select(Lead).where(Lead.state == LeadState.SENDABLE, Lead.score >= campaign.score_threshold).limit(limit)
    leads = db.execute(stmt).scalars().all()
    return [lead for lead in leads if is_region_allowed(lead, campaign)]


def generate_initial_messages_for_campaign(
    db: Session, campaign: Campaign, llm_adapter: LLMAdapter, tracking_domain: str, limit: int = 200
) -> list[Message]:
    initial_step = None
    if campaign.sequence is not None and campaign.sequence.steps:
        initial_step = campaign.sequence.steps[0]

    leads = select_eligible_leads_for_campaign(db, campaign, limit=limit)
    messages = []
    for lead in leads:
        if _find_cached_message(db, lead, campaign, initial_step) is not None:
            continue
        messages.append(generate_and_gate_message(db, lead, campaign, initial_step, llm_adapter, tracking_domain))
    return messages


@celery_app.task(name="app.tasks.generation.generate_initial_messages_for_campaign_task")
def generate_initial_messages_for_campaign_task(campaign_id: str, limit: int = 200) -> int:
    settings = get_settings()
    llm_adapter = AnthropicLLMAdapter(
        api_key=settings.anthropic_api_key,
        model_default=settings.llm_model_default,
        model_quality=settings.llm_model_quality,
    )
    db = SessionLocal()
    try:
        campaign = db.get(Campaign, campaign_id)
        if campaign is None or not campaign.active:
            return 0
        messages = generate_initial_messages_for_campaign(db, campaign, llm_adapter, settings.tracking_domain, limit)
        db.commit()
        return len(messages)
    finally:
        db.close()
