from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Lead


def normalize_email(email: str) -> str:
    return email.strip().lower()


def find_existing_lead(db: Session, email: str) -> Lead | None:
    return db.execute(select(Lead).where(Lead.email == normalize_email(email))).scalar_one_or_none()
