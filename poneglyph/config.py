"""Settings loaded from environment variables and `.env` (pydantic-settings).

Field names are lowercase; pydantic-settings matches environment variables
case-insensitively, so `DATABASE_URL` sets `database_url`.
"""

from functools import lru_cache

from pydantic import Field, SecretStr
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
    # Which LLM provider to use: "ollama", "gemini", "anthropic", or "none" (no LLM configured).
    llm_provider: str = "none"
    # Model id for that provider, e.g. "llama3.2:3b", "gemini-3.5-flash-lite", "claude-haiku-5-5".
    llm_model: str = ""
    # API key for a hosted provider. SecretStr: its repr is masked, and only the provider
    # reads the value. Never logged, never written to cassettes (ADR 0022).
    llm_api_key: SecretStr | None = None
    # Gemini API key from Google AI Studio (GEMINI_API_KEY). Same handling as llm_api_key.
    gemini_api_key: SecretStr | None = None
    # "replay" (default: cassettes only, never a network call), "record" or "live".
    llm_mode: str = "replay"
    # Where a local Ollama server listens.
    ollama_host: str = "http://127.0.0.1:11434"
    # Hard cap on LLM spend per UTC day, in US dollars (ADR 0022).
    llm_daily_budget_usd: float = Field(default=0.50, ge=0)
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
