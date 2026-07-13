import pytest

from app.models import Campaign, Lead, LeadState, Message, MessageState
from app.services.compliance import check_compliance, is_region_allowed
from app.services.suppression import add_suppression
from app.services.tracking_links import build_unsubscribe_url

TRACKING_DOMAIN = "track.example.com"
ADDRESS = "123 Example St, Suite 100, Austin, TX 78701"


def _make_lead(db, email="lead@acme.com") -> Lead:
    lead = Lead(email=email, state=LeadState.SENDABLE, score=80)
    db.add(lead)
    db.flush()
    return lead


def _make_campaign(db, **overrides) -> Campaign:
    defaults = dict(name="Q3 Outbound", brief="brief", cta="chat?", physical_address=ADDRESS, active=True)
    defaults.update(overrides)
    campaign = Campaign(**defaults)
    db.add(campaign)
    db.flush()
    return campaign


def _compliant_body(token: str) -> str:
    return f"Hi there,\n\nBody copy.\n\n---\n{ADDRESS}\nUnsubscribe: {build_unsubscribe_url(TRACKING_DOMAIN, token)}"


def test_passes_when_all_checks_satisfied(db):
    lead = _make_lead(db)
    campaign = _make_campaign(db)
    token = "tok-1"
    result = check_compliance(db, lead, campaign, "Quick idea", _compliant_body(token), token, TRACKING_DOMAIN)
    assert result.passed is True
    assert result.reasons == []


def test_fails_when_physical_address_missing(db):
    lead = _make_lead(db)
    campaign = _make_campaign(db)
    token = "tok-2"
    body = f"Hi there,\n\nBody.\n\nUnsubscribe: {build_unsubscribe_url(TRACKING_DOMAIN, token)}"
    result = check_compliance(db, lead, campaign, "Subject", body, token, TRACKING_DOMAIN)
    assert result.passed is False
    assert any("physical mailing address" in r for r in result.reasons)


def test_fails_when_unsubscribe_link_missing(db):
    lead = _make_lead(db)
    campaign = _make_campaign(db)
    token = "tok-3"
    body = f"Hi there,\n\nBody.\n\n{ADDRESS}"
    result = check_compliance(db, lead, campaign, "Subject", body, token, TRACKING_DOMAIN)
    assert result.passed is False
    assert any("unsubscribe" in r for r in result.reasons)


def test_fails_when_recipient_suppressed(db):
    lead = _make_lead(db, email="suppressed@acme.com")
    add_suppression(db, lead.email, reason="bounce", source="bounce")
    campaign = _make_campaign(db)
    token = "tok-4"
    result = check_compliance(db, lead, campaign, "Subject", _compliant_body(token), token, TRACKING_DOMAIN)
    assert result.passed is False
    assert any("suppression" in r for r in result.reasons)


def test_fails_on_spam_trigger_phrase(db):
    lead = _make_lead(db)
    campaign = _make_campaign(db)
    token = "tok-5"
    body = _compliant_body(token) + "\n\nAct now for 100% free access!"
    result = check_compliance(db, lead, campaign, "Subject", body, token, TRACKING_DOMAIN)
    assert result.passed is False
    assert any("spam trigger" in r for r in result.reasons)


def test_fails_on_frequency_cap_violation(db):
    lead = _make_lead(db)
    other_campaign = _make_campaign(db, name="Other Campaign")
    db.add(Message(lead_id=lead.id, campaign_id=other_campaign.id, state=MessageState.QUEUED, tracking_token="other-1"))
    db.flush()

    campaign = _make_campaign(db, name="This Campaign")
    token = "tok-6"
    result = check_compliance(db, lead, campaign, "Subject", _compliant_body(token), token, TRACKING_DOMAIN)
    assert result.passed is False
    assert any("frequency cap" in r for r in result.reasons)


def test_region_filter_none_allows_all(db):
    lead = _make_lead(db)
    lead.region = "EU"
    campaign = _make_campaign(db, region_filter=None)
    assert is_region_allowed(lead, campaign) is True


def test_region_filter_blocks_disallowed_region(db):
    lead = _make_lead(db)
    lead.region = "EU"
    campaign = _make_campaign(db, region_filter=["US"])
    assert is_region_allowed(lead, campaign) is False


def test_region_filter_allows_matching_region(db):
    lead = _make_lead(db)
    lead.region = "US"
    campaign = _make_campaign(db, region_filter=["US"])
    assert is_region_allowed(lead, campaign) is True
