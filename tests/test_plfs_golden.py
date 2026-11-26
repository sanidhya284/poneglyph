"""P09 golden test: ingested PLFS observations must equal cells read from the report PDF.

The golden values (tests/golden/plfs.yaml) were read from the PDF by
scripts/read_golden_cells.py, independently of the API and of poneglyph/ingest/plfs.py.
Needs the full raw files, so it runs in `make test-full`.
"""

import json
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml
from sqlalchemy import Engine, create_engine, select
from sqlalchemy.orm import Session

from poneglyph.db.models import Observation, Series
from poneglyph.ingest.geographies import load_geographies
from poneglyph.ingest.plfs import ingest_plfs, registered_sources
from poneglyph.ingest.plfs_files import PlfsApiFiles
from poneglyph.ingest.provenance import register_manifest
from poneglyph.match.geography import find_geographies

REPO_ROOT = Path(__file__).resolve().parents[1]
GOLDEN = yaml.safe_load((REPO_ROOT / "tests" / "golden" / "plfs.yaml").read_text(encoding="utf-8"))
DIMENSIONS = ("indicator", "activity_measure", "age_group", "sex", "sector")
API_LABELS = {
    "activity_measure": {"ps_ss": "PS+SS", "cws": "CWS"},
    "age_group": {
        "15-29": "15-29 years",
        "15-59": "15-59 years",
        "15_plus": "15 years and above",
        "all_ages": "All ages",
    },
    "sector": {"rural": "rural", "urban": "urban", "rural_urban": "rural + urban"},
}


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    """Full data ingested once for the module into a fresh test database (TEST_DB_NAME)."""
    from poneglyph.config import get_settings
    from tests.db_helpers import TEST_DB_NAME, recreate_test_database, run_alembic

    files = PlfsApiFiles.raw(REPO_ROOT)
    missing = [str(p) for p in files.all_paths() if not p.is_file()]
    if missing:
        pytest.fail(f"full PLFS files missing from data/raw: {missing}")
    url = recreate_test_database(get_settings().database_url, TEST_DB_NAME)
    run_alembic(url, "upgrade", "head")
    test_engine = create_engine(url)
    with Session(test_engine) as session, session.begin():
        register_manifest(session, REPO_ROOT / "data" / "raw" / "manifest.json", REPO_ROOT)
        load_geographies(session, files)
        report = ingest_plfs(session, files, registered_sources(session, files, REPO_ROOT))
        assert all(c.unparseable == 0 for c in report.counts.values()), report.problems[:5]
    yield test_engine
    test_engine.dispose()


def stored_values(session: Session, cell: dict[str, Any]) -> list[Decimal]:
    [geography] = find_geographies(session, cell["place"])
    statement = (
        select(Observation.value)
        .join(Series, Series.id == Observation.series_id)
        .where(Observation.geography_id == geography.id)
        .where(*(getattr(Series, d) == cell[d] for d in DIMENSIONS))
        .where(Series.breakdown_type.is_not_distinct_from(cell["breakdown_type"]))
        .where(Series.breakdown_value.is_not_distinct_from(cell["breakdown_value"]))
    )
    return list(session.scalars(statement))


def api_value(cell: dict[str, Any], api_place: str) -> str | None:
    """The raw API string for the same cell, to say which side looks wrong on a mismatch."""
    path = PlfsApiFiles.raw(REPO_ROOT).indicators[cell["indicator"]]
    breakdown_field = {
        "education": "General_Education",
        "social_group": "socialGroup",
        "religion": "religion",
    }.get(cell["breakdown_type"] or "")
    for record in json.loads(path.read_text(encoding="utf-8"))["data"]:
        age = record["AgeGroup"] or (
            "15 years and above" if breakdown_field == "General_Education" else None
        )
        if (
            record["state"] == api_place
            and record["gender"] == cell["sex"]
            and record["sector"] == API_LABELS["sector"][cell["sector"]]
            and record["weekly_status"] == API_LABELS["activity_measure"][cell["activity_measure"]]
            and age == API_LABELS["age_group"][cell["age_group"]]
            and all(
                record[f] == (cell["breakdown_value"] if f == breakdown_field else None)
                for f in ("General_Education", "socialGroup", "religion")
            )
        ):
            return str(record["value"])
    return None


@pytest.mark.fulldata
@pytest.mark.parametrize("cell", GOLDEN, ids=[c["id"] for c in GOLDEN])
def test_ingested_value_equals_pdf_cell(engine: Engine, cell: dict[str, Any]) -> None:
    with Session(engine) as session:
        values = stored_values(session, cell)
        [geography] = find_geographies(session, cell["place"])
        api_place = geography.name

    where = (
        f"{cell['table']} p.{cell['pdf_page']} ({cell['printed_page']}), "
        f"{cell['row']}, {cell['column']}"
    )
    if cell["value"] is None:
        assert values == [], f"{where}: blank in the PDF but stored {values}"
        return
    assert len(values) == 1, f"{where}: expected one observation, found {values}"
    pdf_value = Decimal(cell["value"])
    if values[0] != pdf_value:
        api = api_value(cell, api_place)
        if api is not None and Decimal(api) == pdf_value:
            side = "the parser (API agrees with the PDF, the stored value does not)"
        elif api is not None and Decimal(api) == values[0]:
            side = "the API or the PDF reading (stored value equals the API, not the PDF)"
        else:
            side = "unclear (PDF, API and stored value all differ)"
        pytest.fail(f"{where}: PDF {pdf_value} != stored {values[0]} (API {api}); suspect {side}")
