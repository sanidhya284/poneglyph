"""PLFS ingestion (P08): the PLFS API JSON files -> `series` + `observations`.

Rules (docs/datasets/plfs.md, ADR 0011, ADR 0020):
  - One series per dimension combination (indicator, activity measure, age group, sex, sector,
    breakdown). Dimension values come from explicit label maps below; an unknown label is
    logged and counted as unparseable, never guessed.
  - Values are Decimal, parsed from the API's decimal strings. A published "0.0" is a value.
    The API omits blank cells, so a blank produces no row; blanks are counted per indicator.
  - Period: "January–December 2025", as the report defines the survey period (PDF page 32).
  - Two locators per observation: `locator` = the API record; `source_table` + `report_page`
    + `report_page_label` = where the report prints it (plfs_report_map.py).
  - observations.source_id = the API file's source row.
  - Current values are read through the `latest_observations` view (ADR 0021).
  - Same value as the current one (from any source): skipped, never duplicated. So ingesting
    twice is a no-op.
  - Different value: a new row with revision + 1, but only if this file is a newer release
    than the current value's source (later retrieved_at AND a different release_label).
    Otherwise it is refused, including any change within the same source file.
"""

import json
import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from poneglyph.db.models import Observation, Series, Source, latest_observations
from poneglyph.dimensions import ActivityMeasure, AgeGroup, BreakdownType, Indicator, Sector, Sex
from poneglyph.ingest.plfs_files import PlfsApiFiles
from poneglyph.ingest.plfs_report_map import ReportLocation, report_location
from poneglyph.match.geography import find_geographies

logger = logging.getLogger(__name__)

# The survey period, as the report defines it (PDF page 32: "…the survey period
# January–December 2025"; PDF page 5: shifted to the January-December cycle from 2025).
PERIOD_START = date(2025, 1, 1)
PERIOD_END = date(2025, 12, 31)
PERIOD_LABEL = "January–December 2025"
EXPECTED_YEAR = "PLFS 2025"
EXPECTED_YEAR_TYPE = "Calendar Year"
EXPECTED_FREQUENCY = "Annually"
EXPECTED_UNIT = "%"

EXPECTED_INDICATOR_LABEL = {
    Indicator.LFPR: "LFPR (Labour Force Participation Rate, in per cent)",
    Indicator.WPR: "WPR (Worker Population Ratio, in per cent)",
    Indicator.UR: "UR (Unemployment Rate, in per cent)",
}
MEASURE_LABELS = {"PS+SS": ActivityMeasure.PS_SS, "CWS": ActivityMeasure.CWS}
AGE_LABELS = {
    "15-29 years": AgeGroup.AGE_15_29,
    "15-59 years": AgeGroup.AGE_15_59,
    "15 years and above": AgeGroup.AGE_15_PLUS,
    "All ages": AgeGroup.ALL_AGES,
}
SEX_LABELS = {"male": Sex.MALE, "female": Sex.FEMALE, "person": Sex.PERSON}
SECTOR_LABELS = {"rural": Sector.RURAL, "urban": Sector.URBAN, "rural + urban": Sector.RURAL_URBAN}
BREAKDOWN_FIELDS = {
    "General_Education": BreakdownType.EDUCATION,
    "socialGroup": BreakdownType.SOCIAL_GROUP,
    "religion": BreakdownType.RELIGION,
}
# Education rows have AgeGroup null in the API; Tables 22-24 are titled "for persons of age
# 15 years and above" (docs/datasets/plfs.md), so they are stored as 15+.
EDUCATION_AGE = AgeGroup.AGE_15_PLUS
DECIMAL_STRING = re.compile(r"^\d+(\.\d+)?$")

