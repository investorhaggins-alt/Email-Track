from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./email_track.db"
    redis_url: str = "redis://localhost:6379/0"

    anthropic_api_key: str = ""
    llm_model_default: str = "claude-haiku-4-5-20251001"
    llm_model_quality: str = "claude-sonnet-5"

    apollo_api_key: str = ""
    hunter_api_key: str = ""

    tracking_domain: str = "track.example.com"
    default_physical_address: str = "123 Example St, Suite 100, Austin, TX 78701"

    warmup_start_quota: int = 10
    warmup_ramp_days: int = 21
    warmup_target_quota: int = 150

    bounce_rate_circuit_breaker: float = 0.05
    complaint_rate_circuit_breaker: float = 0.001
    circuit_breaker_min_sends: int = 20


@lru_cache
def get_settings() -> Settings:
    return Settings()
