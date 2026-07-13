"""Email verification: syntax + MX + deliverability confidence.

A lead only becomes `sendable` once this reports VERIFIED (design doc Stage 1).
Anything else lands in `holding` and is never sent to.
"""
from __future__ import annotations

from collections.abc import Callable
from email_validator import EmailNotValidError, validate_email

from app.models import VerificationStatus

DELIVERABILITY_VERIFIED_THRESHOLD = 0.5


def is_valid_syntax(email: str) -> bool:
    try:
        validate_email(email, check_deliverability=False)
        return True
    except EmailNotValidError:
        return False


def has_mx_record(domain: str) -> bool:
    try:
        import dns.resolver

        answers = dns.resolver.resolve(domain, "MX", lifetime=5.0)
        return len(answers) > 0
    except Exception:
        return False


def verify_email(
    email: str,
    deliverability_fn: Callable[[str], float | None],
    check_mx: bool = True,
) -> tuple[VerificationStatus, float | None]:
    """deliverability_fn returns a 0-1 confidence score, or None if unknown
    (e.g. the verification API is unreachable/unconfigured) — that lands the
    lead in `holding`, not `verified`, so absence of data never becomes a pass.
    """
    if not is_valid_syntax(email):
        return VerificationStatus.INVALID, 0.0

    if check_mx:
        domain = email.rsplit("@", 1)[-1]
        if not has_mx_record(domain):
            return VerificationStatus.INVALID, 0.0

    score = deliverability_fn(email)
    if score is None:
        return VerificationStatus.UNVERIFIED, None
    if score >= DELIVERABILITY_VERIFIED_THRESHOLD:
        return VerificationStatus.VERIFIED, score
    return VerificationStatus.INVALID, score
