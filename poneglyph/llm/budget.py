"""Daily LLM spend cap (ADR 0022).

Before every billed call (record or live mode) the guard adds today's spend from the
`llm_calls` table to a worst-case estimate for this call, and refuses if the total would pass
LLM_DAILY_BUDGET_USD. After the call it writes the actual cost. "Today" is the UTC day, the
day Anthropic bills by. Replayed calls never reach the guard.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from poneglyph.db.models import LlmCall
from poneglyph.llm.pricing import MILLION, price_for

# Worst-case token estimate for the input. Claude's tokenizer averages about 3-4 characters
# per token for English; assuming 2 over-estimates on purpose. The fixed overhead covers the
# structured-output system prompt the API adds.
CHARS_PER_TOKEN_WORST_CASE = 2
FIXED_OVERHEAD_TOKENS = 1_000


class BudgetExceeded(Exception):
    """This call could push today's spend past the daily budget."""


def utc_day_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def estimate_max_cost(provider: str, model: str, prompt_chars: int, max_tokens: int) -> Decimal:
    """Upper bound for one call: every output token used, input over-counted."""
    tokens_in = prompt_chars // CHARS_PER_TOKEN_WORST_CASE + FIXED_OVERHEAD_TOKENS
    price = price_for(provider, model, tokens_in)
    return (tokens_in * price.input_per_mtok + max_tokens * price.output_per_mtok) / MILLION


class BudgetGuard:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        daily_usd: Decimal,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = session_factory
        self._daily_usd = daily_usd
        self._now = now

    @property
    def daily_usd(self) -> Decimal:
        return self._daily_usd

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

    def check(self, provider: str, model: str, prompt_chars: int, max_tokens: int) -> None:
        """Raise BudgetExceeded if this call could take today's spend over the budget."""
        estimate = estimate_max_cost(provider, model, prompt_chars, max_tokens)
        spent = self.spent_today()
        if spent + estimate > self._daily_usd:
            raise BudgetExceeded(
                f"daily LLM budget ${self._daily_usd} would be exceeded: spent today "
                f"${spent:.6f}, this call could cost up to ${estimate:.6f}"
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
                )
            )
