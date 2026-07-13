"""Safety tests: prove a suppressed/unverified lead can never reach `sent`,
and prove the circuit breaker pauses an inbox on threshold breach.
"""
from datetime import datetime

from app.adapters.llm import AnthropicLLMAdapter
from app.adapters.smtp_client import InMemorySmtpAdapter
from app.models import Campaign, Inbox, Lead, LeadState, Message, MessageState, VerificationStatus
from app.services.suppression import add_suppression
from app.tasks.enrichment import enrich_lead
from app.tasks.generation import generate_and_gate_message
from app.tasks.sending import check_circuit_breaker, send_due_messages

TRACKING_DOMAIN = "track.example.com"


def _make_campaign(db, settings, **overrides) -> Campaign:
    defaults = dict(
        name="Safety Test Campaign", brief="brief", cta="cta",
        physical_address=settings.default_physical_address, score_threshold=0, active=True,
    )
    defaults.update(overrides)
    campaign = Campaign(**defaults)
    db.add(campaign)
    db.flush()
    return campaign


def _make_inbox(db, **overrides) -> Inbox:
    defaults = dict(
        email_address="sender@ourcompany.com", smtp_host="smtp.test", smtp_username="sender@ourcompany.com",
        smtp_password_env="X", imap_host="imap.test", imap_username="sender@ourcompany.com",
        imap_password_env="Y", warmup_started_at=datetime.utcnow(), daily_quota_override=1000,
    )
    defaults.update(overrides)
    inbox = Inbox(**defaults)
    db.add(inbox)
    db.flush()
    return inbox


def test_unverified_lead_never_becomes_sendable(db):
    lead = Lead(email="unknown@example.com", state=LeadState.NEW)
    db.add(lead)
    db.flush()

    enrich_lead(db, lead, deliverability_fn=lambda e: None)  # verification API unreachable/unknown

    assert lead.verification_status == VerificationStatus.UNVERIFIED
    assert lead.state == LeadState.HOLDING
    assert lead.state != LeadState.SENDABLE


def test_invalid_email_never_becomes_sendable(db):
    lead = Lead(email="bounce-prone@example.com", state=LeadState.NEW)
    db.add(lead)
    db.flush()

    enrich_lead(db, lead, deliverability_fn=lambda e: 0.05)  # low confidence

    assert lead.verification_status == VerificationStatus.INVALID
    assert lead.state == LeadState.HOLDING


def test_suppressed_lead_never_generates_a_queued_message(db, settings):
    lead = Lead(email="suppressed@example.com", state=LeadState.SENDABLE, score=90)
    db.add(lead)
    db.flush()
    add_suppression(db, lead.email, reason="manual", source="manual")

    campaign = _make_campaign(db, settings)
    llm_adapter = AnthropicLLMAdapter(api_key="")

    message = generate_and_gate_message(db, lead, campaign, None, llm_adapter, TRACKING_DOMAIN)

    assert message.state == MessageState.BLOCKED
    assert "suppression" in message.block_reason
    assert message.state != MessageState.QUEUED
    assert message.state != MessageState.SENT


def test_suppression_added_after_generation_blocks_at_send_time(db, settings):
    """A lead can be suppressed (bounce/complaint/unsubscribe) in the window
    between generation and the scheduled send — the send-time re-check must
    still catch it.
    """
    lead = Lead(email="late-suppress@example.com", state=LeadState.SENDABLE, score=90)
    db.add(lead)
    db.flush()

    campaign = _make_campaign(db, settings)
    llm_adapter = AnthropicLLMAdapter(api_key="")
    message = generate_and_gate_message(db, lead, campaign, None, llm_adapter, TRACKING_DOMAIN)
    db.commit()
    assert message.state == MessageState.QUEUED  # clean at generation time

    add_suppression(db, lead.email, reason="bounce", source="bounce")  # suppressed afterward

    inbox = _make_inbox(db)
    smtp_adapter = InMemorySmtpAdapter()
    send_due_messages(db, settings, smtp_adapter_factory=lambda ib: smtp_adapter)
    db.commit()

    db.refresh(message)
    assert message.state == MessageState.BLOCKED
    assert message.state != MessageState.SENT
    assert len(smtp_adapter.sent) == 0


def test_circuit_breaker_pauses_inbox_on_bounce_rate_breach(db, settings):
    inbox = _make_inbox(db)
    inbox.total_sent = 100
    inbox.total_bounced = 10  # 10% > 5% threshold

    tripped = check_circuit_breaker(inbox, settings)

    assert tripped is True
    assert inbox.paused is True
    assert "bounce rate" in inbox.paused_reason


def test_circuit_breaker_ignores_small_sample_sizes(db, settings):
    inbox = _make_inbox(db)
    inbox.total_sent = 5  # below circuit_breaker_min_sends
    inbox.total_bounced = 5  # 100% bounce, but sample too small to judge

    tripped = check_circuit_breaker(inbox, settings)

    assert tripped is False
    assert inbox.paused is False


def test_paused_inbox_sends_nothing(db, settings):
    lead = Lead(email="normal@example.com", state=LeadState.SENDABLE, score=90)
    db.add(lead)
    db.flush()

    campaign = _make_campaign(db, settings)
    llm_adapter = AnthropicLLMAdapter(api_key="")
    generate_and_gate_message(db, lead, campaign, None, llm_adapter, TRACKING_DOMAIN)
    db.commit()

    inbox = _make_inbox(db, paused=True, paused_reason="circuit breaker previously tripped")
    smtp_adapter = InMemorySmtpAdapter()
    sent_count = send_due_messages(db, settings, smtp_adapter_factory=lambda ib: smtp_adapter)

    assert sent_count == 0
    assert len(smtp_adapter.sent) == 0
