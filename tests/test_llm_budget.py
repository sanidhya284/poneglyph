"""Daily budget guard (ADR 0022): today's (UTC) spend plus a worst-case estimate."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from poneglyph.db.models import LlmCall
from poneglyph.llm.budget import BudgetExceeded, BudgetGuard, estimate_max_cost
from poneglyph.llm.probe import MAX_TOKENS, SYSTEM_PROMPT, ProbeClaim
from poneglyph.llm.record_replay import Mode, RecordReplay
from tests.llm_helpers import FakeProvider

NOW = datetime(2026, 11, 23, 10, 0, tzinfo=UTC)
BUDGET = Decimal("0.50")


@pytest.fixture
def sessions(migrated_db_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_db_url)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def spend(guard: BudgetGuard, amount: str) -> None:
    guard.record("anthropic", "claude-haiku-5-5", "test", None, 1, 1, Decimal(amount), 1)


def test_refuses_when_spend_plus_estimate_passes_the_budget(
    sessions: sessionmaker[Session],
) -> None:
    guard = BudgetGuard(sessions, BUDGET, now=lambda: NOW)
    estimate = estimate_max_cost("anthropic", "claude-sonnet-5-5", 1_000, MAX_TOKENS)
    spend(guard, str(BUDGET - estimate + Decimal("0.000001")))

    with pytest.raises(BudgetExceeded, match="daily LLM budget"):
        guard.check("anthropic", "claude-sonnet-5-5", 1_000, MAX_TOKENS)
    # A smaller call still fits under what's left.
    guard.check("anthropic", "claude-haiku-5-5", 1_000, 100)


def test_yesterdays_spend_does_not_count(sessions: sessionmaker[Session]) -> None:
    yesterday = BudgetGuard(sessions, BUDGET, now=lambda: NOW - timedelta(days=1))
    spend(yesterday, "0.49")
    today = BudgetGuard(sessions, BUDGET, now=lambda: NOW)
    assert today.spent_today() == 0
    today.check("anthropic", "claude-haiku-5-5", 1_000, MAX_TOKENS)


def test_local_models_cost_nothing_so_pass_at_the_cap(sessions: sessionmaker[Session]) -> None:
    guard = BudgetGuard(sessions, BUDGET, now=lambda: NOW)
    spend(guard, "0.50")
    guard.check("ollama", "llama3.2:3b", 10_000, MAX_TOKENS)


def test_billed_call_is_written_to_the_ledger(sessions: sessionmaker[Session]) -> None:
    guard = BudgetGuard(sessions, BUDGET, now=lambda: NOW)
    # A fake provider posing as Haiku, so the guard's estimate uses a real price.
    priced = RecordReplay(
        "anthropic",
        "claude-haiku-5-5",
        Mode.LIVE,
        provider=FakeProvider("anthropic", "claude-haiku-5-5"),
        budget=guard,
        purpose="ledger-test",
    )
    priced.structured(SYSTEM_PROMPT, "Kerala text", ProbeClaim, MAX_TOKENS, "v")

    with sessions() as session:
        rows = session.scalars(select(LlmCall)).all()
    assert [(r.purpose, r.cost_usd, r.cassette_key) for r in rows] == [
        ("ledger-test", Decimal("0.000123"), None)
    ]
    assert guard.spent_today() == Decimal("0.000123")
