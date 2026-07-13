from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class VerificationStatus(str, enum.Enum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    INVALID = "invalid"


class LeadState(str, enum.Enum):
    NEW = "new"
    ENRICHING = "enriching"
    HOLDING = "holding"  # unverified / failed verification, never sent to
    SCORED = "scored"
    SENDABLE = "sendable"
    SUPPRESSED = "suppressed"


class MessageState(str, enum.Enum):
    DRAFT = "draft"
    BLOCKED = "blocked"
    QUEUED = "queued"
    SENT = "sent"
    REPLIED = "replied"
    BOUNCED = "bounced"
    UNSUBSCRIBED = "unsubscribed"


class EventType(str, enum.Enum):
    OPEN = "open"
    CLICK = "click"
    REPLY = "reply"
    BOUNCE = "bounce"
    COMPLAINT = "complaint"
    UNSUBSCRIBE = "unsubscribe"
    SENT = "sent"
    BLOCKED = "blocked"
    AUTO_REPLY = "auto_reply"
    STATE_TRANSITION = "state_transition"
    INBOX_PAUSED = "inbox_paused"


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String, unique=True, index=True, nullable=False)
    first_name: Mapped[str | None] = mapped_column(String, nullable=True)
    last_name: Mapped[str | None] = mapped_column(String, nullable=True)
    title: Mapped[str | None] = mapped_column(String, nullable=True)
    company: Mapped[str | None] = mapped_column(String, nullable=True)
    company_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    industry: Mapped[str | None] = mapped_column(String, nullable=True)
    country: Mapped[str | None] = mapped_column(String, nullable=True)
    region: Mapped[str | None] = mapped_column(String, nullable=True)  # e.g. "EU", "CA", "US"

    source: Mapped[str] = mapped_column(String, nullable=False, default="csv")
    raw_data: Mapped[dict] = mapped_column(JSON, default=dict)

    verification_status: Mapped[VerificationStatus] = mapped_column(
        Enum(VerificationStatus, native_enum=False), default=VerificationStatus.UNVERIFIED
    )
    verification_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    state: Mapped[LeadState] = mapped_column(Enum(LeadState, native_enum=False), default=LeadState.NEW)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    messages: Mapped[list[Message]] = relationship(back_populates="lead")

    @property
    def is_sendable(self) -> bool:
        return (
            self.state == LeadState.SENDABLE
            and self.verification_status == VerificationStatus.VERIFIED
        )


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, nullable=False)
    brief: Mapped[str] = mapped_column(Text, nullable=False)
    tone: Mapped[str] = mapped_column(String, default="professional")
    cta: Mapped[str] = mapped_column(String, nullable=False)
    offer: Mapped[str | None] = mapped_column(Text, nullable=True)

    score_threshold: Mapped[int] = mapped_column(Integer, default=60)
    physical_address: Mapped[str] = mapped_column(String, nullable=False)

    # allow-list of regions/countries this campaign may target, e.g. ["US"]
    # empty/None means no restriction (operator responsibility to configure).
    region_filter: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    sequence_id: Mapped[str | None] = mapped_column(ForeignKey("sequences.id"), nullable=True)
    sequence: Mapped[Sequence | None] = relationship(back_populates="campaigns")

    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    messages: Mapped[list[Message]] = relationship(back_populates="campaign")


class Sequence(Base):
    __tablename__ = "sequences"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String, nullable=False)

    steps: Mapped[list[SequenceStep]] = relationship(
        back_populates="sequence", order_by="SequenceStep.step_number", cascade="all, delete-orphan"
    )
    campaigns: Mapped[list[Campaign]] = relationship(back_populates="sequence")


class SequenceStep(Base):
    __tablename__ = "sequence_steps"
    __table_args__ = (UniqueConstraint("sequence_id", "step_number", name="uq_sequence_step_number"),)

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    sequence_id: Mapped[str] = mapped_column(ForeignKey("sequences.id"), nullable=False)
    sequence: Mapped[Sequence] = relationship(back_populates="steps")

    step_number: Mapped[int] = mapped_column(Integer, nullable=False)  # 0 = initial email
    wait_offset_days: Mapped[int] = mapped_column(Integer, default=0)  # days after previous step


class Inbox(Base):
    __tablename__ = "inboxes"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    email_address: Mapped[str] = mapped_column(String, unique=True, nullable=False)

    smtp_host: Mapped[str] = mapped_column(String, nullable=False)
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    smtp_username: Mapped[str] = mapped_column(String, nullable=False)
    smtp_password_env: Mapped[str] = mapped_column(String, nullable=False)  # name of env var holding secret

    imap_host: Mapped[str] = mapped_column(String, nullable=False)
    imap_port: Mapped[int] = mapped_column(Integer, default=993)
    imap_username: Mapped[str] = mapped_column(String, nullable=False)
    imap_password_env: Mapped[str] = mapped_column(String, nullable=False)

    warmup_started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    daily_quota_override: Mapped[int | None] = mapped_column(Integer, nullable=True)

    sent_today: Mapped[int] = mapped_column(Integer, default=0)
    sent_today_date: Mapped[str | None] = mapped_column(String, nullable=True)  # ISO date, resets counter

    total_sent: Mapped[int] = mapped_column(Integer, default=0)
    total_bounced: Mapped[int] = mapped_column(Integer, default=0)
    total_complaints: Mapped[int] = mapped_column(Integer, default=0)
    consecutive_send_failures: Mapped[int] = mapped_column(Integer, default=0)

    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    paused_reason: Mapped[str | None] = mapped_column(String, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)

    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"), nullable=False)
    lead: Mapped[Lead] = relationship(back_populates="messages")

    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), nullable=False)
    campaign: Mapped[Campaign] = relationship(back_populates="messages")

    sequence_step_id: Mapped[str | None] = mapped_column(ForeignKey("sequence_steps.id"), nullable=True)
    inbox_id: Mapped[str | None] = mapped_column(ForeignKey("inboxes.id"), nullable=True)

    subject: Mapped[str | None] = mapped_column(String, nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_model_used: Mapped[str | None] = mapped_column(String, nullable=True)

    tracking_token: Mapped[str] = mapped_column(String, unique=True, default=_uuid)

    state: Mapped[MessageState] = mapped_column(Enum(MessageState, native_enum=False), default=MessageState.DRAFT)
    block_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    generation_attempts: Mapped[int] = mapped_column(Integer, default=0)

    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Event(Base):
    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    message_id: Mapped[str | None] = mapped_column(ForeignKey("messages.id"), nullable=True)
    lead_id: Mapped[str | None] = mapped_column(ForeignKey("leads.id"), nullable=True)
    inbox_id: Mapped[str | None] = mapped_column(ForeignKey("inboxes.id"), nullable=True)

    event_type: Mapped[EventType] = mapped_column(Enum(EventType, native_enum=False), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)

    occurred_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Suppression(Base):
    __tablename__ = "suppression"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String, unique=True, index=True, nullable=False)
    reason: Mapped[str] = mapped_column(String, nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False)  # bounce | complaint | unsubscribe | manual
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
