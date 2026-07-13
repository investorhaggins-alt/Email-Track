from app.services.scoring import (
    company_size_fit_score,
    score_lead,
    title_fit_score,
    verification_confidence_score,
)


def test_title_fit_decision_maker():
    assert title_fit_score("VP of Sales") == 100
    assert title_fit_score("Chief Revenue Officer") == 100
    assert title_fit_score("Founder") == 100


def test_title_fit_influencer():
    assert title_fit_score("Marketing Manager") == 60
    assert title_fit_score("Engineering Director") == 60


def test_title_fit_none_or_low():
    assert title_fit_score(None) == 0
    assert title_fit_score("Software Engineer") == 20


def test_company_size_fit_in_range():
    assert company_size_fit_score(200, target_range=(10, 1000)) == 100


def test_company_size_fit_out_of_range_falls_off():
    below = company_size_fit_score(1, target_range=(10, 1000))
    above = company_size_fit_score(50000, target_range=(10, 1000))
    assert 0 <= below < 100
    assert 0 <= above < 100


def test_company_size_fit_missing():
    assert company_size_fit_score(None) == 0
    assert company_size_fit_score(0) == 0


def test_verification_confidence():
    assert verification_confidence_score(None) == 0
    assert verification_confidence_score(0.9) == 90
    assert verification_confidence_score(1.5) == 100  # clamped


def test_score_lead_ideal_candidate_scores_high():
    breakdown = score_lead(title="VP of Sales", company_size=200, verification_score=0.95)
    assert breakdown.total >= 90


def test_score_lead_weak_candidate_scores_low():
    breakdown = score_lead(title=None, company_size=None, verification_score=None)
    assert breakdown.total == 0


def test_score_lead_bounded_0_100():
    breakdown = score_lead(title="CEO", company_size=200, verification_score=1.0)
    assert 0 <= breakdown.total <= 100
