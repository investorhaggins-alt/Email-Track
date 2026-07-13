"""Spam-trigger and deceptive-subject linter, part of the compliance gate
(design doc Stage 3: "No deceptive subject/from; spam-trigger linter").
"""
from __future__ import annotations

import re

SPAM_TRIGGER_PHRASES = (
    "100% free", "act now", "apply now", "buy now", "cash bonus", "click here",
    "click below", "congratulations", "dear friend", "double your", "earn money",
    "free gift", "free money", "get paid", "guarantee", "increase sales",
    "limited time", "no cost", "no obligation", "no purchase necessary",
    "not spam", "once in a lifetime", "order now", "risk-free", "special promotion",
    "urgent", "winner", "winning", "work from home", "$$$",
)

MAX_EXCLAMATION_MARKS = 1
MAX_UPPERCASE_RATIO = 0.3
MIN_LENGTH_FOR_CAPS_CHECK = 6


def _contains_spam_phrases(text: str) -> list[str]:
    normalized = text.lower()
    return [phrase for phrase in SPAM_TRIGGER_PHRASES if phrase in normalized]


def _excessive_caps(subject: str) -> bool:
    letters = [c for c in subject if c.isalpha()]
    if len(letters) < MIN_LENGTH_FOR_CAPS_CHECK:
        return False
    upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
    return upper_ratio > MAX_UPPERCASE_RATIO


def _excessive_exclamation(subject: str) -> bool:
    return subject.count("!") > MAX_EXCLAMATION_MARKS


def _deceptive_reply_prefix(subject: str, is_followup: bool) -> bool:
    """A "Re:"/"Fwd:" prefix implies an existing thread. Only legitimate on
    follow-up steps of a sequence that already sent a first message.
    """
    if is_followup:
        return False
    return bool(re.match(r"^\s*(re|fwd)\s*:", subject, re.IGNORECASE))


def lint_message(subject: str, body: str, is_followup: bool = False) -> list[str]:
    issues: list[str] = []

    spam_hits = _contains_spam_phrases(subject) + _contains_spam_phrases(body)
    if spam_hits:
        issues.append(f"spam trigger phrase(s) found: {', '.join(sorted(set(spam_hits)))}")

    if _excessive_caps(subject):
        issues.append("subject has excessive uppercase (looks shouty/spammy)")

    if _excessive_exclamation(subject):
        issues.append("subject has excessive exclamation marks")

    if _deceptive_reply_prefix(subject, is_followup):
        issues.append("subject uses a deceptive Re:/Fwd: prefix with no prior thread")

    return issues
