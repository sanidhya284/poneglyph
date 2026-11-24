"""Daily LLM spend caps (ADR 0022, ADR 0024).

Before every live call (record or live mode) the guard adds today's spend from the `llm_calls`
table to a worst-case estimate for this call, and refuses if the total would pass a cap:
- dollars: LLM_DAILY_BUDGET_USD, for every provider;
- neurons: CF_DAILY_NEURON_CAP, for neuron-metered providers (Cloudflare Workers AI), summed
  over that provider's calls only.
After the call it writes the actual cost and neurons. "Today" is the UTC day, the day both
Anthropic and Cloudflare reset on. Replayed calls never reach the guard.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from poneglyph.db.models import LlmCall
from poneglyph.llm.pricing import MILLION, neuron_rate, price_for

# Worst-case token estimate for the input. Claude's tokenizer averages about 3-4 characters
# per token for English; assuming 2 over-estimates on purpose. The fixed overhead covers the
# structured-output system prompt the API adds.
CHARS_PER_TOKEN_WORST_CASE = 2
FIXED_OVERHEAD_TOKENS = 1_000


DEFAULT_DAILY_NEURONS = Decimal(8_000)


class BudgetExceeded(Exception):
    """This call could push today's spend past a daily cap."""


def utc_day_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def worst_case_tokens_in(prompt_chars: int) -> int:
    return prompt_chars // CHARS_PER_TOKEN_WORST_CASE + FIXED_OVERHEAD_TOKENS


def estimate_max_cost(provider: str, model: str, prompt_chars: int, max_tokens: int) -> Decimal:
    """Upper bound for one call: every output token used, input over-counted."""
    tokens_in = worst_case_tokens_in(prompt_chars)
    price = price_for(provider, model, tokens_in)
    return (tokens_in * price.input_per_mtok + max_tokens * price.output_per_mtok) / MILLION


def estimate_max_neurons(
    provider: str, model: str, prompt_chars: int, max_tokens: int
) -> Decimal | None:
    """Upper bound in neurons for one call, or None if the provider isn't neuron-metered."""
    rate = neuron_rate(provider, model)
    if rate is None:
        return None
    tokens_in = worst_case_tokens_in(prompt_chars)
    return (tokens_in * rate.input_per_mtok + max_tokens * rate.output_per_mtok) / MILLION


class BudgetGuard:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        daily_usd: Decimal,
        daily_neurons: Decimal = DEFAULT_DAILY_NEURONS,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = session_factory
        self._daily_usd = daily_usd
        self._daily_neurons = daily_neurons
        self._now = now

    @property
    def daily_usd(self) -> Decimal:
        return self._daily_usd

    @property
    def daily_neurons(self) -> Decimal:
        return self._daily_neurons

    def spent_today(self) -> Decimal:
        start = utc_day_start(self._now())
        with self._sessions() as session:
            total = session.scalar(
                select(func.coalesce(func.sum(LlmCall.cost_usd), 0)).where(
                    LlmCall.created_at >= start,
                    LlmCall.created_at < start + timedelta(days=1),
                )
            )
        return Decimal(total or 0)

    def neurons_today(self, provider: str) -> Decimal:
        """Neurons this provider's calls used today (UTC). Rows without neurons count as 0."""
        start = utc_day_start(self._now())
        with self._sessions() as session:
            total = session.scalar(
                select(func.coalesce(func.sum(LlmCall.neurons), 0)).where(
                    LlmCall.provider == provider,
                    LlmCall.created_at >= start,
                    LlmCall.created_at < start + timedelta(days=1),
                )
            )
        return Decimal(total or 0)

    def check(self, provider: str, model: str, prompt_chars: int, max_tokens: int) -> None:
        """Raise BudgetExceeded if this call could take today's spend over a cap."""
        estimate = estimate_max_cost(provider, model, prompt_chars, max_tokens)
        spent = self.spent_today()
        if spent + estimate > self._daily_usd:
            raise BudgetExceeded(
                f"daily LLM budget ${self._daily_usd} would be exceeded: spent today "
                f"${spent:.6f}, this call could cost up to ${estimate:.6f}"
            )
        neurons = estimate_max_neurons(provider, model, prompt_chars, max_tokens)
        if neurons is not None:
            used = self.neurons_today(provider)
            if used + neurons > self._daily_neurons:
                raise BudgetExceeded(
                    f"daily limit reached: {used:,.0f} of {self._daily_neurons:,.0f} neurons "
                    f"used today (UTC), this call could use up to {neurons:,.0f}"
                )

    def record(
        self,
        provider: str,
        model: str,
        purpose: str,
        cassette_key: str | None,
        tokens_in: int,
        tokens_out: int,
        cost_usd: Decimal,
        latency_ms: int,
        neurons: Decimal | None = None,
    ) -> None:
        with self._sessions() as session, session.begin():
            session.add(
                LlmCall(
                    created_at=self._now(),
                    provider=provider,
                    model=model,
                    purpose=purpose,
                    cassette_key=cassette_key,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    cost_usd=cost_usd,
                    latency_ms=latency_ms,
                    neurons=neurons,
                )
            )
