"""Tests for geographies and aliases (P07). Need the raw PLFS files in data/raw (gitignored)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session

from poneglyph.db.models import Geography, GeographyAlias
from poneglyph.ingest.geographies import (
    CODE_PREFIX,
    CODES_FILE,
    PDF_SPELLINGS,
    PLFS_API_FILES,
    load_geographies,
    plfs_api_geography_names,
    read_state_codes,
)
from poneglyph.match.geography import find_geographies

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_FILES_PRESENT = all((REPO_ROOT / p).is_file() for p in (CODES_FILE, *PLFS_API_FILES))

pytestmark = pytest.mark.skipif(
    not RAW_FILES_PRESENT, reason="raw PLFS files not downloaded (data/raw is gitignored)"
)


@pytest.fixture
def loaded_engine(migrated_db_url: str) -> Iterator[Engine]:
    engine = create_engine(migrated_db_url)
    with Session(engine) as session, session.begin():
        load_geographies(session, REPO_ROOT)
    yield engine
    engine.dispose()


def test_every_plfs_api_geography_name_resolves_to_exactly_one_row(
    loaded_engine: Engine,
) -> None:
    """The P07 scan test: every `state` value in the PLFS API files finds exactly one row."""
    names = plfs_api_geography_names(REPO_ROOT)
    with Session(loaded_engine) as session:
        matches = {name: find_geographies(session, name) for name in sorted(names)}

    bad = {name: len(rows) for name, rows in matches.items() if len(rows) != 1}
    assert bad == {}
    assert len(names) == 37


def test_every_pdf_spelling_resolves_to_the_same_row_as_its_api_name(
    loaded_engine: Engine,
) -> None:
    with Session(loaded_engine) as session:
        for spelling, api_name in PDF_SPELLINGS.items():
            [from_pdf] = find_geographies(session, spelling)
            [from_api] = find_geographies(session, api_name)
            assert from_pdf.id == from_api.id, spelling


def test_codes_come_from_the_api_state_code_list(loaded_engine: Engine) -> None:
    expected = {f"{CODE_PREFIX}{s.code}": s.name for s in read_state_codes(REPO_ROOT)}
    with Session(loaded_engine) as session:
        actual = {g.code: g.name for g in session.scalars(select(Geography))}

    assert actual == expected


def test_levels_and_parents(loaded_engine: Engine) -> None:
    with Session(loaded_engine) as session:
        rows = list(session.scalars(select(Geography)))
    [india] = [g for g in rows if g.level == "national"]
    levels = sorted(g.level for g in rows)

    assert india.parent_id is None and india.name == "All India"
    assert levels.count("state") == 28 and levels.count("ut") == 8
    assert all(g.parent_id == india.id for g in rows if g is not india)


def test_loading_twice_creates_nothing_new(loaded_engine: Engine) -> None:
    with Session(loaded_engine) as session, session.begin():
        result = load_geographies(session, REPO_ROOT)
        alias_count = len(list(session.scalars(select(GeographyAlias))))

    assert (result.geographies_created, result.aliases_created) == (0, 0)
    assert result.geographies_existing == 37
    assert alias_count == result.aliases_existing
