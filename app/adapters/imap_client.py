"""IMAP polling + inbound classification (design doc Stage 4). Classifies
each unseen message as a genuine reply, auto-reply/OOO, bounce, or
unsubscribe request, and — for replies — recovers which sent message it's
answering via the tracking token embedded in our Message-ID at send time.
"""
from __future__ import annotations

import imaplib
import re
from dataclasses import dataclass, field
from email import message_from_bytes
from email.message import Message as EmailMessageType

from app.adapters.base import ImapAdapter, InboundClassification

BOUNCE_FROM_MARKERS = ("mailer-daemon", "postmaster", "mail delivery")
BOUNCE_SUBJECT_MARKERS = (
    "delivery status notification", "undelivered", "delivery failure",
    "returned mail", "failure notice", "undeliverable",
)
AUTO_REPLY_SUBJECT_MARKERS = ("out of office", "automatic reply", "auto-reply", "autoreply")
UNSUBSCRIBE_BODY_MARKERS = ("unsubscribe", "remove me", "stop emailing")

TOKEN_PATTERN = re.compile(r"<([0-9a-f-]{36})@")


def _extract_token(email_msg: EmailMessageType) -> str | None:
    for header in ("In-Reply-To", "References"):
        value = email_msg.get(header, "")
        match = TOKEN_PATTERN.search(value)
        if match:
            return match.group(1)
    # Bounce reports typically quote the original headers (including our
    # Message-ID) somewhere in the body rather than in top-level headers.
    match = TOKEN_PATTERN.search(str(email_msg))
    return match.group(1) if match else None


def _get_body_text(email_msg: EmailMessageType) -> str:
    if email_msg.is_multipart():
        parts = []
        for part in email_msg.walk():
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    parts.append(payload.decode(errors="ignore"))
        return "\n".join(parts)
    payload = email_msg.get_payload(decode=True)
    return payload.decode(errors="ignore") if payload else ""


def classify_email(email_msg: EmailMessageType) -> InboundClassification:
    from_address = email_msg.get("From", "")
    subject = email_msg.get("Subject", "") or ""
    subject_lower = subject.lower()
    from_lower = from_address.lower()
    auto_submitted = (email_msg.get("Auto-Submitted", "") or "").lower()

    if any(marker in from_lower for marker in BOUNCE_FROM_MARKERS) or any(
        marker in subject_lower for marker in BOUNCE_SUBJECT_MARKERS
    ):
        kind = "bounce"
    elif auto_submitted.startswith("auto-replied") or any(
        marker in subject_lower for marker in AUTO_REPLY_SUBJECT_MARKERS
    ):
        kind = "auto_reply"
    else:
        body = _get_body_text(email_msg)
        stripped_body = body.strip().lower()
        if any(marker in stripped_body for marker in UNSUBSCRIBE_BODY_MARKERS) and len(stripped_body) < 100:
            kind = "unsubscribe"
        else:
            kind = "reply"

    return InboundClassification(
        kind=kind,
        in_reply_to_token=_extract_token(email_msg),
        from_address=from_address,
        raw_subject=subject,
    )


class ImapPollerAdapter(ImapAdapter):
    def __init__(self, host: str, port: int, username: str, password: str):
        self.host = host
        self.port = port
        self.username = username
        self.password = password

    def fetch_new_inbound(self) -> list[InboundClassification]:
        results: list[InboundClassification] = []
        with imaplib.IMAP4_SSL(self.host, self.port) as conn:
            conn.login(self.username, self.password)
            conn.select("INBOX")
            status, data = conn.search(None, "UNSEEN")
            if status != "OK":
                return results
            for num in data[0].split():
                status, msg_data = conn.fetch(num, "(RFC822)")
                if status != "OK" or not msg_data or not msg_data[0]:
                    continue
                raw = msg_data[0][1]
                email_msg = message_from_bytes(raw)
                results.append(classify_email(email_msg))
        return results


@dataclass
class InMemoryImapAdapter(ImapAdapter):
    queued: list[InboundClassification] = field(default_factory=list)

    def fetch_new_inbound(self) -> list[InboundClassification]:
        drained, self.queued = self.queued, []
        return drained
