"""Compliance gate (design doc Stage 3). Every generated email must pass ALL
checks before it can be queued for sending. Failing any check is a hard
`blocked` — there is no partial pass and no override path in this module.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Campaign, Lead, Message, MessageState
from app.services import spam_lint
from app.services.suppression import is_suppressed
from app.services.tracking_links import build_unsubscribe_url

ACTIVE_MESSAGE_STATES = (MessageState.QUEUED, MessageState.SENT)


@dataclass
class ComplianceResult:
    passed: bool
    reasons: list[str] = field(default_factory=list)


def _physical_address_present(body: str, physical_address: str) -> bool:
    if not physical_address or not physical_address.strip():
        return False
    return physical_address.strip().lower() in body.lower()


def _unsubscribe_link_present(body: str, tracking_domain: str, tracking_token: str) -> bool:
    expected_url = build_unsubscribe_url(tracking_domain, tracking_token)
    return expected_url.lower() in body.lower()


def _frequency_cap_violated(db: Session, lead: Lead, campaign: Campaign) -> bool:
    stmt = (
        select(Message.id)
        .join(Campaign, Message.campaign_id == Campaign.id)
        .where(
            Message.lead_id == lead.id,
            Message.campaign_id != campaign.id,
            Campaign.active.is_(True),
            Message.state.in_(ACTIVE_MESSAGE_STATES),
        )
    )
    return db.execute(stmt).first() is not None


def is_region_allowed(lead: Lead, campaign: Campaign) -> bool:
    """Per-campaign region allow-list (GDPR/CASL support, design doc notes).
    No filter configured means no restriction — operator is responsible for
    jurisdiction targeting, per the design doc's compliance notes.
    """
    if not campaign.region_filter:
        return True
    lead_region = (lead.region or lead.country or "").upper()
    allowed = {r.upper() for r in campaign.region_filter}
    return lead_region in allowed


def check_compliance(
    db: Session,
    lead: Lead,
    campaign: Campaign,
    subject: str,
    body: str,
    tracking_token: str,
    tracking_domain: str,
    is_followup: bool = False,
) -> ComplianceResult:
    reasons: list[str] = []

    if not _physical_address_present(body, campaign.physical_address):
        reasons.append("physical mailing address missing from email body (CAN-SPAM)")

    if not _unsubscribe_link_present(body, tracking_domain, tracking_token):
        reasons.append("working unique unsubscribe link missing from email body")

    if is_suppressed(db, lead.email):
        reasons.append("recipient is on the suppression list")

    spam_issues = spam_lint.lint_message(subject, body, is_followup=is_followup)
    reasons.extend(spam_issues)

    if _frequency_cap_violated(db, lead, campaign):
        reasons.append("lead is already active in another active campaign (frequency cap)")

    return ComplianceResult(passed=len(reasons) == 0, reasons=reasons)
