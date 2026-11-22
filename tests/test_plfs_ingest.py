"""Tests for PLFS ingestion (P08) on the committed fixture slices (tests/fixtures/plfs)."""

import json
import shutil
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from poneglyph.db.models import Geography, Observation, Series, Source
from poneglyph.dimensions import ActivityMeasure, AgeGroup, BreakdownType, Indicator, Sector, Sex
from poneglyph.ingest.geographies import load_geographies
from poneglyph.ingest.plfs import (
    PERIOD_END,
    PERIOD_LABEL,
    PERIOD_START,
    IngestReport,
    PlfsIngestError,
    ingest_plfs,
)
from poneglyph.ingest.plfs_files import PlfsApiFiles
from poneglyph.ingest.plfs_report_map import report_location


def fixture_records(files: PlfsApiFiles, indicator: Indicator) -> list[dict[str, object]]:
    data: list[dict[str, object]] = json.loads(
        files.indicators[indicator.value].read_text(encoding="utf-8")
    )["data"]
    return data


def add_sources(session: Session) -> dict[Indicator, Source]:
    sources: dict[Indicator, Source] = {}
    for n, indicator in enumerate(Indicator):
        source = Source(
            publisher="Test",
            title="Test",
            url=f"https://example.invalid/{indicator.value}",
            licence_text="Test",
            release_label="Test",
            original_filename=f"{indicator.value}.json",
            sha256=str(n) * 64,
            retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
        session.add(source)
        sources[indicator] = source
    session.flush()
    return sources


def ingest(engine: Engine, files: PlfsApiFiles) -> IngestReport:
    with Session(engine) as session, session.begin():
        sources = {
            Indicator(i): session.scalars(select(Source).where(Source.title == "Test")).all()[n]
            for n, i in enumerate(Indicator)
        }
        return ingest_plfs(session, files, sources)


@pytest.fixture
def engine(migrated_db_url: str, plfs_fixture_files: PlfsApiFiles) -> Iterator[Engine]:
    test_engine = create_engine(migrated_db_url)
    with Session(test_engine) as session, session.begin():
        load_geographies(session, plfs_fixture_files)
        add_sources(session)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def ingested(engine: Engine, plfs_fixture_files: PlfsApiFiles) -> IngestReport:
    return ingest(engine, plfs_fixture_files)


def observations_for(session: Session, place: str, **dims: str) -> list[tuple[Series, Observation]]:
    statement = (
        select(Series, Observation)
        .join(Observation, Observation.series_id == Series.id)
        .join(Geography, Geography.id == Observation.geography_id)
        .where(Geography.name == place)
        .where(*(getattr(Series, name) == value for name, value in dims.items()))
    )
    return [(s, o) for s, o in session.execute(statement).all()]


def test_every_fixture_record_becomes_one_observation(
    ingested: IngestReport, plfs_fixture_files: PlfsApiFiles
) -> None:
    for indicator in Indicator:
        counts = ingested.counts[indicator]
        assert counts.records == len(fixture_records(plfs_fixture_files, indicator))
        assert counts.unparseable == 0, ingested.problems[:5]
        assert counts.created == counts.records
        assert counts.already_present == 0


def test_published_zero_is_stored_as_a_value(
    ingested: IngestReport, engine: Engine, plfs_fixture_files: PlfsApiFiles
) -> None:
    zeros = [
        r
        for r in fixture_records(plfs_fixture_files, Indicator.UR)
        # The API writes zero as "0.0" or "0" (it sometimes drops a trailing ".0").
        if r["state"] == "Mizoram" and Decimal(str(r["value"])) == 0
    ]
    with Session(engine) as session:
        stored = [
            o for _, o in observations_for(session, "Mizoram", indicator="UR") if o.value == 0
        ]

    assert zeros, "fixture should contain Mizoram 0.0 values"
    assert len(stored) == len(zeros)
    assert all(isinstance(o.value, Decimal) for o in stored)


def test_blank_cells_create_no_rows_and_are_counted(ingested: IngestReport, engine: Engine) -> None:
    with Session(engine) as session:
        rural_core = observations_for(
            session, "Chandigarh", indicator="UR", sector="rural", age_group="15-29"
        )
        urban_core = observations_for(
            session, "Chandigarh", indicator="UR", sector="urban", age_group="15-29"
        )

    assert [o for s, o in rural_core if s.breakdown_type is None] == []
    assert urban_core, "Chandigarh urban values exist, so only rural is blank"
    assert ingested.counts[Indicator.UR].blank > 0


def test_values_are_decimals_from_the_api_string(ingested: IngestReport, engine: Engine) -> None:
    with Session(engine) as session:
        values = session.scalars(select(Observation.value)).all()

    assert values and all(isinstance(v, Decimal) for v in values)


def test_both_locators_period_and_source_are_set(ingested: IngestReport, engine: Engine) -> None:
    with Session(engine) as session:
        [(series, obs)] = [
            pair
            for pair in observations_for(
                session,
                "Bihar",
                indicator="UR",
                activity_measure="ps_ss",
                age_group="15-29",
                sex="female",
                sector="urban",
            )
            if pair[0].breakdown_type is None
        ]
        source = session.get(Source, obs.source_id)

    assert (obs.source_table, obs.report_page, obs.report_page_label) == (
        "Table (18.0)",
        152,
        "A-75",
    )
    assert obs.locator.startswith("plfs_2025_annual_ur.json data[")
    assert "state=Bihar" in obs.locator and "gender=female" in obs.locator
    assert (obs.period_start, obs.period_end, obs.period_label) == (
        PERIOD_START,
        PERIOD_END,
        PERIOD_LABEL,
    )
    assert source is not None and source.original_filename == "UR.json"
    assert series.code == "plfs.ur.ps_ss.15-29.female.urban"


def test_one_series_per_dimension_combination(ingested: IngestReport, engine: Engine) -> None:
    with Session(engine) as session:
        series = session.scalars(select(Series)).all()
        combos = {
            (
                s.indicator,
                s.activity_measure,
                s.age_group,
                s.sex,
                s.sector,
                s.breakdown_type,
                s.breakdown_value,
            )
            for s in series
        }
        assert len(combos) == len(series)

        session.add(
            Series(
                code="duplicate",
                name="x",
                unit="%",
                definition_text="x",
                indicator=series[0].indicator,
                activity_measure=series[0].activity_measure,
                age_group=series[0].age_group,
                sex=series[0].sex,
                sector=series[0].sector,
                breakdown_type=series[0].breakdown_type,
                breakdown_value=series[0].breakdown_value,
            )
        )
        with pytest.raises(IntegrityError, match="uq_series_dimensions"):
            session.flush()


def test_dimension_values_are_checked_by_the_database(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(Series(code="bad", name="x", unit="%", definition_text="x", sex="women"))
        with pytest.raises(IntegrityError, match="ck_series_sex_allowed"):
            session.flush()


def test_education_rows_are_stored_as_age_15_plus(ingested: IngestReport, engine: Engine) -> None:
    with Session(engine) as session:
        ages = set(
            session.scalars(
                select(Series.age_group).where(Series.breakdown_type == "education")
            ).all()
        )

    assert ages == {"15_plus"}


def test_ingesting_twice_creates_nothing_new(
    ingested: IngestReport, engine: Engine, plfs_fixture_files: PlfsApiFiles
) -> None:
    with Session(engine) as session:
        before = session.scalar(select(func.count()).select_from(Observation))

    second = ingest(engine, plfs_fixture_files)

    with Session(engine) as session:
        after = session.scalar(select(func.count()).select_from(Observation))
    assert before == after
    for indicator in Indicator:
        counts = second.counts[indicator]
        assert (counts.created, counts.series_created) == (0, 0)
        assert counts.already_present == ingested.counts[indicator].created
        assert counts.blank == ingested.counts[indicator].blank


def copy_fixtures(source: PlfsApiFiles, folder: Path) -> PlfsApiFiles:
    folder.mkdir(parents=True, exist_ok=True)
    for path in source.all_paths():
        shutil.copyfile(path, folder / path.name)
    return PlfsApiFiles.in_folder(folder)


def rewrite_first_records(path: Path, changes: list[dict[str, str]]) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    for record, change in zip(document["data"], changes, strict=False):
        record.update(change)
    path.write_text(json.dumps(document), encoding="utf-8")


def test_unparseable_records_are_counted_not_coerced(
    engine: Engine, plfs_fixture_files: PlfsApiFiles, tmp_path: Path
) -> None:
    files = copy_fixtures(plfs_fixture_files, tmp_path / "plfs")
    rewrite_first_records(
        files.indicators["UR"], [{"sector": "suburban"}, {"value": "n/a"}, {"value": "1,5"}]
    )

    report = ingest(engine, files)

    counts = report.counts[Indicator.UR]
    assert counts.unparseable == 3
    assert counts.created == counts.records - 3
    assert any("sector='suburban'" in p for p in report.problems)
    assert any("value='n/a'" in p for p in report.problems)


def test_a_changed_value_from_the_same_source_is_refused(
    ingested: IngestReport, engine: Engine, plfs_fixture_files: PlfsApiFiles, tmp_path: Path
) -> None:
    files = copy_fixtures(plfs_fixture_files, tmp_path / "plfs")
    rewrite_first_records(files.indicators["UR"], [{"value": "99.9"}])

    with pytest.raises(PlfsIngestError, match="differs"):
        ingest(engine, files)


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (
            (
                Indicator.UR,
                ActivityMeasure.PS_SS,
                AgeGroup.AGE_15_29,
                Sex.PERSON,
                Sector.RURAL,
                None,
                None,
            ),
            ("Table (18.0)", 152, "A-75"),
        ),
        (
            (
                Indicator.LFPR,
                ActivityMeasure.CWS,
                AgeGroup.ALL_AGES,
                Sex.MALE,
                Sector.URBAN,
                None,
                None,
            ),
            ("Table (30)", 276, "A-199"),
        ),
        (
            (
                Indicator.WPR,
                ActivityMeasure.PS_SS,
                AgeGroup.AGE_15_PLUS,
                Sex.FEMALE,
                Sector.URBAN,
                BreakdownType.EDUCATION,
                "4.secondary",
            ),
            ("Table (23)", 215, "A-138"),
        ),
        (
            (
                Indicator.LFPR,
                ActivityMeasure.PS_SS,
                AgeGroup.ALL_AGES,
                Sex.PERSON,
                Sector.RURAL_URBAN,
                BreakdownType.SOCIAL_GROUP,
                "scheduled caste",
            ),
            ("Table (48)", 360, "A-283"),
        ),
        (
            (
                Indicator.UR,
                ActivityMeasure.PS_SS,
                AgeGroup.AGE_15_PLUS,
                Sex.PERSON,
                Sector.RURAL,
                BreakdownType.RELIGION,
                "Islam",
            ),
            ("Table (50)", 366, "A-289"),
        ),
    ],
)
def test_report_page_map(args: tuple[object, ...], expected: tuple[str, int, str]) -> None:
    """Spot checks against docs/datasets/plfs.md "Citation map" (page headers verified)."""
    location = report_location(*args)  # type: ignore[arg-type]
    assert location is not None
    assert (location.table, location.pdf_page, location.printed_page) == expected
