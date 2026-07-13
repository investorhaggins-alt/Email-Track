from app.models import VerificationStatus
from app.services.verification import has_mx_record, is_valid_syntax, verify_email


def test_syntax_validation():
    assert is_valid_syntax("person@example.com") is True
    assert is_valid_syntax("not-an-email") is False


def test_verify_email_invalid_syntax_short_circuits():
    status, score = verify_email("not-an-email", deliverability_fn=lambda e: 0.99, check_mx=False)
    assert status == VerificationStatus.INVALID
    assert score == 0.0


def test_verify_email_unknown_deliverability_lands_in_holding():
    status, score = verify_email("person@example.com", deliverability_fn=lambda e: None, check_mx=False)
    assert status == VerificationStatus.UNVERIFIED
    assert score is None


def test_verify_email_high_confidence_verified():
    status, score = verify_email("person@example.com", deliverability_fn=lambda e: 0.9, check_mx=False)
    assert status == VerificationStatus.VERIFIED
    assert score == 0.9


def test_verify_email_low_confidence_invalid():
    status, score = verify_email("person@example.com", deliverability_fn=lambda e: 0.1, check_mx=False)
    assert status == VerificationStatus.INVALID


def test_has_mx_record_bad_domain_returns_false():
    assert has_mx_record("this-domain-should-not-exist-xyz123.invalid") is False
