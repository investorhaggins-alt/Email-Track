from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator


# --- LLM generation output validation ---


class GeneratedEmailSchema(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1)

    @field_validator("subject", "body")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


# --- Campaigns ---


class CampaignCreate(BaseModel):
    name: str
    brief: str
    tone: str = "professional"
    cta: str
    offer: str | None = None
    score_threshold: int = 60
    physical_address: str
    region_filter: list[str] | None = None
    sequence_id: str | None = None


class CampaignOut(CampaignCreate):
    id: str
    active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Leads ---


class LeadOut(BaseModel):
    id: str
    email: EmailStr
    first_name: str | None
    last_name: str | None
    title: str | None
    company: str | None
    company_size: int | None
    score: int | None
    state: str
    verification_status: str

    model_config = {"from_attributes": True}


# --- Inboxes ---


class InboxCreate(BaseModel):
    email_address: EmailStr
    smtp_host: str
    smtp_port: int = 587
    smtp_username: str
    smtp_password_env: str
    imap_host: str
    imap_port: int = 993
    imap_username: str
    imap_password_env: str
    daily_quota_override: int | None = None


class InboxOut(InboxCreate):
    id: str
    paused: bool
    paused_reason: str | None
    sent_today: int
    total_sent: int
    total_bounced: int
    total_complaints: int

    model_config = {"from_attributes": True}


# --- Sequences ---


class SequenceStepCreate(BaseModel):
    step_number: int
    wait_offset_days: int = 0


class SequenceCreate(BaseModel):
    name: str
    steps: list[SequenceStepCreate]