# Definitions quoted from the report (docs/datasets/plfs.md, "Definitions").
INDICATOR_DEFINITIONS = {
    Indicator.LFPR: (
        "The Labour Force Participation Rate (LFPR) is defined as the percentage of persons in "
        "the labour force among the persons in the population. (Annual Report, PLFS, 2025, "
        "PDF page 40)"
    ),
    Indicator.WPR: (
        "Worker Population Ratio (WPR) is the percentage of persons employed among the persons "
        "in the population. (Annual Report, PLFS, 2025, PDF page 43)"
    ),
    Indicator.UR: (
        "Unemployment rate (UR) is defined as the percentage of unemployed persons in the "
        "labour force. (Annual Report, PLFS, 2025, PDF page 55)"
    ),
}
MEASURE_DEFINITIONS = {
    ActivityMeasure.PS_SS: (
        "The labour force according to the usual status (ps+ss) is obtained by considering the "
        "usual principal status and the subsidiary status together. (PDF page 39)"
    ),
    ActivityMeasure.CWS: (
        "The labour force according to the current weekly status approach is derived by "
        "considering those who worked for at least 1 hour or was seeking/ available for work "
        "for at least 1 hour on any day during the 7 days preceding the date of survey. "
        "(PDF page 39)"
    ),
}
MEASURE_NAMES = {ActivityMeasure.PS_SS: "usual status (ps+ss)", ActivityMeasure.CWS: "CWS"}
AGE_NAMES = {
    AgeGroup.AGE_15_29: "age 15-29",
    AgeGroup.AGE_15_59: "age 15-59",
    AgeGroup.AGE_15_PLUS: "age 15 and above",
    AgeGroup.ALL_AGES: "all ages",
}
SECTOR_NAMES = {Sector.RURAL: "rural", Sector.URBAN: "urban", Sector.RURAL_URBAN: "rural + urban"}


class PlfsIngestError(Exception):
    """Ingestion can't continue without guessing (e.g. a stored value changed)."""


@dataclass(frozen=True)
class SeriesKey:
    indicator: Indicator
    measure: ActivityMeasure
    age_group: AgeGroup
    sex: Sex
    sector: Sector
    breakdown_type: BreakdownType | None
    breakdown_value: str | None


@dataclass
class IndicatorCounts:
    records: int = 0
    created: int = 0
    already_present: int = 0
    blank: int = 0
    unparseable: int = 0
    series_created: int = 0
    revised: int = 0  # new rows with revision + 1 (ADR 0021)


@dataclass
class IngestReport:
    counts: dict[Indicator, IndicatorCounts] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)  # one line per unparseable record


class UnparseableRecord(ValueError):
    """A record that can't be mapped without guessing."""


def lookup[T](mapping: dict[str, T], record: dict[str, Any], name: str) -> T:
    """The mapped value of record[name], or UnparseableRecord for an unknown label."""
    label = record.get(name)
    if not isinstance(label, str) or label not in mapping:
        raise UnparseableRecord(f"{name}={label!r}")
    return mapping[label]


def series_key(indicator: Indicator, record: dict[str, Any]) -> SeriesKey:
    """Map one API record's labels to dimension values, or raise UnparseableRecord."""
    checks = {
        "indicator": EXPECTED_INDICATOR_LABEL[indicator],
        "year": EXPECTED_YEAR,
        "year_type": EXPECTED_YEAR_TYPE,
        "frequency": EXPECTED_FREQUENCY,
        "unit": EXPECTED_UNIT,
    }
    for name, expected in checks.items():
        if record.get(name) != expected:
            raise UnparseableRecord(f"{name}={record.get(name)!r}, expected {expected!r}")

    breakdowns = [(f, record.get(f)) for f in BREAKDOWN_FIELDS if record.get(f) is not None]
    if len(breakdowns) > 1:
        raise UnparseableRecord(f"more than one breakdown: {breakdowns}")
    breakdown_type = BREAKDOWN_FIELDS[breakdowns[0][0]] if breakdowns else None
    breakdown_value = str(breakdowns[0][1]) if breakdowns else None

    age_label = record.get("AgeGroup")
    if age_label is None and breakdown_type is BreakdownType.EDUCATION:
        age_group = EDUCATION_AGE
    elif age_label in AGE_LABELS:
        age_group = AGE_LABELS[age_label]
    else:
        raise UnparseableRecord(f"AgeGroup={age_label!r}")

    measure = lookup(MEASURE_LABELS, record, "weekly_status")
    sex = lookup(SEX_LABELS, record, "gender")
    sector = lookup(SECTOR_LABELS, record, "sector")
    return SeriesKey(indicator, measure, age_group, sex, sector, breakdown_type, breakdown_value)


