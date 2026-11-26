"""Migration tests on the test database (TEST_DB_NAME): from empty, round trip, model drift,
key constraints."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, create_engine, delete, inspect, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from poneglyph.db.models import Base, Geography, LlmCall, Observation, Series, Source
from tests.db_helpers import run_alembic

EXPECTED_TABLES = {
    "sources",
    "series",
    "geographies",
    "geography_aliases",
    "observations",
    "metric_aliases",
    "query_log",
    "llm_calls",
    "indicator_aliases",
    "response_cache",
    "eval_runs",
    "breakdown_aliases",
}


def table_names(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def vector_extension_installed(engine: Engine) -> bool:
    with engine.connect() as conn:
        found = conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))
        return found.scalar() == 1


@pytest.fixture
def engine(fresh_test_db_url: str) -> Iterator[Engine]:
    """Engine on the empty test database (not migrated)."""
    test_engine = create_engine(fresh_test_db_url)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def migrated_engine(fresh_test_db_url: str, engine: Engine) -> Engine:
    """Engine on the test database after `upgrade head`."""
    run_alembic(fresh_test_db_url, "upgrade", "head")
    return engine


def add_parent_rows(session: Session) -> tuple[int, int, int]:
    """Insert one source, series and national geography; return their ids."""
    source = Source(
        publisher="Test publisher",
        title="Test title",
        url="https://example.invalid/file.xlsx",
        licence_text="Test licence",
        release_label="Test release",
        original_filename="file.xlsx",
        sha256="0" * 64,
        retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    session.add(source)
    session.flush()
    series = Series(
        code="test_series",
        name="Test series",
        unit="percent",
        definition_text="Test definition",
    )
    geography = Geography(code="TEST", name="Test nation", level="national", parent_id=None)
    session.add_all([series, geography])
    session.flush()
    return source.id, series.id, geography.id


def observation(ids: tuple[int, int, int], **overrides: Any) -> Observation:
    """An Observation with valid defaults; override any field by keyword."""
    source_id, series_id, geography_id = ids
    fields: dict[str, Any] = {
        "series_id": series_id,
        "geography_id": geography_id,
        "source_id": source_id,
        "period_start": date(2020, 4, 1),
        "period_end": date(2021, 3, 31),
        "period_label": "test period",
        "value": Decimal("12.5"),
        "source_table": "Table 1",
        "locator": "Sheet1!B2",
    }
    fields.update(overrides)
    return Observation(**fields)


def constraint_name(error: DBAPIError) -> str | None:
    """Name of the Postgres constraint that rejected the statement (psycopg diagnostics)."""
    return getattr(getattr(error.orig, "diag", None), "constraint_name", None)


def test_upgrade_from_empty_creates_all_tables(fresh_test_db_url: str, engine: Engine) -> None:
    assert table_names(engine) == set()

    run_alembic(fresh_test_db_url, "upgrade", "head")

    assert table_names(engine) == EXPECTED_TABLES | {"alembic_version"}
    assert vector_extension_installed(engine)
    assert inspect(engine).get_view_names() == ["latest_observations"]


def test_upgrade_downgrade_to_base_upgrade_round_trip(
    fresh_test_db_url: str, engine: Engine
) -> None:
    run_alembic(fresh_test_db_url, "upgrade", "head")
    run_alembic(fresh_test_db_url, "downgrade", "base")

    assert table_names(engine) == {"alembic_version"}
    assert not vector_extension_installed(engine)
    assert inspect(engine).get_view_names() == []

    run_alembic(fresh_test_db_url, "upgrade", "head")

    assert table_names(engine) == EXPECTED_TABLES | {"alembic_version"}


def test_models_match_migrations(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as conn:
        differences = compare_metadata(MigrationContext.configure(conn), Base.metadata)

    assert differences == []


def test_duplicate_observation_same_revision_fails(migrated_engine: Engine) -> None:
    with Session(migrated_engine) as session:
        ids = add_parent_rows(session)
        session.add(observation(ids))
        session.flush()

        session.add(observation(ids, value=Decimal("13.0")))
        with pytest.raises(IntegrityError) as excinfo:
            session.flush()

    assert constraint_name(excinfo.value) == "uq_observations_natural_key"


def test_same_observation_with_next_revision_is_allowed(migrated_engine: Engine) -> None:
    with Session(migrated_engine) as session:
        ids = add_parent_rows(session)
        session.add(observation(ids))
        session.add(observation(ids, value=Decimal("13.0"), revision=2))
        session.flush()

        revisions = session.scalars(
            select(Observation.revision).order_by(Observation.revision)
        ).all()

    assert revisions == [1, 2]


def test_negative_period_range_fails_check(migrated_engine: Engine) -> None:
    with Session(migrated_engine) as session:
        ids = add_parent_rows(session)
        session.add(observation(ids, period_start=date(2021, 3, 31), period_end=date(2020, 4, 1)))
        with pytest.raises(IntegrityError) as excinfo:
            session.flush()

    assert constraint_name(excinfo.value) == "ck_observations_period_order"


def test_negative_neurons_fail_check(migrated_engine: Engine) -> None:
    """Migration 0006: llm_calls.neurons is NULL or non-negative."""
    with Session(migrated_engine) as session:
        session.add(
            LlmCall(
                provider="cloudflare",
                model="m",
                purpose="test",
                tokens_in=1,
                tokens_out=1,
                cost_usd=Decimal(0),
                latency_ms=1,
                neurons=Decimal("-1"),
            )
        )
        with pytest.raises(IntegrityError) as excinfo:
            session.flush()

    assert constraint_name(excinfo.value) == "ck_llm_calls_neurons_non_negative"


@pytest.mark.parametrize("operation", ["update", "delete"])
def test_observations_are_append_only(migrated_engine: Engine, operation: str) -> None:
    with Session(migrated_engine) as session:
        ids = add_parent_rows(session)
        session.add(observation(ids))
        session.commit()

        statement = (
            update(Observation).values(value=Decimal("99"))
            if operation == "update"
            else delete(Observation)
        )
        with pytest.raises(DBAPIError, match="observations is append-only"):
            session.execute(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "TRUNCATE observations",
        # CASCADE from a referenced table would also empty observations.
        "TRUNCATE sources CASCADE",
    ],
)
def test_observations_cannot_be_truncated(migrated_engine: Engine, statement: str) -> None:
    with Session(migrated_engine) as session:
        ids = add_parent_rows(session)
        session.add(observation(ids))
        session.commit()

        with pytest.raises(DBAPIError, match="observations is append-only: TRUNCATE"):
            session.execute(text(statement))

    with Session(migrated_engine) as session:
        remaining = session.scalars(select(Observation.id)).all()
    assert len(remaining) == 1
