"""Build the claim worksheet for the 22 GUIDE.md slots (eval/claims/GUIDE.md).

Writes:
  - eval/claims/worksheet.md: one line per slot with the expected verdict, the facts to state,
    the value and unit, how the value was chosen, and the report table and page of every value;
  - eval/claims/worksheet-for-chatgpt.txt: the same slots with only what is needed to phrase
    each sentence (no verdicts, tags, rules or pages).

Where values come from:
  - the dev database (the `latest_observations` view, read with `rows_for`), and
  - for the three slots whose value isn't ingested, the report PDF in data/raw: the 2024
    all-India figures in Statements 1, 4 and 16, and the usual principal status (ps) tables
    16.1-18.1.

Checks (the script stops on any failure):
  - every planned claim is built as the Claim the extractor should produce and run through
    the real path: resolve -> rows_for -> decide. A candidate whose verdict (and rule) differs
    from the slot's is dropped and the next candidate is tried; dropped ones are reported;
  - every value used is re-read from the PDF with the golden reader's read()
    (scripts/read_golden_cells.py: pdfplumber cell, cross-checked against the page text) and
    must equal the stored value. Cells in the golden sample (tests/golden/plfs.yaml) are marked;
  - the variety rules below.

Usage (from the repo root, with the dev database running and ingested):
    uv run python scripts/build_claim_worksheet.py [--pdf PATH] [--out-dir eval/claims]
"""

import argparse
import hashlib
import importlib.util
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pdfplumber
import yaml
from sqlalchemy.orm import Session

from poneglyph.config import get_settings, tolerance_config
from poneglyph.db.observations import rows_for
from poneglyph.db.session import make_engine
from poneglyph.dimensions import ActivityMeasure, AgeGroup, BreakdownType, Indicator, Sector, Sex
from poneglyph.extract.claim import Claim, ClarificationReason, Comparison, Unit
from poneglyph.match.matcher import AliasMatcher, resolve
from poneglyph.match.period import canonical_period
from poneglyph.match.types import MatchStatus
from poneglyph.pipeline import data_fingerprint
from poneglyph.verdict.engine import decide
from poneglyph.verdict.framing import (
    DIMENSIONS,
    Definition,
    accepted_definitions,
    find,
    framing_definition,
    neighbours,
)
from poneglyph.verdict.tolerance import (
    ToleranceConfig,
    matches,
    misleading_band,
    supported_band,
)
from poneglyph.verdict.types import MisleadingRule, Outcome, Row, Verdict

REPO = Path(__file__).resolve().parents[1]
DEFAULT_PDF = REPO / "data/raw/plfs/plfs_2025_annual_report_rev.pdf"
GOLDEN_FILE = REPO / "tests/golden/plfs.yaml"
PERIOD = "2025"
APPENDIX_OFFSET = 77  # printed page "A-n" = PDF page - 77 (docs/datasets/plfs.md)

METRIC_TEXT = {
    Indicator.LFPR: "labour force participation rate",
    Indicator.WPR: "worker population ratio",
    Indicator.UR: "unemployment rate",
}
LONG_NAME = {  # as the report prints it in Tables 48 and 50
    Indicator.LFPR: "Labour Force Participation Rate (LFPR)",
    Indicator.WPR: "Worker Population Ratio (WPR)",
    Indicator.UR: "Unemployment Rate (UR)",
}
WORDS: dict[Any, str] = {
    ActivityMeasure.PS_SS: "usual status (ps+ss)",
    ActivityMeasure.CWS: "current weekly status",
    ActivityMeasure.PS: "usual principal status (ps only)",
    AgeGroup.ALL_AGES: "all ages",
    AgeGroup.AGE_15_PLUS: "age 15 and above",
    AgeGroup.AGE_15_29: "age 15-29",
    AgeGroup.AGE_15_59: "age 15-59",
    Sex.MALE: "male",
    Sex.FEMALE: "female",
    Sex.PERSON: "persons",
    Sector.RURAL: "rural",
    Sector.URBAN: "urban",
    Sector.RURAL_URBAN: "rural + urban",
}
DIMENSION_WORD = {
    "sex": "sex",
    "sector": "sector",
    "activity_measure": "activity measure",
    "age_group": "age group",
}
# Columns of the State/UT tables (16.0-18.0, 16.1-18.1, 30-32) and Tables 48/50.
STATE_COLUMNS = [
    (sector, sex)
    for sector in (Sector.RURAL, Sector.URBAN, Sector.RURAL_URBAN)
    for sex in (Sex.MALE, Sex.FEMALE, Sex.PERSON)
]
# PDF pages of the comparative Statements (all-India, 2022-2025) and the ps-only tables.
STATEMENT_PAGE = {Indicator.LFPR: 40, Indicator.WPR: 43, Indicator.UR: 55}
STATEMENT_NAME = {
    Indicator.LFPR: "Statement 1",
    Indicator.WPR: "Statement 4",
    Indicator.UR: "Statement 16",
}
PS_ONLY_TABLE = {
    Indicator.LFPR: ("16.1", 146),
    Indicator.WPR: ("17.1", 151),
    Indicator.UR: ("18.1", 156),
}
VERDICT_WORDS = (
    "supported",
    "contradicted",
    "misleading",
    "not verifiable",
    "not_verifiable",
    "out of scope",
    "out_of_scope",
    "needs clarification",
    "needs_clarification",
)