def parse_value(raw: object) -> Decimal | None:
    """Decimal from the API's string, None for a blank. Anything else is unparseable."""
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str) or not DECIMAL_STRING.match(raw):
        raise UnparseableRecord(f"value={raw!r} is not a decimal string")
    return Decimal(raw)


def series_code(key: SeriesKey) -> str:
    """Readable label derived from the dimension columns (ADR 0020). Never parsed."""
    parts = ["plfs", key.indicator.value.lower(), key.measure.value, key.age_group.value]
    parts += [key.sex.value, key.sector.value]
    if key.breakdown_type is not None and key.breakdown_value is not None:
        slug = re.sub(r"[^a-z0-9]+", "_", key.breakdown_value.lower()).strip("_")
        parts.append(f"{key.breakdown_type.value}={slug}")
    return ".".join(parts)


def new_series(key: SeriesKey) -> Series:
    breakdown = f", {key.breakdown_type.value}: {key.breakdown_value}" if key.breakdown_type else ""
    population = (
        f"persons, {AGE_NAMES[key.age_group]}, {key.sex.value}, {SECTOR_NAMES[key.sector]}"
        f"{breakdown}"
    )
    return Series(
        code=series_code(key),
        name=(
            f"{key.indicator.value}, {MEASURE_NAMES[key.measure]}, {AGE_NAMES[key.age_group]}, "
            f"{key.sex.value}, {SECTOR_NAMES[key.sector]}{breakdown}"
        ),
        unit=EXPECTED_UNIT,
        definition_text=(
            f"{INDICATOR_DEFINITIONS[key.indicator]} {MEASURE_DEFINITIONS[key.measure]}"
        ),
        population=population,
        indicator=key.indicator.value,
        activity_measure=key.measure.value,
        age_group=key.age_group.value,
        sex=key.sex.value,
        sector=key.sector.value,
        breakdown_type=key.breakdown_type.value if key.breakdown_type else None,
        breakdown_value=key.breakdown_value,
    )


def key_of(series: Series) -> SeriesKey:
    """The dimension key of a stored PLFS series (all five dimensions must be set)."""
    dims = (series.indicator, series.activity_measure, series.age_group, series.sex, series.sector)
    indicator, measure, age_group, sex, sector = dims
    if indicator is None or measure is None or age_group is None or sex is None or sector is None:
        raise PlfsIngestError(f"series {series.code} is missing a dimension: {dims}")
    return SeriesKey(
        Indicator(indicator),
        ActivityMeasure(measure),
        AgeGroup(age_group),
        Sex(sex),
        Sector(sector),
        BreakdownType(series.breakdown_type) if series.breakdown_type else None,
        series.breakdown_value,
    )


def series_for_keys(
    session: Session, keys: set[SeriesKey], counts: IndicatorCounts
) -> dict[SeriesKey, Series]:
    """Existing series for these keys, creating the missing ones (one query, one flush)."""
    indicators = {k.indicator.value for k in keys}
    existing = session.scalars(select(Series).where(Series.indicator.in_(indicators)))
    by_key = {key_of(s): s for s in existing}
    missing = [new_series(k) for k in sorted(keys - by_key.keys(), key=series_code)]
    session.add_all(missing)
    session.flush()
    counts.series_created += len(missing)
    by_key.update({key_of(s): s for s in missing})
    return by_key


@dataclass(frozen=True)
class ParsedRecord:
    """One API record after label mapping, before it touches the database."""

    index: int
    record: dict[str, Any]
    key: SeriesKey
    value: Decimal | None
    geography_id: int
    location: ReportLocation


