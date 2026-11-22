"""P10: revisions from a newer release, and the latest_observations view (ADR 0021).

Synthetic releases: the first few records of each committed fixture file, written to tmp_path,
with one value changed where a test needs it.
"""

import hashlib
import json
import shutil
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.orm import Session

from poneglyph.db.models import Observation, Source, latest_observations
from poneglyph.dimensions import Indicator
from poneglyph.ingest.geographies import load_geographies
from poneglyph.ingest.plfs import IngestReport, PlfsIngestError, ingest_plfs
from poneglyph.ingest.plfs_files import PlfsApiFiles

RECORDS_PER_FILE = 6
CHANGED_VALUE = "88.8"  # not a real figure; only has to differ from the fixture value


def write_release(
    fixtures: PlfsApiFiles, folder: Path, change_first_ur_value: bool = False
) -> PlfsApiFiles:
    """A small release folder: the first records of each fixture file."""
    folder.mkdir(parents=True)
    shutil.copyfile(fixtures.codes, folder / fixtures.codes.name)
    for name, path in fixtures.indicators.items():
        document = json.loads(path.read_text(encoding="utf-8"))
        document["data"] = document["data"][:RECORDS_PER_FILE]
        if change_first_ur_value and name == "UR":
            document["data"][0]["value"] = CHANGED_VALUE
        (folder / path.name).write_text(json.dumps(document), encoding="utf-8")
    return PlfsApiFiles.in_folder(folder)


def add_release_sources(
    session: Session, label: str, retrieved_at: datetime
) -> dict[Indicator, Source]:
    sources: dict[Indicator, Source] = {}
    for indicator in Indicator:
        fake_hash = hashlib.sha256(f"{label}|{retrieved_at}|{indicator}".encode()).hexdigest()
        source = Source(
            publisher="Test",
            title="Test",
            url=f"https://example.invalid/{fake_hash[:8]}/{indicator.value}",
            licence_text="Test",
            release_label=label,
            original_filename=f"{indicator.value}.json",
            sha256=fake_hash,
            retrieved_at=retrieved_at,
        )
        session.add(source)
        sources[indicator] = source
    session.flush()
    return sources


def ingest(engine: Engine, files: PlfsApiFiles, label: str, retrieved_at: datetime) -> IngestReport:
    with Session(engine) as session, session.begin():
        existing = session.scalars(
            select(Source).where(Source.release_label == label, Source.retrieved_at == retrieved_at)
        ).all()
        if existing:
            sources = {Indicator(s.original_filename.removesuffix(".json")): s for s in existing}
        else:
            sources = add_release_sources(session, label, retrieved_at)
        return ingest_plfs(session, files, sources)


JAN = datetime(2026, 1, 1, tzinfo=UTC)
JUN = datetime(2026, 6, 1, tzinfo=UTC)


@pytest.fixture
def engine(migrated_db_url: str, plfs_fixture_files: PlfsApiFiles) -> Iterator[Engine]:
    test_engine = create_engine(migrated_db_url)
    with Session(test_engine) as session, session.begin():
        load_geographies(session, plfs_fixture_files)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def releases(plfs_fixture_files: PlfsApiFiles, tmp_path: Path) -> tuple[PlfsApiFiles, PlfsApiFiles]:
    first = write_release(plfs_fixture_files, tmp_path / "release1")
    second = write_release(plfs_fixture_files, tmp_path / "release2", change_first_ur_value=True)
    return first, second


def count_rows(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Observation)) or 0


def test_changed_value_in_newer_release_becomes_revision_2(
    engine: Engine, releases: tuple[PlfsApiFiles, PlfsApiFiles]
) -> None:
    first, second = releases
    ingest(engine, first, "Release 1", JAN)
    rows_before = count_rows(engine)

    report = ingest(engine, second, "Release 2", JUN)

    assert report.counts[Indicator.UR].revised == 1
    assert sum(c.revised for c in report.counts.values()) == 1
    assert count_rows(engine) == rows_before + 1  # unchanged values are not duplicated
    with Session(engine) as session:
        history = session.execute(
            select(Observation.revision, Observation.value)
            .where(Observation.value.in_([Decimal(CHANGED_VALUE)]) | (Observation.revision == 2))
            .order_by(Observation.revision)
        ).all()
        [(series_id, geography_id)] = session.execute(
            select(Observation.series_id, Observation.geography_id).where(Observation.revision == 2)
        ).all()
        all_revisions = session.execute(
            select(Observation.revision, Observation.value)
            .where(Observation.series_id == series_id, Observation.geography_id == geography_id)
            .order_by(Observation.revision)
        ).all()
        view = latest_observations.c
        latest = session.execute(
            select(view.revision, view.value).where(
                view.series_id == series_id, view.geography_id == geography_id
            )
        ).all()

    assert history == [(2, Decimal(CHANGED_VALUE))]
    assert [r for r, _ in all_revisions] == [1, 2]  # revision 1 is kept (append-only)
    assert latest == [(2, Decimal(CHANGED_VALUE))]


def test_latest_view_has_one_row_per_series_place_and_period(
    engine: Engine, releases: tuple[PlfsApiFiles, PlfsApiFiles]
) -> None:
    first, second = releases
    ingest(engine, first, "Release 1", JAN)
    ingest(engine, second, "Release 2", JUN)

    with Session(engine) as session:
        view_rows = session.scalar(select(func.count()).select_from(latest_observations))
        distinct_cells = session.scalar(
            select(func.count()).select_from(
                select(Observation.series_id, Observation.geography_id).distinct().subquery()
            )
        )

    assert view_rows == distinct_cells == 3 * RECORDS_PER_FILE
    assert count_rows(engine) == view_rows + 1


def test_changed_value_with_same_release_label_is_refused(
    engine: Engine, releases: tuple[PlfsApiFiles, PlfsApiFiles]
) -> None:
    first, second = releases
    ingest(engine, first, "Release 1", JAN)
    rows_before = count_rows(engine)

    with pytest.raises(PlfsIngestError, match="not a newer release"):
        ingest(engine, second, "Release 1", JUN)  # later download, same label

    assert count_rows(engine) == rows_before


def test_older_release_after_newer_one_is_refused(
    engine: Engine, releases: tuple[PlfsApiFiles, PlfsApiFiles]
) -> None:
    first, second = releases
    ingest(engine, second, "Release 2", JUN)

    with pytest.raises(PlfsIngestError, match="not a newer release"):
        ingest(engine, first, "Release 1", JAN)


def test_ingesting_a_release_twice_is_a_no_op(
    engine: Engine, releases: tuple[PlfsApiFiles, PlfsApiFiles]
) -> None:
    first, second = releases
    ingest(engine, first, "Release 1", JAN)
    ingest(engine, second, "Release 2", JUN)
    rows_before = count_rows(engine)

    again = ingest(engine, second, "Release 2", JUN)

    assert count_rows(engine) == rows_before
    assert all((c.created, c.revised) == (0, 0) for c in again.counts.values())
