"""Stage 1b: enrichment. dedupe -> email verification -> suppression check
-> deterministic scoring. A lead only reaches `sendable` here; per-campaign
threshold gating happens later, in generation, since the same lead pool can
feed multiple campaigns with different thresholds.
"""
from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.hunter import HunterAdapter
from app.celery_app import celery_app
from app.config import get_settings
from app.db import SessionLocal
from app.models import Lead, LeadState
from app.services.scoring import score_lead
from app.services.suppression import is_suppressed
from app.services.verification import verify_email


def enrich_lead(
    db: Session, lead: Lead, deliverability_fn: Callable[[str], float | None], check_mx: bool = True
) -> Lead:
    if is_suppressed(db, lead.email):
        lead.state = LeadState.SUPPRESSED
        return lead

    status, score = verify_email(lead.email, deliverability_fn, check_mx=check_mx)
    lead.verification_status = status
    lead.verification_score = score

    if lead.verification_status.value != "verified":
        lead.state = LeadState.HOLDING
        return lead

    breakdown = score_lead(lead.title, lead.company_size, score)
    lead.score = breakdown.total
    lead.state = LeadState.SENDABLE
    return lead


def enrich_pending_leads(
    db: Session, deliverability_fn: Callable[[str], float | None], limit: int = 200, check_mx: bool = True
) -> int:
    stmt = select(Lead).where(Lead.state == LeadState.NEW).limit(limit)
    leads = db.execute(stmt).scalars().all()
    for lead in leads:
        enrich_lead(db, lead, deliverability_fn, check_mx=check_mx)
    db.flush()
    return len(leads)


@celery_app.task(name="app.tasks.enrichment.enrich_pending_leads_task")
def enrich_pending_leads_task(limit: int = 200) -> int:
    settings = get_settings()
    hunter = HunterAdapter(api_key=settings.hunter_api_key)
    db = SessionLocal()
    try:
        count = enrich_pending_leads(db, hunter.deliverability_score, limit=limit)
        db.commit()
        return count
    finally:
        db.close()