def api_locator(path: Path, index: int, record: dict[str, Any]) -> str:
    """The first locator: which record of which API file."""
    keys = (
        "state",
        "gender",
        "sector",
        "AgeGroup",
        "weekly_status",
        "religion",
        "socialGroup",
        "General_Education",
    )
    fields = "; ".join(f"{k}={record.get(k)}" for k in keys if record.get(k) is not None)
    return f"{path.name} data[{index}]: {fields}"


@dataclass(frozen=True)
class LatestValue:
    """The current (highest-revision) observation for one series and place."""

    value: Decimal
    revision: int
    source_id: int


def latest_values(session: Session) -> dict[tuple[int, int], LatestValue]:
    """Current values for the PLFS 2025 period, read through `latest_observations`."""
    view = latest_observations.c
    rows = session.execute(
        select(view.series_id, view.geography_id, view.value, view.revision, view.source_id).where(
            view.period_start == PERIOD_START, view.period_end == PERIOD_END
        )
    )
    return {
        (series_id, geography_id): LatestValue(value, revision, source_id)
        for series_id, geography_id, value, revision, source_id in rows
    }


def is_newer_release(new: Source, old: Source) -> bool:
    """ADR 0021: a revision needs a later download AND a different release label."""
    return new.retrieved_at > old.retrieved_at and new.release_label != old.release_label


def parse_records(
    session: Session,
    indicator: Indicator,
    path: Path,
    counts: IndicatorCounts,
    report: IngestReport,
) -> list[ParsedRecord]:
    """Pass 1: map every record's labels. Unparseable records are logged and counted."""
    records: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["data"]
    geography_cache: dict[str, int] = {}
    parsed: list[ParsedRecord] = []
    for index, record in enumerate(records):
        counts.records += 1
        try:
            key = series_key(indicator, record)
            value = parse_value(record.get("value"))
            name = str(record.get("state"))
            if name not in geography_cache:
                matches = find_geographies(session, name)
                if len(matches) != 1:
                    raise UnparseableRecord(f"state={name!r} matches {len(matches)} geographies")
                geography_cache[name] = matches[0].id
            location = report_location(
                key.indicator,
                key.measure,
                key.age_group,
                key.sex,
                key.sector,
                key.breakdown_type,
                key.breakdown_value,
            )
            if location is None:
                raise UnparseableRecord(f"no report table/page for {key}")
        except UnparseableRecord as exc:
            counts.unparseable += 1
            message = f"{path.name} data[{index}]: {exc}"
            report.problems.append(message)
            logger.warning("unparseable PLFS record: %s", message)
            continue
        parsed.append(ParsedRecord(index, record, key, value, geography_cache[name], location))
    return parsed


