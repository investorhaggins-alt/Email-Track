from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import models  # noqa: F401 - registers tables on Base.metadata
from app.db import Base
from app.config import Settings


@pytest.fixture()
def db() -> Generator[Session, None, None]:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session_local = sessionmaker(bind=engine)
    session = session_local()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        database_url="sqlite:///:memory:",
        tracking_domain="track.example.com",
        default_physical_address="123 Example St, Suite 100, Austin, TX 78701",
        warmup_start_quota=10,
        warmup_ramp_days=21,
        warmup_target_quota=150,
        bounce_rate_circuit_breaker=0.05,
        complaint_rate_circuit_breaker=0.001,
        circuit_breaker_min_sends=20,
    )
