"""Indicator aliases seeded from the PLFS data (P14, ADR 0027)."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from poneglyph.db.models import IndicatorAlias
from poneglyph.ingest.indicator_aliases import data_aliases, load_indicator_aliases


@pytest.fixture
def engine(migrated_db_url: str) -> Iterator[Engine]:
    engine = create_engine(migrated_db_url)
    yield engine
    engine.dispose()


def test_aliases_come_from_the_api_labels_and_definitions() -> None:
    assert data_aliases() == {
        ("lfpr", "LFPR"),
        ("labour force participation rate", "LFPR"),
        ("wpr", "WPR"),
        ("worker population ratio", "WPR"),
        ("unemployment rate", "UR"),
    }


def test_ur_is_not_an_alias() -> None:
    """ "ur" is texting shorthand for "your", so it isn't seeded (P14 review)."""
    assert all(alias != "ur" for alias, _ in data_aliases())


def test_loading_is_idempotent(engine: Engine) -> None:
    with Session(engine) as session, session.begin():
        first = load_indicator_aliases(session)
    with Session(engine) as session, session.begin():
        second = load_indicator_aliases(session)
        sources = set(session.scalars(select(IndicatorAlias.added_by)))
    assert (first.created, second.created, second.existing) == (5, 0, 5)
    assert sources == {"plfs_data"}


def test_unknown_source_is_rejected(engine: Engine) -> None:
    with Session(engine) as session, pytest.raises(IntegrityError):
        session.add(IndicatorAlias(alias="x", indicator="UR", added_by="eval_claims"))
        session.flush()
