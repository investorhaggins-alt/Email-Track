"""SMTP sending adapter. `SmtpEmailAdapter` is the real implementation;
`InMemorySmtpAdapter` is a drop-in for tests/dev that records sends instead
of opening a socket.
"""
from __future__ import annotations

import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage

from app.adapters.base import SendResult, SmtpAdapter


class SmtpEmailAdapter(SmtpAdapter):
    def __init__(self, host: str, port: int, username: str, password: str, message_id_domain: str):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.message_id_domain = message_id_domain

    def send(
        self, from_address: str, to_address: str, subject: str, body: str, tracking_token: str | None = None
    ) -> SendResult:
        msg = EmailMessage()
        msg["From"] = from_address
        msg["To"] = to_address
        msg["Subject"] = subject
        if tracking_token:
            msg["Message-ID"] = f"<{tracking_token}@{self.message_id_domain}>"
        msg.set_content(body)

        try:
            with smtplib.SMTP(self.host, self.port, timeout=30) as server:
                server.starttls()
                server.login(self.username, self.password)
                server.send_message(msg)
            return SendResult(success=True, provider_message_id=msg["Message-ID"])
        except Exception as exc:  # noqa: BLE001 - surfaced to caller for retry/pause logic
            return SendResult(success=False, error=str(exc))


@dataclass
class InMemorySmtpAdapter(SmtpAdapter):
    sent: list[dict] = field(default_factory=list)
    fail_next: bool = False

    def send(
        self, from_address: str, to_address: str, subject: str, body: str, tracking_token: str | None = None
    ) -> SendResult:
        if self.fail_next:
            self.fail_next = False
            return SendResult(success=False, error="simulated failure")
        self.sent.append(
            {"from": from_address, "to": to_address, "subject": subject, "body": body, "token": tracking_token}
        )
        return SendResult(success=True, provider_message_id=f"<{tracking_token}@test>")