def load_golden_reader() -> ModuleType:
    """scripts/read_golden_cells.py, the reader the golden tests' values came from."""
    path = REPO / "scripts" / "read_golden_cells.py"
    spec = importlib.util.spec_from_file_location("read_golden_cells", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WorksheetError(Exception):
    pass


# --- what a worksheet line holds ------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    """One value used, and where the report prints it."""

    what: str  # e.g. "stated value", "framing row", "neighbour row"
    value: str  # as the report prints it
    table: str
    pdf_page: int
    printed_page: str
    row_label: str
    column: str
    golden: str | None = None  # golden sample id (tests/golden/plfs.yaml), if any
    blank: bool = False  # a blank cell (no published value)

    def cite(self) -> str:
        where = (
            f"{self.table}, PDF p.{self.pdf_page} ({self.printed_page}), row "
            f"'{self.row_label}', {self.column}"
        )
        shown = "blank cell" if self.blank else self.value
        golden = f", golden {self.golden}" if self.golden else ""
        return f"{self.what}: {shown} — {where} — PDF ✓{golden}"


@dataclass
class Plan:
    slot: str
    expected: Outcome
    rule: MisleadingRule | None
    tags: list[str]
    indicator: Indicator | None
    place: str | None
    period: str | None
    stated: dict[str, Any]  # dimension -> enum value the claim states
    unstated: list[str]
    value: str | None
    unit: Unit | None
    comparison: Comparison | None
    how: str
    sources: list[Source]
    metric_text: str | None = None  # overrides METRIC_TEXT (breakdowns, health indicator)
    breakdown_words: str | None = None
    baseline_period: str | None = None
    baseline_value: str | None = None
    out_of_scope: bool = False
    needs_clarification: bool = False
    clarification_reason: ClarificationReason | None = None
    extra_facts: str = ""  # free wording for the facts (changes, scope, vague claims)
    extra_place: str | None = None  # a State/UT whose value is used but isn't the claim's place
    verdict: Verdict | None = field(default=None, repr=False)


def claim_of(plan: Plan) -> Claim:
    """The Claim an extractor should produce for this plan's sentence."""
    metric = plan.metric_text or (METRIC_TEXT[plan.indicator] if plan.indicator else None)
    stated = plan.stated
    return Claim(
        metric=None if plan.out_of_scope or plan.needs_clarification else metric,
        place=None if plan.out_of_scope or plan.needs_clarification else plan.place,
        period=None if plan.out_of_scope or plan.needs_clarification else plan.period,
        baseline_period=plan.baseline_period,
        comparison=plan.comparison,
        value=Decimal(plan.value) if plan.value is not None else None,
        unit=plan.unit,
        approximate=False,
        sex=stated.get("sex"),
        sector=stated.get("sector"),
        activity_measure=stated.get("activity_measure"),
        age_group=stated.get("age_group"),
        out_of_scope=plan.out_of_scope,
        needs_clarification=plan.needs_clarification,
        clarification_reason=plan.clarification_reason,
    )


# --- pure helpers (unit-tested in tests/test_claim_worksheet.py) ----------------------------


def one_decimal(value: Decimal) -> str:
    return f"{value:.1f}"


def rounded_claim(stored: Decimal, tolerance: ToleranceConfig) -> Decimal | None:
    """A whole-number claim for `stored` that is visibly rounded (at least 0.2 away) and still
    inside the SUPPORTED band; None if the stored value doesn't allow one."""
    claimed = Decimal(int(stored.to_integral_value()))
    gap = abs(stored - claimed)
    if gap < Decimal("0.2"):
        return None
    return claimed if matches(claimed, stored, supported_band(claimed, tolerance)) else None


def clear_of_bands(
    value: Decimal,
    accepted_rows: Sequence[Row],
    neighbour_rows: Sequence[Row],
    tolerance: ToleranceConfig,
) -> bool:
    """True if `value` is outside the SUPPORTED band of every accepted framing row and outside
    the misleading band of every one-dimension neighbour (the engine's own bands)."""
    if any(matches(value, row.value, supported_band(value, tolerance)) for row in accepted_rows):
        return False
    band = misleading_band(value, tolerance)
    return not any(matches(value, row.value, band) for row in neighbour_rows)


def contradicted_candidates(stored: Decimal) -> list[Decimal]:
    """Wrong values near the stored one, one decimal, whole-point steps, alternating sides."""
    candidates: list[Decimal] = []
    for step in range(2, 15):
        for sign in (1, -1):
            value = stored + sign * step
            if Decimal(0) < value < Decimal(100):
                candidates.append(value.quantize(Decimal("0.1")))
    return candidates


def chatgpt_line_is_neutral(line: str) -> bool:
    """A ChatGPT line must not give away the verdict."""
    lowered = line.casefold()
    return not any(word in lowered for word in VERDICT_WORDS)


# --- the database side ----------------------------------------------------------------------


class Data:
    def __init__(self, session: Session, tolerance: ToleranceConfig) -> None:
        self.session = session
        self.tolerance = tolerance
        self.matcher = AliasMatcher.from_session(session)
        label = canonical_period(PERIOD)
        assert label is not None
        self.period_label = label
        self.rows = {ind: rows_for(session, ind, [label]) for ind in Indicator}

    def geography(self, name: str) -> int:
        match = self.matcher.match_place(name)
        if match.status is not MatchStatus.HIT:
            raise WorksheetError(f"place {name!r}: {match.status}")
        return match.geographies[0].id

    def row(
        self,
        indicator: Indicator,
        place: str,
        measure: ActivityMeasure = ActivityMeasure.PS_SS,
        age: AgeGroup = AgeGroup.ALL_AGES,
        sex: Sex = Sex.PERSON,
        sector: Sector = Sector.RURAL_URBAN,
        breakdown: tuple[BreakdownType, str] | None = None,
    ) -> Row | None:
        wanted = Definition(
            indicator,
            self.period_label,
            measure,
            age,
            sex,
            sector,
            breakdown[0] if breakdown else None,
            breakdown[1] if breakdown else None,
        )
        return find(self.rows[indicator], self.geography(place), wanted)

    def decide(self, plan: Plan) -> Verdict:
        resolution = resolve(claim_of(plan), self.matcher)
        claim, metric, place = resolution.claim, resolution.metric, resolution.place
        rows: list[Row] = []
        if metric is not None and metric.status is MatchStatus.HIT:
            periods = [
                label
                for label in (
                    canonical_period(claim.period or ""),
                    canonical_period(claim.baseline_period or ""),
                )
                if label is not None
            ]
            rows = rows_for(self.session, metric.indicators[0], periods)
        return decide(claim, metric, place, rows, self.tolerance)

    def band_rows(self, plan: Plan) -> tuple[list[Row], list[Row]]:
        """The accepted framing rows and the one-dimension neighbours for a level claim."""
        assert plan.indicator is not None and plan.place is not None
        stated = {dim: plan.stated.get(dim) for dim in DIMENSIONS}
        f = framing_definition(plan.indicator, self.period_label, stated, None)
        geography = self.geography(plan.place)
        rows = self.rows[plan.indicator]
        accepted = [
            row
            for definition in accepted_definitions(f, stated)
            if (row := find(rows, geography, definition)) is not None
        ]
        near = [
            row
            for dimension in DIMENSIONS
            for definition in neighbours(f, dimension)
            if (row := find(rows, geography, definition)) is not None
        ]
        return accepted, near


# --- the PDF side ---------------------------------------------------------------------------


class Pdf:
    def __init__(self, path: Path, data: Data) -> None:
        self.reader = load_golden_reader()
        self.pdf = pdfplumber.open(path)
        self.data = data
        self.golden = yaml.safe_load(GOLDEN_FILE.read_text(encoding="utf-8"))
        self._labels: dict[int, dict[int, str]] = {}

    def printed_page(self, page: int) -> str:
        if page > 100:
            return f"A-{page - APPENDIX_OFFSET}"
        lines = [
            line
            for line in (self.pdf.pages[page - 1].extract_text() or "").splitlines()
            if line.strip()
        ]
        return lines[-1].strip() if lines and lines[-1].strip().isdigit() else "?"

    def row_label(self, page: int, geography_id: int) -> str:
        """The row label the State/UT table prints for this geography on this page."""
        if page not in self._labels:
            table = self.pdf.pages[page - 1].extract_tables()[0]
            labels: dict[int, str] = {}
            for row in table:
                label = self.reader.clean(row[0])
                if not label:
                    continue
                match = self.data.matcher.match_place(label)
                if match.status is MatchStatus.HIT:
                    labels[match.geographies[0].id] = label
            self._labels[page] = labels
        if geography_id not in self._labels[page]:
            raise WorksheetError(f"PDF p.{page}: no row for geography {geography_id}")
        return self._labels[page][geography_id]

    def golden_id(self, page: int, label: str, column: int) -> str | None:
        for item in self.golden:
            if (
                item["pdf_page"] == page
                and item["row"] == label
                and item["column"].startswith(f"({column + 1})")
            ):
                return str(item["id"])
        return None

    def cell(self, page: int, label: str, column: int) -> str | None:
        value, _title = self.reader.read(self.pdf, page, label, column)
        return value

    def source_for_row(self, row: Row, what: str) -> Source:
        """Re-read a stored row's value from the PDF; it must equal the stored value."""
        if row.report_page is None or row.report_table is None:
            raise WorksheetError(f"{row.series_code}: no report locator")
        page = row.report_page
        column = STATE_COLUMNS.index((row.sector, row.sex)) + 1
        if row.breakdown_type in (BreakdownType.SOCIAL_GROUP, BreakdownType.RELIGION):
            age = "all age" if row.age_group is AgeGroup.ALL_AGES else "15 years and above"
            label = f"{LONG_NAME[row.indicator]} for persons of {age}"
        elif row.breakdown_type is None:
            label = self.row_label(page, row.geography_id)
        else:
            raise WorksheetError(f"breakdown {row.breakdown_type} isn't read by this script")
        printed = self.cell(page, label, column)
        if printed is None or Decimal(printed) != row.value:
            raise WorksheetError(
                f"PDF p.{page} {label!r} col {column + 1}: report {printed!r} != stored {row.value}"
            )
        sector, sex = STATE_COLUMNS[column - 1]
        return Source(
            what=what,
            value=printed,
            table=row.report_table,
            pdf_page=page,
            printed_page=self.printed_page(page),
            row_label=label,
            column=f"col ({column + 1}) {WORDS[sector]} {WORDS[sex]}",
            golden=self.golden_id(page, label, column),
        )

    def blank_cell(self, row: Row, sector: Sector, what: str) -> Source:
        """Prove a cell is blank in the report (same page and row as `row`)."""
        assert row.report_page is not None
        page = row.report_page
        label = self.row_label(page, row.geography_id)
        column = STATE_COLUMNS.index((sector, row.sex)) + 1
        printed = self.cell(page, label, column)
        if printed is not None:
            raise WorksheetError(
                f"PDF p.{page} {label!r} col {column + 1} isn't blank: {printed!r}"
            )
        return Source(
            what=what,
            value="",
            table=row.report_table,
            pdf_page=page,
            printed_page=self.printed_page(page),
            row_label=label,
            column=f"col ({column + 1}) {WORDS[sector]} {WORDS[row.sex]}",
            blank=True,
        )

    def ps_only(self, indicator: Indicator, place: str, sex: Sex, sector: Sector) -> Source:
        """A usual principal status (ps only, all ages) value from Tables 16.1-18.1."""
        table, page = PS_ONLY_TABLE[indicator]
        label = self.row_label(page, self.data.geography(place))
        column = STATE_COLUMNS.index((sector, sex)) + 1
        printed = self.cell(page, label, column)
        if printed is None:
            raise WorksheetError(f"PDF p.{page} {label!r}: blank ps-only cell")
        return Source(
            what="stated value (ps only, all ages; not ingested)",
            value=printed,
            table=f"Table ({table})",
            pdf_page=page,
            printed_page=self.printed_page(page),
            row_label=label,
            column=f"col ({column + 1}) {WORDS[sector]} {WORDS[sex]}",
        )

    def statement(
        self, indicator: Indicator
    ) -> dict[tuple[int, ActivityMeasure, Sector, Sex], str]:
        """All-India values by (year, measure, sector, sex) from Statement 1, 4 or 16."""
        page = STATEMENT_PAGE[indicator]
        text = self.pdf.pages[page - 1].extract_text() or ""
        number = r"(\d+\.\d)"
        values: dict[tuple[int, ActivityMeasure, Sector, Sex], str] = {}
        if indicator is Indicator.UR:  # blocks per year; 9 columns (sector x sex)
            year = 0
            for line in text.splitlines():
                if m := re.fullmatch(r"PLFS (\d{4})", line.strip()):
                    year = int(m.group(1))
                elif m := re.fullmatch(rf"(?:usual status )?UR((?: {number}){{9}})", line.strip()):
                    measure = (
                        ActivityMeasure.PS_SS
                        if line.strip().startswith("usual")
                        else ActivityMeasure.CWS
                    )
                    for (sector, sex), value in zip(STATE_COLUMNS, m.group(1).split(), strict=True):
                        values[(year, measure, sector, sex)] = value
        else:  # sector blocks; rows by sex; columns 2025 ps+ss, 2025 CWS, 2024 ..., 2022 ...
            sector_of = {
                "rural": Sector.RURAL,
                "urban": Sector.URBAN,
                "rural+urban": Sector.RURAL_URBAN,
            }
            sector: Sector | None = None
            for line in text.splitlines():
                key = line.strip().casefold()
                if key in sector_of:
                    sector = sector_of[key]
                elif sector and (
                    m := re.fullmatch(rf"(male|female|person)((?: {number}){{8}})", line.strip())
                ):
                    numbers = m.group(2).split()
                    for i, year in enumerate((2025, 2024, 2023, 2022)):
                        values[(year, ActivityMeasure.PS_SS, sector, Sex(m.group(1)))] = numbers[
                            2 * i
                        ]
                        values[(year, ActivityMeasure.CWS, sector, Sex(m.group(1)))] = numbers[
                            2 * i + 1
                        ]
        if len(values) != 4 * 2 * 9:
            raise WorksheetError(
                f"{STATEMENT_NAME[indicator]}: parsed {len(values)} values, expected 72"
            )
        return values

    def statement_age(
        self, indicator: Indicator, values: dict[tuple[int, ActivityMeasure, Sector, Sex], str]
    ) -> AgeGroup:
        """Which stored age group the Statement's 2025 columns are: every cell must match."""
        for age in (AgeGroup.ALL_AGES, AgeGroup.AGE_15_PLUS):
            ok = True
            for (year, measure, sector, sex), printed in values.items():
                if year != 2025:
                    continue
                row = self.data.row(indicator, "All India", measure, age, sex, sector)
                if row is None or row.value != Decimal(printed):
                    ok = False
                    break
            if ok:
                return age
        raise WorksheetError(f"{STATEMENT_NAME[indicator]}: 2025 columns match no stored age group")

    def statement_source(
        self,
        indicator: Indicator,
        year: int,
        measure: ActivityMeasure,
        sector: Sector,
        sex: Sex,
        value: str,
        what: str,
    ) -> Source:
        page = STATEMENT_PAGE[indicator]
        return Source(
            what=what,
            value=value,
            table=STATEMENT_NAME[indicator],
            pdf_page=page,
            printed_page=self.printed_page(page),
            row_label=f"{WORDS[sector]} {sex.value}",
            column=f"PLFS {year}, {WORDS[measure]}",
        )


# --- the slots ------------------------------------------------------------------------------


def dims_words(stated: dict[str, Any]) -> str:
    return ", ".join(WORDS[value] for value in stated.values()) or "none"


def unstated_of(stated: dict[str, Any]) -> list[str]:
    return [DIMENSION_WORD[d] for d in DIMENSIONS if d not in stated]


class Builder:
    def __init__(self, data: Data, pdf: Pdf) -> None:
        self.data = data
        self.pdf = pdf
        self.dropped: list[str] = []

    def first(
        self, slot: str, candidates: Sequence[Any], make: Callable[[Any], Plan | None]
    ) -> Plan:
        """The first candidate whose plan exists and whose decide() gives the slot's verdict."""
        for candidate in candidates:
            try:
                plan = make(candidate)
            except WorksheetError as exc:
                self.dropped.append(f"{slot} {candidate}: {exc}")
                continue
            if plan is None:
                self.dropped.append(f"{slot} {candidate}: no usable value")
                continue
            verdict = self.data.decide(plan)
            if verdict.outcome is plan.expected and verdict.rule is plan.rule:
                plan.verdict = verdict
                return plan
            got = f"{verdict.outcome.value}/{verdict.reason.value}" + (
                f"/{verdict.rule.value}" if verdict.rule else ""
            )
            self.dropped.append(f"{slot} {candidate}: decide() gave {got}")
        raise WorksheetError(
            f"{slot}: no candidate gave the expected verdict (see the dropped list)"
        )

    # SUPPORTED ------------------------------------------------------------------------------

    def supported(
        self,
        slot: str,
        indicator: Indicator,
        place: str,
        stated: dict[str, Any],
        tags: list[str],
        how: str,
    ) -> Plan | None:
        row = self.data.row(
            indicator,
            place,
            stated.get("activity_measure", ActivityMeasure.PS_SS),
            stated.get("age_group", AgeGroup.ALL_AGES),
            stated.get("sex", Sex.PERSON),
            stated.get("sector", Sector.RURAL_URBAN),
        )
        if row is None:
            return None
        source = self.pdf.source_for_row(row, "stated value = matched row")
        return Plan(
            slot,
            Outcome.SUPPORTED,
            None,
            tags,
            indicator,
            place,
            PERIOD,
            stated,
            unstated_of(stated),
            source.value,
            Unit.PERCENT,
            Comparison.EQUALS,
            how,
            [source],
        )

    def build(self) -> list[Plan]:
        d, b = self.data, self
        plans: list[Plan] = []
        tol = d.tolerance

        plans.append(
            b.first(
                "SUPPORTED-1",
                ["Kerala", "Punjab", "Goa"],
                lambda p: b.supported(
                    "SUPPORTED-1",
                    Indicator.UR,
                    p,
                    {},
                    [],
                    "the stored headline value (ps+ss, all ages, persons, rural + urban)",
                ),
            )
        )
        plans.append(
            b.first(
                "SUPPORTED-2",
                ["All India"],
                lambda p: b.supported(
                    "SUPPORTED-2", Indicator.LFPR, p, {}, [], "the stored all-India headline value"
                ),
            )
        )

        def rounding(place: str) -> Plan | None:
            row = d.row(Indicator.WPR, place)
            if row is None:
                return None
            claimed = rounded_claim(row.value, tol)
            if claimed is None:
                return None
            source = self.pdf.source_for_row(row, "matched row (stated rounded to a whole number)")
            return Plan(
                "SUPPORTED-3",
                Outcome.SUPPORTED,
                None,
                ["rounding"],
                Indicator.WPR,
                place,
                PERIOD,
                {},
                unstated_of({}),
                str(claimed),
                Unit.PERCENT,
                Comparison.EQUALS,
                f"the stored value {source.value} rounded to {claimed}; |gap| = "
                f"{abs(row.value - claimed)} "
                f"≤ SUPPORTED band {supported_band(claimed, tol)}",
                [source],
            )

        plans.append(
            b.first(
                "SUPPORTED-3",
                [
                    "Rajasthan",
                    "Uttar Pradesh",
                    "Madhya Pradesh",
                    "Odisha",
                    "Jharkhand",
                    "Chhattisgarh",
                    "Telangana",
                    "Punjab",
                ],
                rounding,
            )
        )

        def age15_cws(place: str) -> Plan | None:
            row = d.row(Indicator.LFPR, place, ActivityMeasure.CWS, AgeGroup.AGE_15_PLUS)
            if row is None:
                return None
            source = self.pdf.source_for_row(row, "stated value = matched row (CWS, age 15+)")
            return Plan(
                "SUPPORTED-4",
                Outcome.SUPPORTED,
                None,
                [],
                Indicator.LFPR,
                place,
                PERIOD,
                {},
                unstated_of({}),
                source.value,
                Unit.PERCENT,
                Comparison.EQUALS,
                "the stored CWS, age 15+ value, with both measure and age unstated (ADR "
                "0018 search)",
                [source],
            )

        plans.append(b.first("SUPPORTED-4", ["Gujarat", "Karnataka", "Andhra Pradesh"], age15_cws))

        plans.append(
            b.first(
                "SUPPORTED-5",
                ["Assam", "Manipur", "Tripura"],
                lambda p: b.supported(
                    "SUPPORTED-5",
                    Indicator.UR,
                    p,
                    {"activity_measure": ActivityMeasure.CWS},
                    [],
                    'the stored CWS, all ages value; the claim says "current weekly status"',
                ),
            )
        )
        plans.append(
            b.first(
                "SUPPORTED-6",
                ["Tamil Nadu", "Telangana", "West Bengal"],
                lambda p: b.supported(
                    "SUPPORTED-6",
                    Indicator.WPR,
                    p,
                    {"sex": Sex.FEMALE, "age_group": AgeGroup.AGE_15_59},
                    [],
                    "the stored female, age 15-59 value; the claim says both",
                ),
            )
        )
        plans.append(
            b.first(
                "SUPPORTED-7",
                ["Delhi", "Jammu & Kashmir", "Puducherry"],
                lambda p: b.supported(
                    "SUPPORTED-7",
                    Indicator.UR,
                    p,
                    {"sector": Sector.URBAN},
                    [],
                    'the stored urban value; the claim says "urban"',
                ),
            )
        )

        def breakdown(group: str) -> Plan | None:
            ref = (BreakdownType.SOCIAL_GROUP, group)
            row = d.row(Indicator.LFPR, "All India", breakdown=ref)
            if row is None:
                return None
            source = self.pdf.source_for_row(
                row, f"stated value = matched row (social group: {group})"
            )
            return Plan(
                "SUPPORTED-8",
                Outcome.SUPPORTED,
                None,
                [],
                Indicator.LFPR,
                "All India",
                PERIOD,
                {},
                unstated_of({}),
                source.value,
                Unit.PERCENT,
                Comparison.EQUALS,
                f'the stored all-ages value for the social group "{group}" (Table 48); '
                f"evidence row breakdown social_group: {group}",
                [source],
                metric_text=f"labour force participation rate of {group}",
                breakdown_words=group,
            )

        plans.append(b.first("SUPPORTED-8", ["scheduled tribe", "scheduled caste"], breakdown))

        # CONTRADICTED ---------------------------------------------------------------------------

        def wrong_value(
            slot: str,
            indicator: Indicator,
            place: str,
            stated: dict[str, Any],
            tags: list[str],
            first_how: str,
        ) -> Plan | None:
            row = d.row(
                indicator,
                place,
                stated.get("activity_measure", ActivityMeasure.PS_SS),
                stated.get("age_group", AgeGroup.ALL_AGES),
                stated.get("sex", Sex.PERSON),
                stated.get("sector", Sector.RURAL_URBAN),
            )
            if row is None:
                return None
            source = self.pdf.source_for_row(row, "framing row")
            probe = Plan(
                slot,
                Outcome.CONTRADICTED,
                None,
                tags,
                indicator,
                place,
                PERIOD,
                stated,
                unstated_of(stated),
                None,
                Unit.PERCENT,
                Comparison.EQUALS,
                "",
                [source],
            )
            accepted, near = d.band_rows(probe)
            for value in contradicted_candidates(row.value):
                if clear_of_bands(value, accepted, near, tol):
                    probe.value = one_decimal(value)
                    probe.how = (
                        f"{first_how}: {probe.value}, outside the SUPPORTED band of all "
                        f"{len(accepted)} accepted "
                        f"framing rows and the misleading band of all {len(near)} "
                        "one-dimension neighbours"
                    )
                    return probe
            return None

        plans.append(
            b.first(
                "CONTRADICTED-1",
                ["Odisha", "Bihar", "Uttar Pradesh"],
                lambda p: wrong_value(
                    "CONTRADICTED-1",
                    Indicator.LFPR,
                    p,
                    {},
                    [],
                    "the stored headline value moved by whole points",
                ),
            )
        )

        def outdated(cell: tuple[Indicator, ActivityMeasure, Sector, Sex]) -> Plan | None:
            indicator, measure, sector, sex = cell
            values = self.pdf.statement(indicator)
            age = self.pdf.statement_age(indicator, values)
            v2024, v2025 = (
                values[(2024, measure, sector, sex)],
                values[(2025, measure, sector, sex)],
            )
            if v2024 == v2025:
                return None
            stated: dict[str, Any] = {"activity_measure": measure}
            if sex is not Sex.PERSON:  # only what differs from the headline default is stated
                stated["sex"] = sex
            if sector is not Sector.RURAL_URBAN:
                stated["sector"] = sector
            if age is not AgeGroup.ALL_AGES:
                stated["age_group"] = age
            row = d.row(indicator, "All India", measure, age, sex, sector)
            assert row is not None
            plan = Plan(
                "CONTRADICTED-2",
                Outcome.CONTRADICTED,
                None,
                ["outdated"],
                indicator,
                "All India",
                PERIOD,
                stated,
                unstated_of(stated),
                v2024,
                Unit.PERCENT,
                Comparison.EQUALS,
                "",
                [
                    self.pdf.statement_source(
                        indicator,
                        2024,
                        measure,
                        sector,
                        sex,
                        v2024,
                        "stated value (the 2024 figure)",
                    ),
                    self.pdf.source_for_row(row, "framing row (2025)"),
                ],
            )
            accepted, near = d.band_rows(plan)
            if not clear_of_bands(Decimal(v2024), accepted, near, tol):
                return None
            plan.how = (
                f"the all-India 2024 figure {v2024} ({STATEMENT_NAME[indicator]}; its 2025 "
                "column equals the stored "
                f"{WORDS[age]} rows) stated as 2025 (stored 2025: {v2025}); outside every band"
            )
            return plan

        outdated_cells = [
            (ind, m, sec, sx)
            for ind in (Indicator.UR, Indicator.WPR, Indicator.LFPR)
            for m in (ActivityMeasure.PS_SS, ActivityMeasure.CWS)
            for sec in (Sector.RURAL_URBAN, Sector.URBAN, Sector.RURAL)
            for sx in (Sex.PERSON, Sex.FEMALE, Sex.MALE)
        ]
        plans.append(b.first("CONTRADICTED-2", outdated_cells, outdated))

        def unit_mix(place: str) -> Plan | None:
            row = d.row(Indicator.UR, place)
            if row is None:
                return None
            per_thousand = row.value * 10
            value = (per_thousand + 12).quantize(Decimal("1"))
            if matches(value, per_thousand, Decimal("0.5")) or matches(
                value, row.value, Decimal("0.5")
            ):
                return None
            source = self.pdf.source_for_row(row, "framing row")
            return Plan(
                "CONTRADICTED-3",
                Outcome.CONTRADICTED,
                None,
                ["unit_mix"],
                Indicator.UR,
                place,
                PERIOD,
                {},
                unstated_of({}),
                str(value),
                Unit.OTHER,
                Comparison.EQUALS,
                f'stated as "{value} per thousand": wrong as a percent (stored '
                f"{source.value}%) and wrong per thousand "
                f"(stored = {per_thousand.normalize()} per thousand)",
                [source],
            )

        plans.append(b.first("CONTRADICTED-3", ["Haryana", "Rajasthan", "Punjab"], unit_mix))

        def two_off(place: str) -> Plan | None:
            stated = {"sex": Sex.MALE, "sector": Sector.RURAL}
            framing = d.row(Indicator.WPR, place, sex=Sex.MALE, sector=Sector.RURAL)
            other = d.row(Indicator.WPR, place, sex=Sex.FEMALE, sector=Sector.URBAN)
            if framing is None or other is None:
                return None
            plan = Plan(
                "CONTRADICTED-4",
                Outcome.CONTRADICTED,
                None,
                ["sex_mismatch", "sector_mismatch"],
                Indicator.WPR,
                place,
                PERIOD,
                stated,
                unstated_of(stated),
                one_decimal(other.value),
                Unit.PERCENT,
                Comparison.EQUALS,
                "the stored female urban value stated as the male rural rate (two dimensions off)",
                [
                    self.pdf.source_for_row(other, "stated value = female urban row"),
                    self.pdf.source_for_row(framing, "framing row (male rural)"),
                ],
            )
            accepted, near = d.band_rows(plan)
            return plan if clear_of_bands(other.value, accepted, near, tol) else None

        plans.append(b.first("CONTRADICTED-4", ["Bihar", "Uttar Pradesh", "Rajasthan"], two_off))

        def state_as_india(state: str) -> Plan | None:
            source_row = d.row(Indicator.LFPR, state)
            india = d.row(Indicator.LFPR, "All India")
            if source_row is None or india is None:
                return None
            if abs(source_row.value - india.value) < 1:  # a plainly different number
                raise WorksheetError(
                    f"{source_row.value} is within 1 point of India's {india.value}"
                )
            plan = Plan(
                "CONTRADICTED-5",
                Outcome.CONTRADICTED,
                None,
                ["state_vs_national"],
                Indicator.LFPR,
                "All India",
                PERIOD,
                {},
                unstated_of({}),
                one_decimal(source_row.value),
                Unit.PERCENT,
                Comparison.EQUALS,
                f"{state}'s stored headline value stated as India's (M6b disabled in v1)",
                [
                    self.pdf.source_for_row(source_row, f"stated value = {state} headline row"),
                    self.pdf.source_for_row(india, "framing row (All India)"),
                ],
                extra_place=state,
            )
            accepted, near = d.band_rows(plan)
            return plan if clear_of_bands(source_row.value, accepted, near, tol) else None

        plans.append(
            b.first("CONTRADICTED-5", ["Meghalaya", "Himachal Pradesh", "Nagaland"], state_as_india)
        )

        # MISLEADING -----------------------------------------------------------------------------

        def misleading(
            slot: str,
            rule: MisleadingRule,
            tag: str,
            indicator: Indicator,
            place: str,
            stated: dict[str, Any],
            neighbour: dict[str, Any],
            how: str,
        ) -> Plan | None:
            framing = d.row(
                indicator,
                place,
                stated.get("activity_measure", ActivityMeasure.PS_SS),
                AgeGroup.ALL_AGES,
                Sex.PERSON,
                Sector.RURAL_URBAN,
            )
            other = d.row(
                indicator,
                place,
                neighbour.get(
                    "activity_measure", stated.get("activity_measure", ActivityMeasure.PS_SS)
                ),
                neighbour.get("age_group", AgeGroup.ALL_AGES),
                Sex.PERSON,
                neighbour.get("sector", Sector.RURAL_URBAN),
            )
            if framing is None or other is None:
                return None
            other_source = self.pdf.source_for_row(
                other, "stated value = the neighbour row it really is"
            )
            return Plan(
                slot,
                Outcome.MISLEADING_WITHOUT_CONTEXT,
                rule,
                [tag],
                indicator,
                place,
                PERIOD,
                stated,
                unstated_of(stated),
                other_source.value,
                Unit.PERCENT,
                Comparison.EQUALS,
                how,
                [self.pdf.source_for_row(framing, "framing row"), other_source],
            )

        plans.append(
            b.first(
                "MISLEADING-1",
                ["Uttarakhand", "Kerala", "Goa"],
                lambda p: misleading(
                    "MISLEADING-1",
                    MisleadingRule.M3_AGE_GROUP,
                    "age_group_mismatch",
                    Indicator.UR,
                    p,
                    {},
                    {"age_group": AgeGroup.AGE_15_29},
                    "the youth (15-29) value stated as the place's unemployment rate, age "
                    "unstated (framing: all ages)",
                ),
            )
        )
        plans.append(
            b.first(
                "MISLEADING-2",
                ["Karnataka", "Maharashtra", "West Bengal"],
                lambda p: misleading(
                    "MISLEADING-2",
                    MisleadingRule.M2_ACTIVITY_MEASURE,
                    "activity_measure_mismatch",
                    Indicator.UR,
                    p,
                    {"activity_measure": ActivityMeasure.PS_SS},
                    {"activity_measure": ActivityMeasure.CWS},
                    'the CWS value stated as the usual-status rate; the claim says "usual status"',
                ),
            )
        )
        plans.append(
            b.first(
                "MISLEADING-3",
                ["Maharashtra", "Telangana", "Andhra Pradesh"],
                lambda p: misleading(
                    "MISLEADING-3",
                    MisleadingRule.M4_SECTOR,
                    "sector_mismatch",
                    Indicator.LFPR,
                    p,
                    {},
                    {"sector": Sector.URBAN},
                    "the urban value stated as the place's rate, sector unstated "
                    "(framing: rural + urban)",
                ),
            )
        )

        # NOT_VERIFIABLE -------------------------------------------------------------------------

        def design_change(cell: tuple[Indicator, ActivityMeasure]) -> Plan | None:
            indicator, measure = cell
            values = self.pdf.statement(indicator)
            age = self.pdf.statement_age(indicator, values)
            v2024 = values[(2024, measure, Sector.RURAL_URBAN, Sex.PERSON)]
            v2025 = values[(2025, measure, Sector.RURAL_URBAN, Sex.PERSON)]
            if v2024 == v2025:
                return None
            row = d.row(indicator, "All India", measure, age)
            assert row is not None
            rose = Decimal(v2025) > Decimal(v2024)
            stated = {"activity_measure": measure}
            if age is not AgeGroup.ALL_AGES:
                stated["age_group"] = age
            return Plan(
                "NOT_VERIFIABLE-1",
                Outcome.NOT_VERIFIABLE,
                None,
                ["design_change"],
                indicator,
                "All India",
                PERIOD,
                stated,
                unstated_of(stated),
                v2025,
                Unit.PERCENT,
                Comparison.INCREASED if rose else Comparison.DECREASED,
                "a change from the 2024 figure to the 2025 figure; 2024 isn't stored (and "
                "the 2025 design changed)",
                [
                    self.pdf.statement_source(
                        indicator,
                        2024,
                        measure,
                        Sector.RURAL_URBAN,
                        Sex.PERSON,
                        v2024,
                        "baseline value (2024)",
                    ),
                    self.pdf.source_for_row(row, "2025 value (stored)"),
                ],
                baseline_period="2024",
                baseline_value=v2024,
                extra_facts=f"{'rose' if rose else 'fell'} from {v2024} in 2024 to {v2025} in 2025",
            )

        plans.append(
            b.first(
                "NOT_VERIFIABLE-1",
                [
                    (Indicator.LFPR, ActivityMeasure.PS_SS),
                    (Indicator.UR, ActivityMeasure.PS_SS),
                    (Indicator.WPR, ActivityMeasure.CWS),
                ],
                design_change,
            )
        )

        def blank_rural(place: str) -> Plan | None:
            urban = d.row(Indicator.UR, place, sector=Sector.URBAN)
            if urban is None or d.row(Indicator.UR, place, sector=Sector.RURAL) is not None:
                return None
            stated = {"sector": Sector.RURAL}
            return Plan(
                "NOT_VERIFIABLE-2",
                Outcome.NOT_VERIFIABLE,
                None,
                [],
                Indicator.UR,
                place,
                PERIOD,
                stated,
                unstated_of(stated),
                one_decimal(urban.value),
                Unit.PERCENT,
                Comparison.EQUALS,
                f"{place}'s rural cells are blank in the report; the number claimed is its "
                "stored urban value",
                [
                    self.pdf.source_for_row(urban, "stated value = urban row"),
                    self.pdf.blank_cell(urban, Sector.RURAL, "rural cell"),
                ],
            )

        plans.append(b.first("NOT_VERIFIABLE-2", ["Chandigarh"], blank_rural))

        def ps_only(place: str) -> Plan | None:
            source = self.pdf.ps_only(Indicator.LFPR, place, Sex.PERSON, Sector.RURAL_URBAN)
            stated = {"activity_measure": ActivityMeasure.PS}
            return Plan(
                "NOT_VERIFIABLE-3",
                Outcome.NOT_VERIFIABLE,
                None,
                ["definition_mismatch"],
                Indicator.LFPR,
                place,
                PERIOD,
                stated,
                unstated_of(stated),
                source.value,
                Unit.PERCENT,
                Comparison.EQUALS,
                "the usual principal status (ps only) value from Table 16.1, which isn't ingested",
                [source],
            )

        plans.append(
            b.first("NOT_VERIFIABLE-3", ["Himachal Pradesh", "Chhattisgarh", "Goa"], ps_only)
        )

        def health(place: str) -> Plan:
            return Plan(
                "NOT_VERIFIABLE-4",
                Outcome.NOT_VERIFIABLE,
                None,
                [],
                None,
                place,
                PERIOD,
                {},
                [],
                None,
                None,
                None,
                "no number (your choice): no stored dataset covers the indicator, so "
                "metric_not_matched comes first",
                [],
                metric_text="child stunting rate",
                extra_facts="child stunting is among the worst in India (no number)",
            )

        plans.append(b.first("NOT_VERIFIABLE-4", ["West Bengal", "Odisha"], health))

        # Extras ---------------------------------------------------------------------------------

        plans.append(
            b.first(
                "OUT_OF_SCOPE",
                ["Ketan Varmuri"],
                lambda name: Plan(
                    "OUT_OF_SCOPE",
                    Outcome.OUT_OF_SCOPE,
                    None,
                    ["out_of_scope"],
                    None,
                    None,
                    None,
                    {},
                    [],
                    None,
                    None,
                    None,
                    "a statement about an invented person's character (ADR 0005); no data involved",
                    [],
                    out_of_scope=True,
                    extra_facts=(
                        f"an invented politician, {name}, is dishonest and corrupt (invented "
                        "name; never a real person)"
                    ),
                ),
            )
        )
        plans.append(
            b.first(
                "NEEDS_CLARIFICATION",
                ["vague"],
                lambda _x: Plan(
                    "NEEDS_CLARIFICATION",
                    Outcome.NEEDS_CLARIFICATION,
                    None,
                    ["ambiguous"],
                    None,
                    None,
                    None,
                    {},
                    [],
                    None,
                    None,
                    None,
                    "no statistic, place or year named",
                    [],
                    needs_clarification=True,
                    clarification_reason=ClarificationReason.MISSING_METRIC,
                    extra_facts="something rose a lot there (no statistic, no place, no year)",
                ),
            )
        )
        return plans


# --- variety and output ---------------------------------------------------------------------


def check_variety(plans: Sequence[Plan]) -> list[str]:
    """The variety rules from the plan; returns the problems (empty = fine)."""
    problems: list[str] = []
    places = {p.place for p in plans if p.place and p.place != "All India"}
    places |= {p.extra_place for p in plans if p.extra_place}
    if len(places) < 12:
        problems.append(f"only {len(places)} States/UTs: {sorted(places)}")
    indicators = {p.indicator for p in plans if p.indicator}
    if indicators != set(Indicator):
        problems.append(f"indicators used: {sorted(indicators)}")
    stated = [v for p in plans for v in p.stated.values()]
    for needed in (
        ActivityMeasure.PS_SS,
        ActivityMeasure.CWS,
        Sex.MALE,
        Sex.FEMALE,
        Sector.RURAL,
        Sector.URBAN,
    ):
        if needed not in stated:
            problems.append(f"{needed.value} is never stated")
    ages = {v for v in stated if isinstance(v, AgeGroup)}
    ages |= {row.age_group for p in plans if p.verdict for row in p.verdict.rows_used}
    missing = set(AgeGroup) - ages
    if missing:
        problems.append(f"age groups never used: {sorted(a.value for a in missing)}")
    if not any(p.breakdown_words for p in plans):
        problems.append("no breakdown slot")
    return problems


def facts(plan: Plan) -> str:
    parts: list[str] = []
    if plan.indicator:
        parts.append(f"indicator: {METRIC_TEXT[plan.indicator]}")
    elif plan.metric_text:
        parts.append(f"indicator: {plan.metric_text}")
    if plan.breakdown_words:
        parts.append(f"group: {plan.breakdown_words}")
    if plan.place:
        parts.append(f"place: {plan.place}")
    if plan.period:
        parts.append(f"period: {plan.period}")
    if plan.stated:
        parts.append(f"state: {dims_words(plan.stated)}")
    if plan.extra_facts:
        parts.append(plan.extra_facts)
    return "; ".join(parts)


def value_text(plan: Plan) -> str:
    if plan.value is None:
        return "no number"
    if plan.unit is Unit.OTHER:
        return f"{plan.value} per thousand"
    if plan.baseline_value is not None:
        return f"{plan.baseline_value} → {plan.value} percent"
    return f"{plan.value} percent"


def worksheet_line(plan: Plan) -> str:
    assert plan.verdict is not None
    expected = plan.expected.value + (f" ({plan.rule.value})" if plan.rule else "")
    got = f"{plan.verdict.outcome.value}/{plan.verdict.reason.value}" + (
        f"/{plan.verdict.rule.value}" if plan.verdict.rule else ""
    )
    tags = ", ".join(plan.tags) or "—"
    unstated = ", ".join(plan.unstated) if plan.unstated else "—"
    unit = plan.unit.value if plan.unit else "—"
    sources = "<br>".join(s.cite() for s in plan.sources) or "none (no value used)"
    cells = [
        plan.slot,
        expected,
        tags,
        facts(plan),
        unstated,
        value_text(plan),
        unit,
        plan.how,
        f"decide(): {got}",
        sources,
    ]
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def chatgpt_line(plan: Plan) -> str:
    unstated = ", ".join(plan.unstated) if plan.unstated else "nothing"
    unit = {Unit.PERCENT: "percent", Unit.OTHER: "per thousand", None: "none"}.get(
        plan.unit, "percent"
    )
    return (
        f"{slot_alias(plan.slot)} | facts: {facts(plan)} | value: {value_text(plan)} | unit: "
        f"{unit} | leave unstated: {unstated}"
    )


SLOT_ALIASES: dict[str, str] = {}


def slot_alias(slot: str) -> str:
    """Neutral ids for ChatGPT (C01..C22) so the slot name doesn't give the verdict away."""
    if slot not in SLOT_ALIASES:
        SLOT_ALIASES[slot] = f"C{len(SLOT_ALIASES) + 1:02d}"
    return SLOT_ALIASES[slot]


def git_sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=REPO
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the 22-slot claim worksheet.")
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF)
    parser.add_argument("--out-dir", type=Path, default=REPO / "eval/claims")
    args = parser.parse_args(argv)

    settings = get_settings()
    tolerance = tolerance_config(settings)
    engine = make_engine(settings)
    with Session(engine) as session:
        data = Data(session, tolerance)
        pdf = Pdf(args.pdf, data)
        builder = Builder(data, pdf)
        plans = builder.build()
        fingerprint = data_fingerprint(session)
    engine.dispose()

    if len(plans) != 22:
        raise WorksheetError(f"{len(plans)} slots, expected 22")
    problems = check_variety(plans)
    if problems:
        raise WorksheetError("variety: " + "; ".join(problems))

    pdf_sha = hashlib.sha256(args.pdf.read_bytes()).hexdigest()
    places = sorted({p.place for p in plans if p.place})
    header = [
        "# Claim worksheet: the 22 GUIDE.md slots",
        "",
        "Generated by `uv run python scripts/build_claim_worksheet.py`; don't edit by hand. "
        "Every planned claim was run through resolve → rows_for → decide() on the stored rows and "
        'gave the expected verdict (column "decide()"). Every value used was re-read from the PDF '
        'with the golden reader ("PDF ✓"); "golden gNN" marks cells in the golden sample.',
        "",
        f"- PDF: `data/raw/plfs/plfs_2025_annual_report_rev.pdf`, sha256 `{pdf_sha}`",
        f"- Database: data fingerprint `{fingerprint}` (max observation id : sources)",
        f"- Tolerance: SUPPORTED cap {tolerance.supported_cap} pp, misleading cap "
        f"{tolerance.misleading_cap} pp",
        f"- Code: git `{git_sha()}`",
        f"- Places: {len(places)} ({', '.join(places)})",
        f"- Candidates dropped while choosing: {len(builder.dropped)}"
        + ("" if not builder.dropped else " — " + "; ".join(builder.dropped)),
        "- Numbers are copied as the report prints them (the API sometimes drops a trailing `.0`).",
        "",
        "| Slot | Expected | Tags | Facts to state | Leave unstated | Value | Unit | How "
        "the value was chosen | decide() | Sources (table, PDF page, row, column) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    out = args.out_dir
    (out / "worksheet.md").write_text(
        "\n".join(header + [worksheet_line(p) for p in plans]) + "\n", encoding="utf-8"
    )

    chat_lines = [chatgpt_line(p) for p in plans]
    for line in chat_lines:
        if not chatgpt_line_is_neutral(line):
            raise WorksheetError(f"ChatGPT line gives the verdict away: {line}")
    chat_header = [
        "Write one natural-sounding claim sentence for each line below, the kind a person "
        "might post or say.",
        "Use exactly the facts, value and unit given. Do not mention anything listed "
        'under "leave unstated".',
        "Never name a real person; only the invented name given. Keep each sentence under "
        "40 words.",
        "Reply with one line per item: the id, then the sentence.",
        "",
    ]
    (out / "worksheet-for-chatgpt.txt").write_text(
        "\n".join(chat_header + chat_lines) + "\n", encoding="utf-8"
    )

    for plan in plans:
        assert plan.verdict is not None
        print(
            f"{plan.slot:20} {plan.verdict.outcome.value:28} {plan.place or '—':22} "
            f"{value_text(plan)}"
        )
    print(f"dropped candidates: {len(builder.dropped)}")
    for item in builder.dropped:
        print(f"  {item}")
    print(
        f"places: {len(places)}; wrote {out / 'worksheet.md'} and "
        f"{out / 'worksheet-for-chatgpt.txt'}"
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except WorksheetError as exc:
        print(f"worksheet: {exc}", file=sys.stderr)
        sys.exit(1)
