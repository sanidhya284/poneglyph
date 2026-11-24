"""User-approved synonyms (P14b, ADR 0028): the approved list is seeded as is, labels must
exist in the stored series, and loading is idempotent."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.orm import Session

from poneglyph.db.models import BreakdownAlias, IndicatorAlias
from poneglyph.dimensions import BreakdownType, Indicator
from poneglyph.ingest.approved_synonyms import (
    APPROVED_BREAKDOWN_SYNONYMS,
    APPROVED_INDICATOR_SYNONYMS,
    SynonymLoadError,
    load_approved_synonyms,
)
from poneglyph.ingest.geographies import load_geographies
from poneglyph.ingest.plfs import ingest_plfs
from poneglyph.ingest.plfs_files import PlfsApiFiles
from poneglyph.match.normalise import normalise_name
from tests.test_plfs_ingest import add_sources


@pytest.fixture
def engine(migrated_db_url: str) -> Iterator[Engine]:
    engine = create_engine(migrated_db_url)
    yield engine
    engine.dispose()


@pytest.fixture
def ingested(engine: Engine, plfs_fixture_files: PlfsApiFiles) -> Engine:
    with Session(engine) as session, session.begin():
        load_geographies(session, plfs_fixture_files)
        ingest_plfs(session, plfs_fixture_files, add_sources(session))
    return engine


def test_the_approved_list_exactly() -> None:
    """The list the user approved on 2026-11-25 (ADR 0027 proposal, ADR 0028)."""
    assert APPROVED_INDICATOR_SYNONYMS == {
        "unemployment": Indicator.UR,
        "jobless rate": Indicator.UR,
        "joblessness": Indicator.UR,
        "labour force participation": Indicator.LFPR,
        "labor force participation rate": Indicator.LFPR,
        "labor force participation": Indicator.LFPR,
        "participation rate": Indicator.LFPR,
        "work participation rate": Indicator.WPR,
        "employment to population ratio": Indicator.WPR,
    }
    assert APPROVED_BREAKDOWN_SYNONYMS == {
        "hindu": (BreakdownType.RELIGION, "Hinduism"),
        "muslim": (BreakdownType.RELIGION, "Islam"),
        "christian": (BreakdownType.RELIGION, "Christianity"),
        "sikh": (BreakdownType.RELIGION, "Sikhism"),
        "sc": (BreakdownType.SOCIAL_GROUP, "scheduled caste"),
        "st": (BreakdownType.SOCIAL_GROUP, "scheduled tribe"),
        "obc": (BreakdownType.SOCIAL_GROUP, "other backward class"),
        "other backward classes": (BreakdownType.SOCIAL_GROUP, "other backward class"),
    }


@pytest.mark.parametrize(
    "rejected", ["employment rate", "workforce participation", "dalit", "adivasi", "tribal", "ur"]
)
def test_rejected_wordings_are_not_seeded(rejected: str) -> None:
    assert rejected not in APPROVED_INDICATOR_SYNONYMS
    assert rejected not in APPROVED_BREAKDOWN_SYNONYMS


def test_every_synonym_is_already_normalised() -> None:
    for alias in [*APPROVED_INDICATOR_SYNONYMS, *APPROVED_BREAKDOWN_SYNONYMS]:
        assert normalise_name(alias) == alias


def test_loading_is_idempotent(ingested: Engine) -> None:
    with Session(ingested) as session, session.begin():
        first = load_approved_synonyms(session)
    with Session(ingested) as session, session.begin():
        second = load_approved_synonyms(session)
        sources = set(session.scalars(select(IndicatorAlias.added_by)))
        sources |= set(session.scalars(select(BreakdownAlias.added_by)))
        count = session.scalar(select(func.count()).select_from(BreakdownAlias))
    assert (first.created, second.created, second.existing) == (17, 0, 17)
    assert sources == {"user_approved"} and count == 8


def test_a_label_not_in_the_series_is_refused(engine: Engine) -> None:
    """Before PLFS is ingested no breakdown labels exist, so nothing can be pointed at."""
    with Session(engine) as session, pytest.raises(SynonymLoadError, match="not a stored"):
        load_approved_synonyms(session)
