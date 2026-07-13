"""Hunter.io adapter: email finding + deliverability verification. Falls
back to a deterministic stub score when no API key is configured.
"""
from __future__ import annotations

import hashlib

import httpx

from app.adapters.base import EmailVerificationAdapter

HUNTER_VERIFY_URL = "https://api.hunter.io/v2/email-verifier"


class HunterAdapter(EmailVerificationAdapter):
    def __init__(self, api_key: str = "", timeout: float = 15.0):
        self.api_key = api_key
        self.timeout = timeout

    def deliverability_score(self, email: str) -> float | None:
        if not self.api_key:
            return self._stub_score(email)

        response = httpx.get(
            HUNTER_VERIFY_URL,
            params={"email": email, "api_key": self.api_key},
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json().get("data", {})
        score = data.get("score")
        if score is None:
            return None
        return max(0.0, min(1.0, score / 100))

    def _stub_score(self, email: str) -> float:
        """Deterministic pseudo-score derived from the email so repeated
        stub runs are stable and testable, without ever guessing real
        deliverability. Domains containing "invalid" or "bounce" score low
        so tests can exercise the rejection path.
        """
        lowered = email.lower()
        if "invalid" in lowered or "bounce" in lowered:
            return 0.05
        digest = hashlib.sha256(lowered.encode()).hexdigest()
        # map to a comfortably-verified band [0.6, 0.95] for plausible stub leads
        return 0.6 + (int(digest[:4], 16) % 36) / 100
