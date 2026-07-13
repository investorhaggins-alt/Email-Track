"""Deterministic lead scoring. No LLM involved — see design doc Stage 1.

score = weighted(title_fit, company_size_fit, verification_confidence), 0-100.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

TITLE_WEIGHT = 0.4
COMPANY_SIZE_WEIGHT = 0.3
VERIFICATION_WEIGHT = 0.3

DECISION_MAKER_KEYWORDS = (
    "chief", "ceo", "cto", "cfo", "coo", "cmo", "cro", "founder", "co-founder",
    "owner", "president", "partner", "vp", "vice president", "head of",
)
INFLUENCER_KEYWORDS = ("director", "manager", "lead")

DEFAULT_TARGET_SIZE_RANGE = (10, 1000)


def _matches_any(normalized: str, keywords: tuple[str, ...]) -> bool:
    # word-boundary match so short acronyms (e.g. "cto") don't false-positive
    # inside unrelated words (e.g. "director" contains "cto" as a substring).
    return any(re.search(rf"\b{re.escape(kw)}\b", normalized) for kw in keywords)


def title_fit_score(title: str | None) -> int:
    if not title:
        return 0
    normalized = title.lower()
    if _matches_any(normalized, DECISION_MAKER_KEYWORDS):
        return 100
    if _matches_any(normalized, INFLUENCER_KEYWORDS):
        return 60
    return 20


def company_size_fit_score(
    company_size: int | None,
    target_range: tuple[int, int] = DEFAULT_TARGET_SIZE_RANGE,
) -> int:
    if company_size is None or company_size <= 0:
        return 0
    lo, hi = target_range
    if lo <= company_size <= hi:
        return 100
    # linear falloff outside the range, capped at 0
    if company_size < lo:
        distance_ratio = (lo - company_size) / lo
    else:
        distance_ratio = (company_size - hi) / hi
    return max(0, round(100 * (1 - min(distance_ratio, 1))))


def verification_confidence_score(verification_score: float | None) -> int:
    if verification_score is None:
        return 0
    return max(0, min(100, round(verification_score * 100)))


@dataclass
class ScoreBreakdown:
    title: int
    company_size: int
    verification: int
    total: int


def score_lead(
    title: str | None,
    company_size: int | None,
    verification_score: float | None,
    target_size_range: tuple[int, int] = DEFAULT_TARGET_SIZE_RANGE,
) -> ScoreBreakdown:
    title_score = title_fit_score(title)
    size_score = company_size_fit_score(company_size, target_size_range)
    verification_component = verification_confidence_score(verification_score)

    total = round(
        title_score * TITLE_WEIGHT
        + size_score * COMPANY_SIZE_WEIGHT
        + verification_component * VERIFICATION_WEIGHT
    )
    total = max(0, min(100, total))

    return ScoreBreakdown(
        title=title_score, company_size=size_score, verification=verification_component, total=total
    )