def ingest_indicator(
    session: Session, indicator: Indicator, path: Path, source: Source, report: IngestReport
) -> None:
    counts = IndicatorCounts()
    report.counts[indicator] = counts
    parsed = parse_records(session, indicator, path, counts, report)

    # Pass 2: series (one query, one flush), then observations.
    series_by_key = series_for_keys(session, {p.key for p in parsed}, counts)
    latest = latest_values(session)
    source_cache: dict[int, Source] = {}
    # For counting blanks: which places have a value, per series and per breakdown group.
    places_by_series: dict[int, set[int]] = defaultdict(set)
    places_by_group: dict[BreakdownType | None, set[int]] = defaultdict(set)
    group_of_series: dict[int, BreakdownType | None] = {}

    for item in parsed:
        series = series_by_key[item.key]
        group_of_series[series.id] = item.key.breakdown_type
        places_by_group[item.key.breakdown_type].add(item.geography_id)
        if item.value is None:
            counts.blank += 1
            continue
        places_by_series[series.id].add(item.geography_id)

        where = f"{path.name} data[{item.index}]"
        previous = latest.get((series.id, item.geography_id))
        revision = 1
        if previous is not None:
            if previous.value == item.value:
                # Same value (from this or an earlier source): never duplicated.
                counts.already_present += 1
                continue
            if previous.source_id == source.id:
                raise PlfsIngestError(
                    f"{where}: stored value {previous.value} differs from {item.value} for the "
                    "same source; a registered file can't change"
                )
            if previous.source_id not in source_cache:
                old_source = session.get(Source, previous.source_id)
                if old_source is None:
                    raise PlfsIngestError(f"{where}: source {previous.source_id} not found")
                source_cache[previous.source_id] = old_source
            old = source_cache[previous.source_id]
            if not is_newer_release(source, old):
                raise PlfsIngestError(
                    f"{where}: value {item.value} differs from {previous.value} (revision "
                    f"{previous.revision}, release {old.release_label!r}, retrieved "
                    f"{old.retrieved_at:%Y-%m-%d}), but this file is not a newer release "
                    f"(release {source.release_label!r}, retrieved "
                    f"{source.retrieved_at:%Y-%m-%d}). Register a newer release under its "
                    "own release label to record a revision (ADR 0021)"
                )
            revision = previous.revision + 1
            counts.revised += 1
        session.add(
            Observation(
                series_id=series.id,
                geography_id=item.geography_id,
                source_id=source.id,
                period_start=PERIOD_START,
                period_end=PERIOD_END,
                period_label=PERIOD_LABEL,
                value=item.value,
                source_table=item.location.table,
                locator=api_locator(path, item.index, item.record),
                report_page=item.location.pdf_page,
                report_page_label=item.location.printed_page,
                revision=revision,
            )
        )
        latest[(series.id, item.geography_id)] = LatestValue(item.value, revision, source.id)
        if revision == 1:
            counts.created += 1

    # Blanks the API omits: places that have values elsewhere in the same breakdown group
    # but none in this series (e.g. Chandigarh's rural cells).
    for series_id, group in group_of_series.items():
        counts.blank += len(places_by_group[group] - places_by_series[series_id])
    session.flush()


def ingest_plfs(
    session: Session, files: PlfsApiFiles, sources: dict[Indicator, Source]
) -> IngestReport:
    """Ingest LFPR, WPR and UR. `sources` gives each file's registered source row."""
    report = IngestReport()
    for indicator in Indicator:
        ingest_indicator(
            session, indicator, files.indicators[indicator.value], sources[indicator], report
        )
    return report


def registered_sources(
    session: Session, files: PlfsApiFiles, repo_root: Path
) -> dict[Indicator, Source]:
    """The source row of each indicator file, found by its data/raw path (P06)."""
    sources: dict[Indicator, Source] = {}
    for indicator in Indicator:
        raw_path = files.indicators[indicator.value].resolve().relative_to(repo_root.resolve())
        source = session.scalar(select(Source).where(Source.raw_path == raw_path.as_posix()))
        if source is None:
            raise PlfsIngestError(f"{raw_path} is not registered; run `poneglyph ingest register`")
        sources[indicator] = source
    return sources


def counts_table(report: IngestReport) -> str:
    """Per-indicator counts for the CLI."""
    lines = [
        f"{'indicator':<9} {'records':>8} {'created':>8} {'revised':>8} {'present':>8} "
        f"{'blank':>6} {'unparse':>8} {'series+':>8}"
    ]
    total: Counter[str] = Counter()
    for indicator, c in report.counts.items():
        lines.append(
            f"{indicator.value:<9} {c.records:>8} {c.created:>8} {c.revised:>8} "
            f"{c.already_present:>8} {c.blank:>6} {c.unparseable:>8} {c.series_created:>8}"
        )
        total.update(
            records=c.records,
            created=c.created,
            revised=c.revised,
            present=c.already_present,
            blank=c.blank,
            unparseable=c.unparseable,
            series=c.series_created,
        )
    lines.append(
        f"{'total':<9} {total['records']:>8} {total['created']:>8} {total['revised']:>8} "
        f"{total['present']:>8} {total['blank']:>6} {total['unparseable']:>8} "
        f"{total['series']:>8}"
    )
    return "\n".join(lines)
