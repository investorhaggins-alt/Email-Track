"""Global suppression list. Checked at generation time AND again at send time
(design doc Stage 3) so nothing slips through between the two checks.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Suppression


def is_suppressed(db: Session, email: str) -> bool:
    email = email.strip().lower()
    stmt = select(Suppression.id).where(Suppression.email == email)
    return db.execute(stmt).first() is not None


def add_suppression(db: Session, email: str, reason: str, source: str) -> Suppression:
    email = email.strip().lower()
    existing = db.execute(select(Suppression).where(Suppression.email == email)).scalar_one_or_none()
    if existing is not None:
        return existing
    record = Suppression(email=email, reason=reason, source=source)
    db.add(record)
    db.flush()
    return record
