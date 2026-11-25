"""Build the configured LLM (a RecordReplay around a provider) from Settings.

In replay mode no provider object is built at all: no key is read, no client is created,
so nothing can reach the network.
"""

from decimal import Decimal

from poneglyph.config import Settings, daily_neuron_cap
from poneglyph.db.session import make_engine, make_sessionmaker
from poneglyph.llm.anthropic_provider import AnthropicProvider
from poneglyph.llm.budget import BudgetGuard
from poneglyph.llm.cloudflare_provider import CloudflareProvider
from poneglyph.llm.ollama_provider import OllamaProvider
from poneglyph.llm.provider import LLMProvider
from poneglyph.llm.record_replay import Mode, RecordReplay


class LLMConfigError(Exception):
    """The LLM settings are missing or inconsistent."""


def build_provider(settings: Settings) -> LLMProvider:
    if not settings.llm_model:
        raise LLMConfigError("LLM_MODEL is not set in .env")
    if settings.llm_provider == "anthropic":
        if settings.llm_api_key is None or not settings.llm_api_key.get_secret_value():
            raise LLMConfigError("LLM_API_KEY is not set in .env")
        return AnthropicProvider(settings.llm_model, settings.llm_api_key)
    if settings.llm_provider == "cloudflare":
        if settings.cf_api_token is None or not settings.cf_api_token.get_secret_value():
            raise LLMConfigError("CF_API_TOKEN is not set in .env")
        if not settings.cf_account_id:
            raise LLMConfigError("CF_ACCOUNT_ID is not set in .env")
        return CloudflareProvider(settings.llm_model, settings.cf_account_id, settings.cf_api_token)
    if settings.llm_provider == "ollama":
        return OllamaProvider(settings.llm_model, settings.ollama_host)
    raise LLMConfigError(f"unknown LLM_PROVIDER {settings.llm_provider!r}")


def build_llm(settings: Settings, purpose: str, mode: Mode | None = None) -> RecordReplay:
    chosen = mode or Mode(settings.llm_mode)
    if chosen is Mode.REPLAY:
        if not settings.llm_model:
            raise LLMConfigError("LLM_MODEL is not set in .env")
        return RecordReplay(settings.llm_provider, settings.llm_model, chosen, purpose=purpose)
    provider = build_provider(settings)
    budget = BudgetGuard(
        make_sessionmaker(make_engine(settings)),
        Decimal(str(settings.llm_daily_budget_usd)),
        daily_neurons=Decimal(daily_neuron_cap(settings)),
    )
    return RecordReplay(
        provider.name, provider.model, chosen, provider=provider, budget=budget, purpose=purpose
    )
