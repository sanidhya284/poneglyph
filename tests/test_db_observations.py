"""rows_for (P16): verdict rows read from latest_observations on the fixture DB."""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from poneglyph.db.observations import rows_for
from poneglyph.dimensions import ActivityMeasure, AgeGroup, Indicator, Sector, Sex
from poneglyph.ingest.geographies import load_geographies
from poneglyph.ingest.plfs import PERIOD_LABEL, ingest_plfs
from poneglyph.ingest.plfs_files import PlfsApiFiles
from tests.test_plfs_ingest import add_sources


@pytest.fixture
def engine(migrated_db_url: str, plfs_fixture_files: PlfsApiFiles) -> Iterator[Engine]:
    engine = create_engine(migrated_db_url)
    with Session(engine) as session, session.begin():
        load_geographies(session, plfs_fixture_files)
        ingest_plfs(session, plfs_fixture_files, add_sources(session))
    yield engine
    engine.dispose()


def test_rows_carry_their_definition_and_value(engine: Engine) -> None:
    with Session(engine) as session:
        rows = rows_for(session, Indicator.UR, [PERIOD_LABEL])
    assert rows and all(r.indicator is Indicator.UR for r in rows)
    assert all(isinstance(r.value, Decimal) for r in rows)
    headline = [
        r
        for r in rows
        if r.geography_name == "All India"
        and r.activity_measure is ActivityMeasure.PS_SS
        and r.age_group is AgeGroup.ALL_AGES
        and r.sex is Sex.PERSON
        and r.sector is Sector.RURAL_URBAN
        and r.breakdown_type is None
    ]
    assert len(headline) == 1 and headline[0].geography_level == "national"
    assert headline[0].report_page is not None


def test_unknown_period_gives_no_rows(engine: Engine) -> None:
    with Session(engine) as session:
        assert rows_for(session, Indicator.UR, ["July 2023–June 2024"]) == []
