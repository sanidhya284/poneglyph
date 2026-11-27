"""Settings loaded from environment variables and `.env` (pydantic-settings).

Field names are lowercase; pydantic-settings matches environment variables
case-insensitively, so `DATABASE_URL` sets `database_url`.
"""

from decimal import Decimal
from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from poneglyph.verdict.tolerance import ToleranceConfig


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
    # Which LLM provider to use: "ollama", "cloudflare", "anthropic", or "none".
    llm_provider: str = "none"
    # Model id for that provider, always an exact, pinned id (no "latest" aliases), e.g.
    # "llama3.2:3b" or "@cf/meta/llama-3.3-70b-instruct-fp8-fast" (ADR 0024).
    llm_model: str = ""
    # API key for a hosted provider. SecretStr: its repr is masked, and only the provider
    # reads the value. Never logged, never written to cassettes (ADR 0022).
    llm_api_key: SecretStr | None = None
    # Cloudflare Workers AI (ADR 0024). The token is a SecretStr like llm_api_key; the
    # account id isn't secret but is never printed either.
    cf_api_token: SecretStr | None = None
    cf_account_id: str = ""
    # Neurons per UTC day the budget guard allows (Cloudflare's free allocation is 10,000).
    cf_daily_neuron_cap: int = Field(default=8_000, ge=0)
    # Smaller cap for local development (PONEGLYPH_ENV=dev), so dev runs leave most of the free
    # 10,000 for production on the same account.
    cf_daily_neuron_cap_dev: int = Field(default=2_000, ge=0)
    # "replay" (default: cassettes only, never a network call), "record" or "live".
    llm_mode: str = "replay"
    # Where a local Ollama server listens.
    ollama_host: str = "http://127.0.0.1:11434"
    # Hard cap on LLM spend per UTC day, in US dollars (ADR 0022).
    llm_daily_budget_usd: float = Field(default=0.50, ge=0)
    # Output-token cap for one extraction call (ADR 0025). A Claim's JSON is well under 200
    # tokens; a small cap also shrinks the budget guard's worst-case reservation (on
    # Cloudflare the output part drops from 410 neurons at 2,000 tokens to 61 at 300).
    extract_max_tokens: int = Field(default=300, gt=0)
    # Verdict tolerance (ADR 0014, split by ADR 0029), in percentage points. Exact claims:
    # half a unit of the claim's own precision, at most the SUPPORTED cap; the misleading rules
    # use their own, smaller cap. Hedged claims ("about 7%"): min(band, rel × published value),
    # for SUPPORTED only, never narrower than the SUPPORTED band.
    verdict_supported_cap_pp: Decimal = Field(default=Decimal("0.5"), gt=0)
    verdict_misleading_cap_pp: Decimal = Field(default=Decimal("0.3"), gt=0)
    verdict_approx_band_pp: Decimal = Field(default=Decimal("0.5"), gt=0)
    verdict_approx_rel: Decimal = Field(default=Decimal("0.05"), gt=0)
    # Output-token cap for one explanation (ADR 0030): 2-3 sentences fit in about 90 tokens,
    # and output tokens set Cloudflare's neuron capacity (ADR 0024).
    explain_max_tokens: int = Field(default=120, gt=0)
    # Longest claim text accepted, in characters.
    max_claim_chars: int = Field(default=500, gt=0)
    # Per-client limits on POST /check (ADR 0034), kept in the API process's memory. A burst of
    # RATE_LIMIT_BURST requests refilled at RATE_LIMIT_PER_MINUTE; at most RATE_LIMIT_PER_DAY
    # requests per UTC day that reach the LLM (cache hits don't count); at most
    # RATE_LIMIT_MAX_CLIENTS clients remembered (least recently seen forgotten first).
    rate_limit_burst: int = Field(default=5, gt=0)
    rate_limit_per_minute: float = Field(default=6, gt=0)
    rate_limit_per_day: int = Field(default=25, gt=0)
    rate_limit_max_clients: int = Field(default=10_000, gt=0)
    # Comma-separated addresses or CIDRs of reverse proxies whose X-Forwarded-For is believed
    # (Caddy in production). Empty: the direct peer is the client.
    trusted_proxies: str = ""
    # The public page (ADR 0040). Links to GitHub (the repo, the decision records, the write-up)
    # appear only when SHOW_GITHUB_LINK is true: the repo is private until it's made public.
    show_github_link: bool = False
    github_url: str = "https://github.com/sanidhya284/poneglyph"
    writeup_url: str = ""  # empty: no write-up link, even when GitHub links are shown
    # The footer's contact link (a LinkedIn profile). Empty: no contact link. Never an email.
    contact_url: str = ""
    # Which environment this is ("dev" or "prod"), from PONEGLYPH_ENV. Deliberately no
    # default value: None means "not stated", and destructive dev tools (make reset-db)
    # refuse unless it is explicitly "dev".
    poneglyph_env: str | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide Settings, read from the environment once."""
    # database_url has no default; pydantic-settings fills it from the environment.
    return Settings()  # type: ignore[call-arg]


def tolerance_config(settings: Settings) -> ToleranceConfig:
    """The verdict engine's tolerance from settings (the engine itself never reads settings)."""
    return ToleranceConfig(
        supported_cap=settings.verdict_supported_cap_pp,
        misleading_cap=settings.verdict_misleading_cap_pp,
        approx_band=settings.verdict_approx_band_pp,
        approx_rel=settings.verdict_approx_rel,
    )


def daily_neuron_cap(settings: Settings) -> int:
    """The neuron cap in force: the dev cap when PONEGLYPH_ENV is "dev", else the main cap."""
    if settings.poneglyph_env == "dev":
        return settings.cf_daily_neuron_cap_dev
    return settings.cf_daily_neuron_cap
