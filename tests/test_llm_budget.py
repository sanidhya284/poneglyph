"""Daily budget guard (ADR 0022, 0024): today's (UTC) spend or neurons plus a worst case."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import BaseModel
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from poneglyph.db.models import LlmCall
from poneglyph.llm.budget import (
    BudgetExceeded,
    BudgetGuard,
    estimate_max_cost,
    estimate_max_neurons,
)
from poneglyph.llm.pricing import neurons_for
from poneglyph.llm.probe import MAX_TOKENS, SYSTEM_PROMPT, ProbeClaim
from poneglyph.llm.provider import LLMError, StructuredResult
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


# --- Neuron cap (ADR 0024) ---------------------------------------------------------------

CF_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"


def use_neurons(guard: BudgetGuard, provider: str, neurons: str | None) -> None:
    guard.record(
        provider, CF_MODEL, "test", None, 1, 1, Decimal(0), 1, Decimal(neurons) if neurons else None
    )


def test_neuron_cap_refuses_with_daily_limit_reached(sessions: sessionmaker[Session]) -> None:
    guard = BudgetGuard(sessions, BUDGET, daily_neurons=Decimal(8_000), now=lambda: NOW)
    estimate = estimate_max_neurons("cloudflare", CF_MODEL, 1_000, MAX_TOKENS)
    assert estimate is not None
    use_neurons(guard, "cloudflare", str(Decimal(8_000) - estimate + 1))

    with pytest.raises(BudgetExceeded, match="daily limit reached: .* of 8,000 neurons"):
        guard.check("cloudflare", CF_MODEL, 1_000, MAX_TOKENS)
    # The dollar budget is untouched: the free plan costs $0.
    assert guard.spent_today() == 0


def test_neuron_cap_counts_only_that_providers_rows(sessions: sessionmaker[Session]) -> None:
    guard = BudgetGuard(sessions, BUDGET, daily_neurons=Decimal(8_000), now=lambda: NOW)
    use_neurons(guard, "ollama", None)  # no neurons
    use_neurons(guard, "other", "7999")  # a different provider's neurons don't count
    assert guard.neurons_today("cloudflare") == 0
    guard.check("cloudflare", CF_MODEL, 1_000, MAX_TOKENS)


def test_record_replay_writes_neurons_to_the_ledger(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    guard = BudgetGuard(sessions, BUDGET, now=lambda: NOW)
    fake = FakeProvider("cloudflare", CF_MODEL)  # reports tokens_in=len(text), tokens_out=10
    llm = RecordReplay("cloudflare", CF_MODEL, Mode.LIVE, fake, guard, cassette_dir=tmp_path)
    text = "Kerala text"
    llm.structured(SYSTEM_PROMPT, text, ProbeClaim, MAX_TOKENS, "probe-v1")

    expected = neurons_for("cloudflare", CF_MODEL, len(text), 10)
    with sessions() as session:
        row = session.scalars(select(LlmCall)).one()
    assert expected is not None and row.neurons == expected.quantize(Decimal("0.001"))
    assert guard.neurons_today("cloudflare") == row.neurons


class FailingProvider(FakeProvider):
    """Raises the given LLMError kind instead of answering."""

    def __init__(self, kind: str) -> None:
        super().__init__("cloudflare", CF_MODEL)
        self.kind = kind

    def structured[T: BaseModel](
        self, system: str, user_text: str, output: type[T], max_tokens: int
    ) -> StructuredResult[T]:
        self.calls += 1
        raise LLMError("cloudflare", self.kind, 200)


def test_failed_live_call_records_its_worst_case_neurons(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    guard = BudgetGuard(sessions, BUDGET, now=lambda: NOW)
    llm = RecordReplay(
        "cloudflare",
        CF_MODEL,
        Mode.RECORD,
        FailingProvider("invalid_output"),
        guard,
        cassette_dir=tmp_path,
    )
    text = "Kerala text"
    with pytest.raises(LLMError):
        llm.structured(SYSTEM_PROMPT, text, ProbeClaim, MAX_TOKENS, "probe-v1")

    expected = estimate_max_neurons(
        "cloudflare", CF_MODEL, len(SYSTEM_PROMPT) + len(text), MAX_TOKENS
    )
    assert expected is not None
    assert guard.neurons_today("cloudflare") == expected.quantize(Decimal("0.001"))
    # ADR 0026: the unusable reply is recorded as a failure cassette, with no output.
    [cassette] = tmp_path.rglob("*.json")
    assert json.loads(cassette.read_text(encoding="utf-8"))["error_kind"] == "invalid_output"


@pytest.mark.parametrize("kind", ["connection_error", "model_unavailable", "limit_reached"])
def test_failure_before_inference_records_nothing(
    sessions: sessionmaker[Session], tmp_path: Path, kind: str
) -> None:
    guard = BudgetGuard(sessions, BUDGET, now=lambda: NOW)
    llm = RecordReplay(
        "cloudflare", CF_MODEL, Mode.RECORD, FailingProvider(kind), guard, cassette_dir=tmp_path
    )
    with pytest.raises(LLMError):
        llm.structured(SYSTEM_PROMPT, "text", ProbeClaim, MAX_TOKENS, "probe-v1")
    assert guard.neurons_today("cloudflare") == 0


@pytest.mark.parametrize(("env", "cap"), [("dev", 2_000), ("prod", 8_000), (None, 8_000)])
def test_dev_environment_uses_the_smaller_neuron_cap(env: str | None, cap: int) -> None:
    from poneglyph.config import Settings, daily_neuron_cap

    settings = Settings(database_url="postgresql+psycopg://x@127.0.0.1:1/x", poneglyph_env=env)
    assert daily_neuron_cap(settings) == cap
