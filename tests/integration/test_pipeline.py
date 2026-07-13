"""End-to-end pipeline test with every external adapter mocked/stubbed:
sourcing -> enrichment -> scoring -> generation -> compliance gate -> send.
"""
from datetime import datetime

from app.adapters.hunter import HunterAdapter
from app.adapters.llm import AnthropicLLMAdapter
from app.adapters.smtp_client import InMemorySmtpAdapter
from app.models import Campaign, Inbox, LeadState, Message, MessageState, Sequence, SequenceStep
from app.tasks.enrichment import enrich_pending_leads
from app.tasks.generation import generate_initial_messages_for_campaign
from app.tasks.sending import send_due_messages
from app.tasks.sourcing import fetch_from_apollo

TRACKING_DOMAIN = "track.example.com"


def _make_inbox(db) -> Inbox:
    inbox = Inbox(
        email_address="sender@ourcompany.com",
        smtp_host="smtp.test",
        smtp_username="sender@ourcompany.com",
        smtp_password_env="TEST_SMTP_PW",
        imap_host="imap.test",
        imap_username="sender@ourcompany.com",
        imap_password_env="TEST_IMAP_PW",
        warmup_started_at=datetime.utcnow(),
    )
    db.add(inbox)
    db.flush()
    return inbox


def test_full_pipeline_stub_adapters(db, settings):
    # Stage 1: sourcing (Apollo stub, no API key configured)
    leads = fetch_from_apollo(db, {"industry": "software", "titles": ["VP Sales"]}, limit=3)
    db.commit()
    assert len(leads) == 3

    # Stage 1: enrichment (Hunter stub deliverability). check_mx=False since
    # stub Apollo leads use fake domains with no real DNS records.
    hunter = HunterAdapter(api_key="")
    enriched_count = enrich_pending_leads(db, hunter.deliverability_score, limit=10, check_mx=False)
    db.commit()
    assert enriched_count == 3
    for lead in leads:
        db.refresh(lead)
        assert lead.state in (LeadState.SENDABLE, LeadState.HOLDING)

    sendable = [l for l in leads if l.state == LeadState.SENDABLE]
    assert sendable, "stub deliverability scores should verify at least one lead"

    # Campaign + 2-step sequence
    sequence = Sequence(name="Standard 2-step")
    sequence.steps = [
        SequenceStep(step_number=0, wait_offset_days=0),
        SequenceStep(step_number=1, wait_offset_days=3),
    ]
    db.add(sequence)
    db.flush()

    campaign = Campaign(
        name="Outbound Q3",
        brief="Intro our product",
        cta="Worth 15 minutes this week?",
        physical_address=settings.default_physical_address,
        score_threshold=0,
        sequence_id=sequence.id,
    )
    db.add(campaign)
    db.flush()

    # Stage 2 + 3: generation + compliance gate (LLM stub, no API key)
    llm_adapter = AnthropicLLMAdapter(api_key="")
    messages = generate_initial_messages_for_campaign(db, campaign, llm_adapter, TRACKING_DOMAIN)
    db.commit()

    assert len(messages) == len(sendable)
    for message in messages:
        assert message.state == MessageState.QUEUED, message.block_reason
        assert message.subject
        assert settings.default_physical_address in message.body
        assert "unsubscribe" in message.body.lower()

    # Stage 4: sending (in-memory SMTP)
    inbox = _make_inbox(db)
    smtp_adapter = InMemorySmtpAdapter()
    sent_count = send_due_messages(db, settings, smtp_adapter_factory=lambda ib: smtp_adapter)
    db.commit()

    assert sent_count == len(messages)
    assert len(smtp_adapter.sent) == len(messages)
    for message in messages:
        db.refresh(message)
        assert message.state == MessageState.SENT
        assert message.sent_at is not None

    db.refresh(inbox)
    assert inbox.sent_today == len(messages)
    assert inbox.total_sent == len(messages)


def test_warmup_quota_caps_sends_on_new_inbox(db, settings):
    leads = fetch_from_apollo(db, {"industry": "software"}, limit=5)
    hunter = HunterAdapter(api_key="")
    enrich_pending_leads(db, hunter.deliverability_score, limit=10, check_mx=False)
    db.commit()

    sequence = Sequence(name="Single step")
    sequence.steps = [SequenceStep(step_number=0, wait_offset_days=0)]
    db.add(sequence)
    db.flush()

    campaign = Campaign(
        name="Warmup test",
        brief="brief",
        cta="cta",
        physical_address=settings.default_physical_address,
        score_threshold=0,
        sequence_id=sequence.id,
    )
    db.add(campaign)
    db.flush()

    llm_adapter = AnthropicLLMAdapter(api_key="")
    generate_initial_messages_for_campaign(db, campaign, llm_adapter, TRACKING_DOMAIN)
    db.commit()

    queued_count = db.query(Message).filter(Message.state == MessageState.QUEUED).count()
    assert queued_count >= 3

    inbox = _make_inbox(db)
    inbox.daily_quota_override = 2  # simulate a brand-new inbox capped low by warmup ramp
    db.flush()

    smtp_adapter = InMemorySmtpAdapter()
    sent_count = send_due_messages(db, settings, smtp_adapter_factory=lambda ib: smtp_adapter)
    db.commit()

    assert sent_count == 2  # capped by quota even though more messages were queued
