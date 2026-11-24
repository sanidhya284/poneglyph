"""Tests for geographies and aliases (P07). Default: committed fixtures; `fulldata`: data/raw."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session

from poneglyph.db.models import Geography, GeographyAlias
from poneglyph.ingest.geographies import (
    CODE_PREFIX,
    PDF_SPELLINGS,
    load_geographies,
    plfs_api_geography_names,
    read_state_codes,
)
from poneglyph.ingest.plfs_files import PlfsApiFiles
from poneglyph.match.geography import find_geographies


def load(migrated_db_url: str, files: PlfsApiFiles) -> Engine:
    engine = create_engine(migrated_db_url)
    with Session(engine) as session, session.begin():
        load_geographies(session, files)
    return engine


@pytest.fixture
def loaded_engine(migrated_db_url: str, plfs_fixture_files: PlfsApiFiles) -> Iterator[Engine]:
    engine = load(migrated_db_url, plfs_fixture_files)
    yield engine
    engine.dispose()


def assert_every_name_resolves_once(engine: Engine, names: set[str]) -> None:
    with Session(engine) as session:
        bad = {n: len(find_geographies(session, n)) for n in sorted(names)}
    assert {n: c for n, c in bad.items() if c != 1} == {}


def test_fixture_geography_names_resolve_to_exactly_one_row(
    loaded_engine: Engine, plfs_fixture_files: PlfsApiFiles
) -> None:
    names = plfs_api_geography_names(plfs_fixture_files)

    assert names == {"All India", "Bihar", "Chandigarh", "Mizoram"}
    assert_every_name_resolves_once(loaded_engine, names)


@pytest.mark.fulldata
def test_every_plfs_api_geography_name_resolves_to_exactly_one_row(
    migrated_db_url: str, plfs_raw_files: PlfsApiFiles
) -> None:
    """The P07 scan test on the full files: all 37 names find exactly one row."""
    engine = load(migrated_db_url, plfs_raw_files)
    try:
        names = plfs_api_geography_names(plfs_raw_files)
        assert len(names) == 37
        assert_every_name_resolves_once(engine, names)
    finally:
        engine.dispose()


def test_every_pdf_spelling_resolves_to_the_same_row_as_its_api_name(
    loaded_engine: Engine,
) -> None:
    with Session(loaded_engine) as session:
        for spelling, api_name in PDF_SPELLINGS.items():
            [from_pdf] = find_geographies(session, spelling)
            [from_api] = find_geographies(session, api_name)
            assert from_pdf.id == from_api.id, spelling


def test_codes_come_from_the_api_state_code_list(
    loaded_engine: Engine, plfs_fixture_files: PlfsApiFiles
) -> None:
    expected = {f"{CODE_PREFIX}{s.code}": s.name for s in read_state_codes(plfs_fixture_files)}
    with Session(loaded_engine) as session:
        actual = {g.code: g.name for g in session.scalars(select(Geography))}

    assert actual == expected
    assert len(actual) == 37  # the codes file is copied whole into the fixtures


def test_levels_and_parents(loaded_engine: Engine) -> None:
    with Session(loaded_engine) as session:
        rows = list(session.scalars(select(Geography)))
    [india] = [g for g in rows if g.level == "national"]
    levels = sorted(g.level for g in rows)

    assert india.parent_id is None and india.name == "All India"
    assert levels.count("state") == 28 and levels.count("ut") == 8
    assert all(g.parent_id == india.id for g in rows if g is not india)


def test_loading_twice_creates_nothing_new(
    loaded_engine: Engine, plfs_fixture_files: PlfsApiFiles
) -> None:
    with Session(loaded_engine) as session, session.begin():
        result = load_geographies(session, plfs_fixture_files)
        alias_count = len(list(session.scalars(select(GeographyAlias))))

    assert (result.geographies_created, result.aliases_created) == (0, 0)
    assert result.geographies_existing == 37
    assert alias_count == result.aliases_existing


@pytest.mark.parametrize("spelling", ["India", "INDIA", "all-India", "All India"])
def test_plain_national_forms_resolve_to_all_india(loaded_engine: Engine, spelling: str) -> None:
    """P14: the report's Highlights (PDF page 19) also say just "India" for the nation."""
    with Session(loaded_engine) as session:
        [geography] = find_geographies(session, spelling)
    assert geography.name == "All India" and geography.level == "national"
