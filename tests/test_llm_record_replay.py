"""Record/replay (ADR 0022): the 3 synthetic inputs record with a fake provider and replay
without calling it; a missing cassette never falls through to a live call."""

import json
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from poneglyph.config import Settings
from poneglyph.llm.budget import BudgetGuard
from poneglyph.llm.factory import build_llm
from poneglyph.llm.probe import (
    CLAIM_LENGTH_INPUT,
    MAX_TOKENS,
    PROMPT_VERSION,
    SYNTHETIC_INPUTS,
    SYSTEM_PROMPT,
    ProbeClaim,
)
from poneglyph.llm.provider import StructuredResult
from poneglyph.llm.record_replay import CASSETTE_DIR, CassetteMissingError, Mode, RecordReplay
from tests.conftest import REPO_ROOT
from tests.llm_helpers import FakeProvider

# The fake poses as Haiku so the budget guard has a real price to estimate with.
AS_HAIKU = ("anthropic", "claude-haiku-5-5")


@pytest.fixture
def sessions(migrated_db_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(migrated_db_url)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def call(
    llm: RecordReplay, text: str, prompt_version: str = PROMPT_VERSION
) -> StructuredResult[ProbeClaim]:
    return llm.structured(SYSTEM_PROMPT, text, ProbeClaim, MAX_TOKENS, prompt_version)


def test_record_then_replay_three_synthetic_inputs(
    tmp_path: Path, sessions: sessionmaker[Session]
) -> None:
    fake = FakeProvider(*AS_HAIKU)
    budget = BudgetGuard(sessions, Decimal("0.50"))
    recorder = RecordReplay(
        *AS_HAIKU, Mode.RECORD, provider=fake, budget=budget, cassette_dir=tmp_path
    )
    recorded = [call(recorder, text) for text in SYNTHETIC_INPUTS]
    assert fake.calls == 3
    assert len(list(tmp_path.rglob("*.json"))) == 3

    replayer = RecordReplay(*AS_HAIKU, Mode.REPLAY, cassette_dir=tmp_path)
    replayed = [call(replayer, text) for text in SYNTHETIC_INPUTS]

    assert fake.calls == 3  # replay never called the provider
    assert replayed == recorded


def test_cassette_holds_hashes_not_the_text(
    tmp_path: Path, sessions: sessionmaker[Session]
) -> None:
    budget = BudgetGuard(sessions, Decimal("0.50"))
    recorder = RecordReplay(
        *AS_HAIKU, Mode.RECORD, FakeProvider(*AS_HAIKU), budget, cassette_dir=tmp_path
    )
    call(recorder, SYNTHETIC_INPUTS[0])
    [cassette] = tmp_path.rglob("*.json")
    text = cassette.read_text(encoding="utf-8")
    assert SYNTHETIC_INPUTS[0] not in text
    assert SYSTEM_PROMPT not in text
    assert set(json.loads(text)["request"]) >= {"user_text_sha256", "system_sha256"}


def test_replay_without_cassette_raises_and_needs_no_provider(tmp_path: Path) -> None:
    replayer = RecordReplay("anthropic", "claude-haiku-5-5", Mode.REPLAY, cassette_dir=tmp_path)
    with pytest.raises(CassetteMissingError, match="poneglyph llm check --record"):
        call(replayer, "anything")


def test_changed_prompt_version_misses_the_cassette(
    tmp_path: Path, sessions: sessionmaker[Session]
) -> None:
    budget = BudgetGuard(sessions, Decimal("0.50"))
    recorder = RecordReplay(
        *AS_HAIKU, Mode.RECORD, FakeProvider(*AS_HAIKU), budget, cassette_dir=tmp_path
    )
    call(recorder, SYNTHETIC_INPUTS[0])
    replayer = RecordReplay(*AS_HAIKU, Mode.REPLAY, cassette_dir=tmp_path)
    with pytest.raises(CassetteMissingError):
        call(replayer, SYNTHETIC_INPUTS[0], prompt_version="probe-v2")


def test_record_and_live_modes_need_a_budget_guard() -> None:
    with pytest.raises(ValueError, match="budget"):
        RecordReplay(*AS_HAIKU, Mode.LIVE, provider=FakeProvider(*AS_HAIKU))


def test_factory_in_replay_mode_builds_no_provider() -> None:
    settings = Settings(
        database_url="postgresql+psycopg://unused@127.0.0.1:1/unused",
        llm_provider="anthropic",
        llm_model="claude-haiku-5-5",
        llm_api_key=None,  # no key needed to replay
    )
    llm = build_llm(settings, purpose="test")
    assert llm.mode is Mode.REPLAY
    assert llm.budget is None


def test_committed_ollama_cassette_replays() -> None:
    """The one live wiring call (P11, local Ollama per ADR 0023) was recorded; it must
    replay and parse offline."""
    replayer = RecordReplay(
        "ollama", "llama3.2:3b", Mode.REPLAY, cassette_dir=REPO_ROOT / CASSETTE_DIR
    )
    result = call(replayer, SYNTHETIC_INPUTS[0])
    assert result.model == "llama3.2:3b"
    assert result.tokens_in > 0
    assert result.cost_usd == 0  # local model: no bill
    assert result.output.place is not None


CF_MODEL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"


@pytest.mark.parametrize(
    ("text", "place", "period"),
    [(SYNTHETIC_INPUTS[0], "Kerala", "2025"), (CLAIM_LENGTH_INPUT, "Kerala", "2024")],
    ids=["wiring-input", "claim-length-input"],
)
def test_committed_cloudflare_cassettes_replay(text: str, place: str, period: str) -> None:
    """The two live Workers AI calls (P11b, ADR 0024) replay and parse offline. If the pinned
    model or the schema changes, these miss their cassettes and fail: that's the drift alarm."""
    replayer = RecordReplay(
        "cloudflare", CF_MODEL, Mode.REPLAY, cassette_dir=REPO_ROOT / CASSETTE_DIR
    )
    result = call(replayer, text)
    assert result.model == CF_MODEL
    assert result.tokens_in > 0 and result.tokens_out > 0
    assert result.cost_usd == 0  # free plan: metered in neurons
    assert (result.output.place, result.output.period) == (place, period)
    assert result.output.value is not None
