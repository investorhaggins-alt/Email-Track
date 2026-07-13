"""Shared adapter interfaces. Every external integration (Apollo, Hunter,
scraping, LLM, SMTP, IMAP) implements one of these so it can be swapped for
a real client without touching pipeline/task code.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class NormalizedLead:
    email: str
    first_name: str | None = None
    last_name: str | None = None
    title: str | None = None
    company: str | None = None
    company_size: int | None = None
    industry: str | None = None
    country: str | None = None
    region: str | None = None
    raw_data: dict = field(default_factory=dict)


class LeadSourceAdapter(ABC):
    @abstractmethod
    def find_leads(self, query: dict, limit: int = 50) -> list[NormalizedLead]:
        ...


class EmailVerificationAdapter(ABC):
    @abstractmethod
    def deliverability_score(self, email: str) -> float | None:
        """Return 0-1 confidence, or None if unknown/unreachable."""


@dataclass
class GeneratedMessage:
    subject: str
    body: str
    model_used: str


class LLMAdapter(ABC):
    @abstractmethod
    def generate_email(self, prompt: dict, use_quality_model: bool = False) -> GeneratedMessage:
        ...


@dataclass
class SendResult:
    success: bool
    provider_message_id: str | None = None
    error: str | None = None


class SmtpAdapter(ABC):
    @abstractmethod
    def send(
        self, from_address: str, to_address: str, subject: str, body: str, tracking_token: str | None = None
    ) -> SendResult:
        ...


@dataclass
class InboundClassification:
    kind: str  # reply | auto_reply | bounce | unsubscribe | unknown
    in_reply_to_token: str | None
    from_address: str
    raw_subject: str


class ImapAdapter(ABC):
    @abstractmethod
    def fetch_new_inbound(self) -> list[InboundClassification]:
        ...
