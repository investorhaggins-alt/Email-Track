"""Stage 1a: sourcing. Normalizes CSV upload / data-API / scraper leads into
the shared `leads` table. Existing leads (by email) are left alone rather
than duplicated — sourcing never re-triggers enrichment for a lead that has
already progressed past `new`.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.adapters.apollo import ApolloAdapter
from app.adapters.base import NormalizedLead
from app.adapters.scraper import DirectoryScraperAdapter
from app.celery_app import celery_app
from app.config import get_settings
from app.db import SessionLocal
from app.models import Lead, LeadState
from app.services.dedupe import find_existing_lead, normalize_email


def ingest_leads(db: Session, normalized_leads: list[NormalizedLead], source: str) -> list[Lead]:
    created: list[Lead] = []
    for nl in normalized_leads:
        if not nl.email:
            continue
        email = normalize_email(nl.email)
        existing = find_existing_lead(db, email)
        if existing is not None:
            continue  # dedupe: already known, don't reset its pipeline state
        lead = Lead(
            email=email,
            first_name=nl.first_name,
            last_name=nl.last_name,
            title=nl.title,
            company=nl.company,
            company_size=nl.company_size,
            industry=nl.industry,
            country=nl.country,
            region=nl.region,
            source=source,
            raw_data=nl.raw_data,
            state=LeadState.NEW,
        )
        db.add(lead)
        created.append(lead)
    db.flush()
    return created


def import_from_csv_rows(db: Session, rows: list[dict]) -> list[Lead]:
    normalized = [
        NormalizedLead(
            email=row.get("email", ""),
            first_name=row.get("first_name"),
            last_name=row.get("last_name"),
            title=row.get("title"),
            company=row.get("company"),
            company_size=int(row["company_size"]) if row.get("company_size") else None,
            industry=row.get("industry"),
            country=row.get("country"),
            region=row.get("region"),
            raw_data=row,
        )
        for row in rows
    ]
    return ingest_leads(db, normalized, source="csv")


def fetch_from_apollo(db: Session, query: dict, limit: int = 50) -> list[Lead]:
    settings = get_settings()
    adapter = ApolloAdapter(api_key=settings.apollo_api_key)
    normalized = adapter.find_leads(query, limit=limit)
    return ingest_leads(db, normalized, source="apollo")


def fetch_from_scraper(db: Session, query: dict, limit: int = 50) -> list[Lead]:
    adapter = DirectoryScraperAdapter()
    normalized = adapter.find_leads(query, limit=limit)
    return ingest_leads(db, normalized, source="scraper")


@celery_app.task(name="app.tasks.sourcing.fetch_from_apollo_task")
def fetch_from_apollo_task(query: dict, limit: int = 50) -> int:
    db = SessionLocal()
    try:
        leads = fetch_from_apollo(db, query, limit)
        db.commit()
        return len(leads)
    finally:
        db.close()
