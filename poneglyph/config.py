"""Settings loaded from environment variables and `.env` (pydantic-settings).

Field names are lowercase; pydantic-settings matches environment variables
case-insensitively, so `DATABASE_URL` sets `database_url`.
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings. Missing required values fail at startup, never guessed."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        # .env also holds POSTGRES_* keys for docker compose; ignore anything we don't model.
        extra="ignore",
    )

    # SQLAlchemy URL, e.g. postgresql+psycopg://user:pass@host:port/dbname. Required.
    database_url: str
    # Which LLM provider to use. "none" until a provider is added (P11).
    llm_provider: str = "none"
    # Hard cap on LLM spend per day, in US dollars.
    llm_daily_budget_usd: float = Field(default=1.0, ge=0)
    # Longest claim text accepted, in characters.
    max_claim_chars: int = Field(default=500, gt=0)
    # Which environment this is ("dev" or "prod"), from PONEGLYPH_ENV. Deliberately no
    # default value: None means "not stated", and destructive dev tools (make reset-db)
    # refuse unless it is explicitly "dev".
    poneglyph_env: str | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide Settings, read from the environment once."""
    # database_url has no default; pydantic-settings fills it from the environment.
    return Settings()  # type: ignore[call-arg]
