"""Build the claim worksheet for the 22 GUIDE.md slots (eval/claims/GUIDE.md).

Writes, in eval/claims/:
  - worksheet.md: one line per slot with the SPEC label, the ADR lines that give it, the facts
    to state, the value and unit, how the value was chosen, the report table and page of every
    value, and (for information only) what decide() returned;
  - worksheet-disagreements.md: every slot where decide() disagrees with the spec label;
  - worksheet-for-chatgpt.txt: the facts to phrase, with no verdicts, tags, rules or pages.

Labels come from the spec, not from the engine (no selection bias):
  - `spec_label()` below implements the verdict rules of ADR 0012, as refined by ADR 0014
    (units, comparisons), 0016 (M3 on, M6b off), 0017 (unstated dimensions default to the
    headline), 0018 (unstated age accepts 15+) and 0029 (the two tolerance bands), directly
    from the ADR text. It uses the configured tolerance numbers, never the engine's functions.
  - decide() is still run on every planned claim, but only to REPORT. A disagreement never
    changes a label or a choice; it is listed in worksheet-disagreements.md.
  - A candidate (a place or a cell) is replaced only for reasons unrelated to the engine: a PDF
    mismatch, a blank cell, the variety rules, or because the spec gives the value a different
    label than the slot needs (choosing a value per the slot's rule, e.g. a CONTRADICTED value
    must match no band). Every replacement is listed.

Where values come from:
  - the dev database (the `latest_observations` view, read with `rows_for`), and
  - for the three slots whose value isn't ingested, the report PDF in data/raw: the 2024
    all-India figures in Statements 1, 4 and 16, and the usual principal status (ps) tables
    16.1-18.1.
Every value used is re-read from the PDF with the golden reader's read()
(scripts/read_golden_cells.py: pdfplumber cell, cross-checked against the page text) and must
equal the stored value. Cells in the golden sample (tests/golden/plfs.yaml) are marked.

Claim files written from this worksheet get `constructed: worksheet` (a claim-file field), so
reports can tell them from hand-written and friend-written claims. Worksheet claims test
extraction + matching + the engine end to end against spec labels; the friend's blind claims
stay the independent check.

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
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pdfplumber
import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from poneglyph.config import Settings, get_settings, tolerance_config
from poneglyph.db.models import Geography
from poneglyph.db.observations import rows_for
from poneglyph.db.session import make_engine
from poneglyph.dimensions import ActivityMeasure, AgeGroup, BreakdownType, Indicator, Sector, Sex
from poneglyph.extract.claim import Claim, ClarificationReason, Comparison, Unit
from poneglyph.match.matcher import AliasMatcher, resolve
from poneglyph.match.period import canonical_period
from poneglyph.match.types import MatchStatus
from poneglyph.pipeline import data_fingerprint
from poneglyph.verdict.engine import decide  # REPORT ONLY: never used to label or choose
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
DIMENSIONS = ("sex", "sector", "activity_measure", "age_group")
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


class WorksheetError(Exception):
    pass


def load_golden_reader() -> ModuleType:
    """scripts/read_golden_cells.py, the reader the golden tests' values came from."""
    path = REPO / "scripts" / "read_golden_cells.py"
    spec = importlib.util.spec_from_file_location("read_golden_cells", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# =============================================================================================
# The spec: verdict labels from the ADR rules, independent of poneglyph/verdict
# =============================================================================================


@dataclass(frozen=True)
class Cut:
    """A stored row's definition at one place (ADR 0012: an observation's keys)."""

    geography_id: int
    measure: ActivityMeasure
    age: AgeGroup
    sex: Sex
    sector: Sector
    breakdown: tuple[BreakdownType, str] | None = None


@dataclass(frozen=True)
class Place:
    id: int
    name: str
    level: str  # national | state | ut


class Store:
    """The stored 2025 values per indicator, looked up by cut. Plain dictionaries."""

    def __init__(self, rows: dict[Indicator, list[Row]], places: Sequence[Place]) -> None:
        self.rows: dict[tuple[Indicator, Cut], Row] = {}
        for indicator, items in rows.items():
            for row in items:
                breakdown = (
                    (row.breakdown_type, row.breakdown_value)
                    if row.breakdown_type is not None and row.breakdown_value is not None
                    else None
                )
                cut = Cut(
                    row.geography_id,
                    row.activity_measure,
                    row.age_group,
                    row.sex,
                    row.sector,
                    breakdown,
                )
                self.rows[(indicator, cut)] = row
        self.places = {place.name: place for place in places}
        self.national = next(place for place in places if place.level == "national")

    def place(self, name: str) -> Place:
        if name not in self.places:
            raise WorksheetError(f"no geography named {name!r}")
        return self.places[name]

    def get(self, indicator: Indicator, cut: Cut) -> Row | None:
        return self.rows.get((indicator, cut))


@dataclass(frozen=True)
class SpecBands:
    """The configured tolerance numbers (ADR 0029): SUPPORTED cap and misleading-rules cap."""

    supported_cap: Decimal
    misleading_cap: Decimal

    @classmethod
    def from_settings(cls, settings: Settings) -> "SpecBands":
        return cls(settings.verdict_supported_cap_pp, settings.verdict_misleading_cap_pp)


def half_unit(value: Decimal) -> Decimal:
    """ADR 0014/0029: half a unit of the claim's last stated decimal ("7" ±0.5, "7.3" ±0.05)."""
    exponent = value.as_tuple().exponent
    assert isinstance(exponent, int)
    return Decimal("0.5") * (Decimal(10) ** exponent) if exponent < 0 else Decimal("0.5")


def supported_width(value: Decimal, bands: SpecBands) -> Decimal:
    return min(half_unit(value), bands.supported_cap)


def misleading_width(value: Decimal, bands: SpecBands) -> Decimal:
    return min(half_unit(value), bands.misleading_cap)


def within(claimed: Decimal, published: Decimal, width: Decimal) -> bool:
    """ADR 0014: inclusive bounds."""
    return abs(claimed - published) <= width


@dataclass(frozen=True)
class SpecLabel:
    outcome: Outcome
    rule: MisleadingRule | None
    citation: str  # the ADR line(s) that give this label
    row: Row | None = None  # the row the label rests on (matched or misleading neighbour)

    def text(self) -> str:
        return self.outcome.value + (f" ({self.rule.value})" if self.rule else "")


@dataclass(frozen=True)
class SpecClaim:
    """What a claim states, in the spec's terms (ADR 0012 "Claim fields")."""

    indicator: Indicator | None
    place: str | None
    period: str | None
    value: Decimal | None
    unit: Unit | None
    comparison: Comparison | None
    baseline_period: str | None = None
    stated: dict[str, Any] = field(default_factory=dict)
    breakdown: tuple[BreakdownType, str] | None = None
    out_of_scope: bool = False
    needs_clarification: bool = False


# The accepted alternatives for an unstated measure/age, in ADR 0018's order:
# ps+ss all ages, ps+ss 15+, CWS all ages, CWS 15+ (only the unstated ones vary).
MEASURE_ORDER = (ActivityMeasure.PS_SS, ActivityMeasure.CWS)
AGE_ORDER = (AgeGroup.ALL_AGES, AgeGroup.AGE_15_PLUS)


def spec_label(claim: SpecClaim, store: Store, bands: SpecBands) -> SpecLabel:
    """The verdict the ADRs give this claim. Written from the ADR text, not from the engine."""
    if claim.out_of_scope:
        return SpecLabel(
            Outcome.OUT_OF_SCOPE,
            None,
            "ADR 0005: claims about a person's character or crimes are out of scope",
        )
    if claim.needs_clarification:
        return SpecLabel(
            Outcome.NEEDS_CLARIFICATION,
            None,
            "ADR 0012 Terms: NEEDS_CLARIFICATION is only for a missing metric, place or period",
        )
    if claim.indicator is None:
        return SpecLabel(
            Outcome.NOT_VERIFIABLE,
            None,
            "ADR 0005: NOT_VERIFIABLE means the stored sources can't settle this; no stored "
            "dataset covers this metric (GUIDE NOT_VERIFIABLE 4)",
        )
    if claim.unit is Unit.COUNT:
        return SpecLabel(Outcome.NOT_VERIFIABLE, None, "ADR 0014 Units: count → NOT_VERIFIABLE")
    assert claim.place is not None
    place = store.place(claim.place)
    indicator = claim.indicator
    stated = claim.stated

    def cut(measure: Any, age: Any, sex: Any, sector: Any, geography: int = place.id) -> Cut:
        return Cut(geography, measure, age, sex, sector, claim.breakdown)

    # The framing row F (ADR 0012 Terms; ADR 0017 Framing): stated values, the headline
    # default (ps+ss, all ages, person, rural + urban) for the rest.
    measure_f = stated.get("activity_measure", ActivityMeasure.PS_SS)
    age_f = stated.get("age_group", AgeGroup.ALL_AGES)
    sex_f = stated.get("sex", Sex.PERSON)
    sector_f = stated.get("sector", Sector.RURAL_URBAN)
    f_row = store.get(indicator, cut(measure_f, age_f, sex_f, sector_f))
    if f_row is None and "activity_measure" not in stated:
        # ADR 0017: "if ps+ss isn't published for that cut, the CWS row".
        measure_f = ActivityMeasure.CWS
        f_row = store.get(indicator, cut(measure_f, age_f, sex_f, sector_f))
    if f_row is None or claim.period != PERIOD:
        return SpecLabel(
            Outcome.NOT_VERIFIABLE,
            None,
            "ADR 0012 Evaluation order 1 / ADR 0017 step 1: F does not exist (nothing else "
            "is tried)",
        )
    if claim.unit is Unit.OTHER:
        return SpecLabel(
            Outcome.CONTRADICTED,
            None,
            "ADR 0014 Units: other (any other unit) → CONTRADICTED, unit_mix",
            f_row,
        )
    if claim.comparison in (Comparison.INCREASED, Comparison.DECREASED):
        if claim.baseline_period != PERIOD:  # only 2025 is stored
            return SpecLabel(
                Outcome.NOT_VERIFIABLE,
                None,
                "ADR 0014 Comparisons: increased/decreased with the baseline not stored → "
                "NOT_VERIFIABLE (M1 needs both rows, ADR 0012 rule 1)",
                f_row,
            )
        raise WorksheetError("a change within 2025 isn't a GUIDE slot")
    if claim.comparison is not Comparison.EQUALS or claim.value is None:
        raise WorksheetError("only level claims are planned")
    value = claim.value

    # SUPPORTED (ADR 0012 step 3a; ADR 0017 measure search; ADR 0018 age 15+ accepted) in the
    # ADR 0018 order, with the SUPPORTED band (ADR 0029: half a unit, capped).
    measures = (measure_f,) if "activity_measure" in stated else MEASURE_ORDER
    ages = (age_f,) if "age_group" in stated else AGE_ORDER
    accepted = [(measure_f, age_f)] + [
        (m, a) for m in measures for a in ages if (m, a) != (measure_f, age_f)
    ]
    for measure, age in accepted:
        row = store.get(indicator, cut(measure, age, sex_f, sector_f))
        if row is not None and within(value, row.value, supported_width(value, bands)):
            return SpecLabel(
                Outcome.SUPPORTED,
                None,
                f"ADR 0012 step 3a (F) / ADR 0017-0018 accepted alternatives ({WORDS[measure]}, "
                f"{WORDS[age]}); band ADR 0029 (±{supported_width(value, bands)})",
                row,
            )

    # M2..M6a in ADR 0012 order (M3 re-enabled and M6b disabled by ADR 0016), on F's own
    # definition, with the misleading-rules band (ADR 0029).
    width = misleading_width(value, bands)
    f_measure, f_age = f_row.activity_measure, f_row.age_group

    def first_match(cuts: Sequence[Cut]) -> Row | None:
        for c in cuts:
            row = store.get(indicator, c)
            if row is not None and within(value, row.value, width):
                return row
        return None

    if "activity_measure" in stated:  # ADR 0012 rule 2, ADR 0017: only for a stated measure
        others = [cut(m, f_age, sex_f, sector_f) for m in ActivityMeasure if m != f_measure]
        if (row := first_match(others)) is not None:
            return SpecLabel(
                Outcome.MISLEADING_WITHOUT_CONTEXT,
                MisleadingRule.M2_ACTIVITY_MEASURE,
                "ADR 0012 rule 2 (stated measure; a neighbour on activity measure matches); "
                f"band ADR 0029 (±{width})",
                row,
            )
    skip = set(AGE_ORDER) if "age_group" not in stated else set()  # ADR 0018
    others = [cut(f_measure, a, sex_f, sector_f) for a in AgeGroup if a != f_age and a not in skip]
    if (row := first_match(others)) is not None:
        return SpecLabel(
            Outcome.MISLEADING_WITHOUT_CONTEXT,
            MisleadingRule.M3_AGE_GROUP,
            "ADR 0012 rule 3 (re-enabled ADR 0016), on a stated or defaulted age (ADR 0017), "
            f"not all ages/15+ when unstated (ADR 0018); band ADR 0029 (±{width})",
            row,
        )
    others = [cut(f_measure, f_age, sex_f, s) for s in Sector if s != sector_f]
    if (row := first_match(others)) is not None:
        return SpecLabel(
            Outcome.MISLEADING_WITHOUT_CONTEXT,
            MisleadingRule.M4_SECTOR,
            "ADR 0012 rule 4, on a stated or defaulted sector (ADR 0017); band ADR 0029 "
            f"(±{width})",
            row,
        )
    others = [cut(f_measure, f_age, s, sector_f) for s in Sex if s != sex_f]
    if (row := first_match(others)) is not None:
        return SpecLabel(
            Outcome.MISLEADING_WITHOUT_CONTEXT,
            MisleadingRule.M5_SEX,
            f"ADR 0012 rule 5, on a stated or defaulted sex (ADR 0017); band ADR 0029 (±{width})",
            row,
        )
    if place.level in ("state", "ut"):
        national = [cut(f_measure, f_age, sex_f, sector_f, store.national.id)]
        if (row := first_match(national)) is not None:
            return SpecLabel(
                Outcome.MISLEADING_WITHOUT_CONTEXT,
                MisleadingRule.M6A_NATIONAL_AS_STATE,
                f"ADR 0012 rule 6a; band ADR 0029 (±{width})",
                row,
            )
    return SpecLabel(
        Outcome.CONTRADICTED,
        None,
        "ADR 0012 step 5: no match with F or an accepted alternative, and no one-dimension "
        "neighbour fires (M6b disabled, ADR 0016)",
        f_row,
    )


# =============================================================================================
# Worksheet lines
# =============================================================================================


@dataclass(frozen=True)
class Source:
    """One value used, and where the report prints it."""

    what: str
    value: str  # as the report prints it
    table: str
    pdf_page: int
    printed_page: str
    row_label: str
    column: str
    golden: str | None = None
    blank: bool = False

    def cite(self) -> str:
        where = (
            f"{self.table}, PDF p.{self.pdf_page} ({self.printed_page}), "
            f"row '{self.row_label}', {self.column}"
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
    claim: SpecClaim
    how: str
    sources: list[Source]
    metric_text: str | None = None
    breakdown_words: str | None = None
    baseline_value: str | None = None
    extra_facts: str = ""
    extra_place: str | None = None
    clarification_reason: ClarificationReason | None = None
    label: SpecLabel | None = None
    engine: Verdict | None = None


def engine_claim(plan: Plan) -> Claim:
    """The Claim an extractor should produce for this plan's sentence (decide() report only)."""
    c = plan.claim
    metric = plan.metric_text or (METRIC_TEXT[c.indicator] if c.indicator else None)
    skip = c.out_of_scope or c.needs_clarification
    return Claim(
        metric=None if skip else metric,
        place=None if skip else c.place,
        period=None if skip else c.period,
        baseline_period=c.baseline_period,
        comparison=c.comparison,
        value=c.value,
        unit=c.unit,
        approximate=False,
        sex=c.stated.get("sex"),
        sector=c.stated.get("sector"),
        activity_measure=c.stated.get("activity_measure"),
        age_group=c.stated.get("age_group"),
        group=None if skip else plan.breakdown_words,  # ADR 0041
        out_of_scope=c.out_of_scope,
        needs_clarification=c.needs_clarification,
        clarification_reason=plan.clarification_reason,
    )


def whole_number(value: Decimal) -> Decimal:
    """Rounded to a whole number, halves up (the everyday reading of "rounded")."""
    return value.quantize(Decimal(1), rounding=ROUND_HALF_UP)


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
    lowered = line.casefold()
    return not any(word in lowered for word in VERDICT_WORDS)


# =============================================================================================
# Database, engine report and PDF
# =============================================================================================


class Data:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.bands = SpecBands.from_settings(settings)
        # Place names in the PDF's row labels, and the decide() report.
        self.matcher = AliasMatcher.from_session(session)
        label = canonical_period(PERIOD)
        assert label is not None
        rows = {ind: rows_for(session, ind, [label]) for ind in Indicator}
        places = [
            Place(gid, name, level)
            for gid, name, level in session.execute(
                select(Geography.id, Geography.name, Geography.level)
            )
        ]
        self.store = Store(rows, places)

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
        cut = Cut(self.store.place(place).id, measure, age, sex, sector, breakdown)
        return self.store.get(indicator, cut)

    def engine_verdict(self, plan: Plan) -> Verdict:
        """REPORT ONLY: what the engine says for this plan's claim."""
        resolution = resolve(engine_claim(plan), self.matcher)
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
        return decide(claim, metric, place, rows, tolerance_config(self.settings))


Values = dict[tuple[int, ActivityMeasure, Sector, Sex], str]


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
        text = self.pdf.pages[page - 1].extract_text() or ""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return lines[-1] if lines and lines[-1].isdigit() else "?"

    def row_label(self, page: int, geography_id: int) -> str:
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
                f"PDF mismatch p.{page} {label!r} col {column + 1}: report {printed!r} "
                f"!= stored {row.value}"
            )
        sector, sex = STATE_COLUMNS[column - 1]
        return Source(
            what,
            printed,
            row.report_table,
            page,
            self.printed_page(page),
            label,
            f"col ({column + 1}) {WORDS[sector]} {WORDS[sex]}",
            self.golden_id(page, label, column),
        )

    def blank_cell(self, row: Row, sector: Sector, what: str) -> Source:
        assert row.report_page is not None and row.report_table is not None
        page = row.report_page
        label = self.row_label(page, row.geography_id)
        column = STATE_COLUMNS.index((sector, row.sex)) + 1
        if self.cell(page, label, column) is not None:
            raise WorksheetError(f"PDF p.{page} {label!r} col {column + 1} isn't blank")
        return Source(
            what,
            "",
            row.report_table,
            page,
            self.printed_page(page),
            label,
            f"col ({column + 1}) {WORDS[sector]} {WORDS[row.sex]}",
            blank=True,
        )

    def ps_only(self, indicator: Indicator, place: str, sex: Sex, sector: Sector) -> Source:
        table, page = PS_ONLY_TABLE[indicator]
        label = self.row_label(page, self.data.store.place(place).id)
        column = STATE_COLUMNS.index((sector, sex)) + 1
        printed = self.cell(page, label, column)
        if printed is None:
            raise WorksheetError(f"PDF p.{page} {label!r}: blank ps-only cell")
        return Source(
            "stated value (ps only, all ages; not ingested)",
            printed,
            f"Table ({table})",
            page,
            self.printed_page(page),
            label,
            f"col ({column + 1}) {WORDS[sector]} {WORDS[sex]}",
        )

    def statement(self, indicator: Indicator) -> Values:
        """All-India values by (year, measure, sector, sex) from Statement 1, 4 or 16."""
        page = STATEMENT_PAGE[indicator]
        text = self.pdf.pages[page - 1].extract_text() or ""
        number = r"(\d+\.\d)"
        values: Values = {}
        if indicator is Indicator.UR:  # blocks per year; 9 columns (sector x sex)
            year = 0
            for raw in text.splitlines():
                line = raw.strip()
                if m := re.fullmatch(r"PLFS (\d{4})", line):
                    year = int(m.group(1))
                elif m := re.fullmatch(rf"(?:usual status )?UR((?: {number}){{9}})", line):
                    measure = (
                        ActivityMeasure.PS_SS if line.startswith("usual") else ActivityMeasure.CWS
                    )
                    numbers = m.group(1).split()
                    for (sector, sex), value in zip(STATE_COLUMNS, numbers, strict=True):
                        values[(year, measure, sector, sex)] = value
        else:  # sector blocks; rows by sex; columns 2025 ps+ss, 2025 CWS, 2024 ..., 2022 ...
            sector_of = {
                "rural": Sector.RURAL,
                "urban": Sector.URBAN,
                "rural+urban": Sector.RURAL_URBAN,
            }
            current: Sector | None = None
            pattern = rf"(male|female|person)((?: {number}){{8}})"
            for raw in text.splitlines():
                line = raw.strip()
                if line.casefold() in sector_of:
                    current = sector_of[line.casefold()]
                elif current and (m := re.fullmatch(pattern, line)):
                    numbers = m.group(2).split()
                    sex = Sex(m.group(1))
                    for i, year in enumerate((2025, 2024, 2023, 2022)):
                        values[(year, ActivityMeasure.PS_SS, current, sex)] = numbers[2 * i]
                        values[(year, ActivityMeasure.CWS, current, sex)] = numbers[2 * i + 1]
        if len(values) != 72:
            raise WorksheetError(f"{STATEMENT_NAME[indicator]}: parsed {len(values)} values")
        return values

    def statement_age(self, indicator: Indicator, values: Values) -> AgeGroup:
        """Which stored age group the Statement's 2025 columns are: every cell must match."""
        for age in (AgeGroup.ALL_AGES, AgeGroup.AGE_15_PLUS):
            matched = True
            for (year, measure, sector, sex), printed in values.items():
                if year != 2025:
                    continue
                row = self.data.row(indicator, "All India", measure, age, sex, sector)
                if row is None or row.value != Decimal(printed):
                    matched = False
                    break
            if matched:
                return age
        raise WorksheetError(f"{STATEMENT_NAME[indicator]}: 2025 columns match no stored age")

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
            what,
            value,
            STATEMENT_NAME[indicator],
            page,
            self.printed_page(page),
            f"{WORDS[sector]} {sex.value}",
            f"PLFS {year}, {WORDS[measure]}",
        )


# =============================================================================================
# The slots
# =============================================================================================


def unstated_of(stated: dict[str, Any]) -> list[str]:
    return [DIMENSION_WORD[d] for d in DIMENSIONS if d not in stated]


def level_claim(
    indicator: Indicator,
    place: str,
    value: Decimal,
    stated: dict[str, Any],
    unit: Unit = Unit.PERCENT,
    breakdown: tuple[BreakdownType, str] | None = None,
) -> SpecClaim:
    return SpecClaim(
        indicator,
        place,
        PERIOD,
        value,
        unit,
        Comparison.EQUALS,
        stated=stated,
        breakdown=breakdown,
    )


def fact_keys(plan: Plan) -> set[tuple[Any, ...]]:
    """What makes a claim's fact the same fact: indicator, place and group (every place it
    names), or, for a claim with no indicator, its topic, place and wording. The test worksheet
    must share none of these with the dev worksheet."""
    c = plan.claim
    if c.indicator is None:
        return {("text", plan.metric_text, c.place, plan.extra_facts)}
    keys = {(c.indicator, c.place, c.breakdown)}
    if plan.extra_place:
        keys.add((c.indicator, plan.extra_place, None))
    return keys


class Builder:
    def __init__(self, data: Data, pdf: Pdf, avoid: set[tuple[Any, ...]] | None = None) -> None:
        self.data = data
        self.pdf = pdf
        self.replaced: list[str] = []
        # The dev worksheet's facts, when building the held-out test worksheet.
        self.avoid = avoid or set()

    def spec(self, claim: SpecClaim) -> SpecLabel:
        return spec_label(claim, self.data.store, self.data.bands)

    def first(
        self, slot: str, candidates: Sequence[Any], make: Callable[[Any], Plan | None]
    ) -> Plan:
        """The first candidate with a usable value whose SPEC label is the slot's. decide() is
        never consulted here (it is run afterwards, to report)."""
        for candidate in candidates:
            try:
                plan = make(candidate)
            except WorksheetError as exc:  # a PDF mismatch or a blank cell
                self.replaced.append(f"{slot} {candidate}: {exc}")
                continue
            if plan is None:
                self.replaced.append(f"{slot} {candidate}: no value of the slot's kind")
                continue
            if fact_keys(plan) & self.avoid:
                self.replaced.append(f"{slot} {candidate}: the same fact is in the dev worksheet")
                continue
            label = self.spec(plan.claim)
            if label.outcome is not plan.expected or label.rule is not plan.rule:
                self.replaced.append(
                    f"{slot} {candidate}: the spec labels this value {label.text()} "
                    "(value choice: the slot needs another label)"
                )
                continue
            plan.label = label
            return plan
        raise WorksheetError(f"{slot}: no candidate fits (see the replaced list)")

    def stored(
        self,
        indicator: Indicator,
        place: str,
        stated: dict[str, Any],
    ) -> Row | None:
        return self.data.row(
            indicator,
            place,
            stated.get("activity_measure", ActivityMeasure.PS_SS),
            stated.get("age_group", AgeGroup.ALL_AGES),
            stated.get("sex", Sex.PERSON),
            stated.get("sector", Sector.RURAL_URBAN),
        )

    def supported(
        self, slot: str, indicator: Indicator, place: str, stated: dict[str, Any], how: str
    ) -> Plan | None:
        row = self.stored(indicator, place, stated)
        if row is None:
            return None
        source = self.pdf.source_for_row(row, "stated value = matched row")
        claim = level_claim(indicator, place, Decimal(source.value), stated)
        return Plan(slot, Outcome.SUPPORTED, None, [], claim, how, [source])

    def build(self) -> list[Plan]:
        plans = self.supported_slots() + self.contradicted_slots() + self.misleading_slots()
        plans += self.not_verifiable_slots() + self.extra_slots()
        for plan in plans:  # decide(): report only, after every choice is made
            plan.engine = self.data.engine_verdict(plan)
        return plans

    def supported_slots(self) -> list[Plan]:
        b, d = self, self.data
        plans = [
            b.first(
                "SUPPORTED-1",
                ["Kerala", "Punjab", "Goa"],
                lambda p: b.supported(
                    "SUPPORTED-1",
                    Indicator.UR,
                    p,
                    {},
                    "the stored headline value (ps+ss, all ages, persons, rural + urban)",
                ),
            ),
            b.first(
                "SUPPORTED-2",
                [(Indicator.LFPR, "All India"), (Indicator.WPR, "All India")],
                lambda c: b.supported(
                    "SUPPORTED-2", c[0], c[1], {}, "the stored all-India headline value"
                ),
            ),
        ]

        def rounding(place: str) -> Plan | None:
            row = d.row(Indicator.WPR, place)
            if row is None:
                return None
            claimed = whole_number(row.value)
            source = self.pdf.source_for_row(row, "matched row (stated rounded to a whole number)")
            claim = level_claim(Indicator.WPR, place, claimed, {})
            how = f"the stored value {source.value} rounded to {claimed}"
            return Plan("SUPPORTED-3", Outcome.SUPPORTED, None, ["rounding"], claim, how, [source])

        plans.append(
            b.first(
                "SUPPORTED-3",
                ["Rajasthan", "Uttar Pradesh", "Madhya Pradesh", "Bihar", "Odisha"],
                rounding,
            )
        )

        def age15_cws(place: str) -> Plan | None:
            row = d.row(Indicator.LFPR, place, ActivityMeasure.CWS, AgeGroup.AGE_15_PLUS)
            if row is None:
                return None
            source = self.pdf.source_for_row(row, "stated value = matched row (CWS, age 15+)")
            claim = level_claim(Indicator.LFPR, place, Decimal(source.value), {})
            how = "the stored CWS, age 15+ value, with measure and age unstated"
            return Plan("SUPPORTED-4", Outcome.SUPPORTED, None, [], claim, how, [source])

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
            claim = level_claim(
                Indicator.LFPR, "All India", Decimal(source.value), {}, breakdown=ref
            )
            how = (
                f'the stored all-ages value for the social group "{group}" (Table 48); evidence '
                f"row breakdown social_group: {group}"
            )
            return Plan(
                "SUPPORTED-8",
                Outcome.SUPPORTED,
                None,
                [],
                claim,
                how,
                [source],
                metric_text=f"labour force participation rate of {group}",
                breakdown_words=group,
            )

        plans.append(b.first("SUPPORTED-8", ["scheduled tribe", "scheduled caste"], breakdown))
        return plans

    def contradicted_slots(self) -> list[Plan]:
        b, d = self, self.data
        c = Outcome.CONTRADICTED
        plans: list[Plan] = []

        def wrong_value(place: str) -> Plan | None:
            row = d.row(Indicator.LFPR, place)
            if row is None:
                return None
            source = self.pdf.source_for_row(row, "framing row")
            for value in contradicted_candidates(row.value):
                claim = level_claim(Indicator.LFPR, place, value, {})
                if self.spec(claim).outcome is c:
                    how = (
                        f"the stored headline value {source.value} moved by whole points to "
                        f"{value}: the spec finds no match and no firing neighbour"
                    )
                    return Plan("CONTRADICTED-1", c, None, [], claim, how, [source])
            return None

        plans.append(b.first("CONTRADICTED-1", ["Odisha", "Bihar", "Uttar Pradesh"], wrong_value))

        def outdated(cell: tuple[Indicator, ActivityMeasure, Sector, Sex]) -> Plan | None:
            indicator, measure, sector, sex = cell
            values = self.pdf.statement(indicator)
            age = self.pdf.statement_age(indicator, values)
            v2024 = values[(2024, measure, sector, sex)]
            v2025 = values[(2025, measure, sector, sex)]
            if v2024 == v2025:
                return None
            stated: dict[str, Any] = {"activity_measure": measure}
            if sex is not Sex.PERSON:
                stated["sex"] = sex
            if sector is not Sector.RURAL_URBAN:
                stated["sector"] = sector
            if age is not AgeGroup.ALL_AGES:
                stated["age_group"] = age
            row = d.row(indicator, "All India", measure, age, sex, sector)
            assert row is not None
            claim = level_claim(indicator, "All India", Decimal(v2024), stated)
            how = (
                f"the all-India 2024 figure {v2024} ({STATEMENT_NAME[indicator]}; its 2025 column "
                f"equals the stored {WORDS[age]} rows) stated as 2025 (stored 2025: {v2025})"
            )
            sources = [
                self.pdf.statement_source(
                    indicator, 2024, measure, sector, sex, v2024, "stated value (the 2024 figure)"
                ),
                self.pdf.source_for_row(row, "framing row (2025)"),
            ]
            return Plan("CONTRADICTED-2", c, None, ["outdated"], claim, how, sources)

        cells = [
            (ind, m, sec, sx)
            for ind in (Indicator.UR, Indicator.WPR, Indicator.LFPR)
            for m in (ActivityMeasure.PS_SS, ActivityMeasure.CWS)
            for sec in (Sector.RURAL_URBAN, Sector.URBAN, Sector.RURAL)
            for sx in (Sex.PERSON, Sex.FEMALE, Sex.MALE)
        ]
        plans.append(b.first("CONTRADICTED-2", cells, outdated))

        def unit_mix(place: str) -> Plan | None:
            row = d.row(Indicator.UR, place)
            if row is None:
                return None
            per_thousand = row.value * 10
            value = (per_thousand + 12).quantize(Decimal("1"))
            source = self.pdf.source_for_row(row, "framing row")
            claim = level_claim(Indicator.UR, place, value, {}, unit=Unit.OTHER)
            how = (
                f'stated as "{value} per thousand": wrong as a percent (stored {source.value}%) '
                f"and wrong per thousand (stored = {per_thousand.normalize()} per thousand)"
            )
            return Plan("CONTRADICTED-3", c, None, ["unit_mix"], claim, how, [source])

        plans.append(b.first("CONTRADICTED-3", ["Haryana", "Rajasthan", "Punjab"], unit_mix))

        def two_off(place: str) -> Plan | None:
            framing = d.row(Indicator.WPR, place, sex=Sex.MALE, sector=Sector.RURAL)
            other = d.row(Indicator.WPR, place, sex=Sex.FEMALE, sector=Sector.URBAN)
            if framing is None or other is None:
                return None
            stated = {"sex": Sex.MALE, "sector": Sector.RURAL}
            claim = level_claim(Indicator.WPR, place, other.value, stated)
            how = (
                "the stored female urban value stated as the male rural rate (two stated "
                "dimensions off: ADR 0012 says CONTRADICTED, never MISLEADING)"
            )
            sources = [
                self.pdf.source_for_row(other, "stated value = female urban row"),
                self.pdf.source_for_row(framing, "framing row (male rural)"),
            ]
            tags = ["sex_mismatch", "sector_mismatch"]
            return Plan("CONTRADICTED-4", c, None, tags, claim, how, sources)

        plans.append(b.first("CONTRADICTED-4", ["Bihar", "Uttar Pradesh", "Rajasthan"], two_off))

        def state_as_india(cell: tuple[Indicator, str]) -> Plan | None:
            indicator, state = cell
            source_row = d.row(indicator, state)
            india = d.row(indicator, "All India")
            if source_row is None or india is None:
                return None
            claim = level_claim(indicator, "All India", source_row.value, {})
            how = f"{state}'s stored headline value stated as India's (M6b disabled, ADR 0016)"
            sources = [
                self.pdf.source_for_row(source_row, f"stated value = {state} headline row"),
                self.pdf.source_for_row(india, "framing row (All India)"),
            ]
            return Plan(
                "CONTRADICTED-5",
                c,
                None,
                ["state_vs_national"],
                claim,
                how,
                sources,
                extra_place=state,
            )

        plans.append(
            b.first(
                "CONTRADICTED-5",
                [
                    (Indicator.LFPR, "Meghalaya"),
                    (Indicator.LFPR, "Himachal Pradesh"),
                    (Indicator.LFPR, "Nagaland"),
                    (Indicator.WPR, "Himachal Pradesh"),
                    (Indicator.WPR, "Nagaland"),
                    (Indicator.WPR, "Meghalaya"),
                ],
                state_as_india,
            )
        )
        return plans

    def misleading_slots(self) -> list[Plan]:
        b, d = self, self.data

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
            measure = stated.get("activity_measure", ActivityMeasure.PS_SS)
            framing = d.row(indicator, place, measure)
            other = d.row(
                indicator,
                place,
                neighbour.get("activity_measure", measure),
                neighbour.get("age_group", AgeGroup.ALL_AGES),
                Sex.PERSON,
                neighbour.get("sector", Sector.RURAL_URBAN),
            )
            if framing is None or other is None:
                return None
            other_source = self.pdf.source_for_row(
                other, "stated value = the neighbour row it really is"
            )
            claim = level_claim(indicator, place, Decimal(other_source.value), stated)
            sources = [self.pdf.source_for_row(framing, "framing row"), other_source]
            return Plan(slot, Outcome.MISLEADING_WITHOUT_CONTEXT, rule, [tag], claim, how, sources)

        return [
            b.first(
                "MISLEADING-1",
                ["Uttarakhand", "Kerala", "Goa", "Punjab", "Haryana"],
                lambda p: misleading(
                    "MISLEADING-1",
                    MisleadingRule.M3_AGE_GROUP,
                    "age_group_mismatch",
                    Indicator.UR,
                    p,
                    {},
                    {"age_group": AgeGroup.AGE_15_29},
                    "the youth (15-29) value stated as the place's unemployment rate, age unstated",
                ),
            ),
            b.first(
                "MISLEADING-2",
                ["Karnataka", "Maharashtra", "West Bengal", "Tamil Nadu", "Gujarat"],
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
            ),
            b.first(
                "MISLEADING-3",
                ["Maharashtra", "Telangana", "Andhra Pradesh", "Karnataka", "Tamil Nadu"],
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
            ),
        ]

    def not_verifiable_slots(self) -> list[Plan]:
        b, d = self, self.data
        n = Outcome.NOT_VERIFIABLE
        plans: list[Plan] = []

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
            stated: dict[str, Any] = {"activity_measure": measure}
            if age is not AgeGroup.ALL_AGES:
                stated["age_group"] = age
            claim = SpecClaim(
                indicator,
                "All India",
                PERIOD,
                Decimal(v2025),
                Unit.PERCENT,
                Comparison.INCREASED if rose else Comparison.DECREASED,
                baseline_period="2024",
                stated=stated,
            )
            sources = [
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
            ]
            return Plan(
                "NOT_VERIFIABLE-1",
                n,
                None,
                ["design_change"],
                claim,
                "a change from the 2024 figure to the 2025 figure; 2024 isn't stored",
                sources,
                baseline_value=v2024,
                extra_facts=f"{'rose' if rose else 'fell'} from {v2024} in 2024 to {v2025} in 2025",
            )

        plans.append(
            b.first(
                "NOT_VERIFIABLE-1",
                [
                    (Indicator.LFPR, ActivityMeasure.PS_SS),
                    (Indicator.UR, ActivityMeasure.PS_SS),
                    (Indicator.WPR, ActivityMeasure.PS_SS),
                ],
                design_change,
            )
        )

        def blank_rural(cell: tuple[Indicator, str]) -> Plan | None:
            indicator, place = cell
            urban = d.row(indicator, place, sector=Sector.URBAN)
            if urban is None:
                return None
            sources = [
                self.pdf.source_for_row(urban, "stated value = urban row"),
                self.pdf.blank_cell(urban, Sector.RURAL, "rural cell"),
            ]
            claim = level_claim(indicator, place, urban.value, {"sector": Sector.RURAL})
            how = (
                f"{place}'s rural cells are blank in the report; the number claimed is its "
                "stored urban value"
            )
            return Plan("NOT_VERIFIABLE-2", n, None, [], claim, how, sources)

        plans.append(
            b.first(
                "NOT_VERIFIABLE-2",
                [
                    (Indicator.UR, "Chandigarh"),
                    (Indicator.LFPR, "Chandigarh"),
                    (Indicator.WPR, "Chandigarh"),
                ],
                blank_rural,
            )
        )

        def ps_only(place: str) -> Plan | None:
            source = self.pdf.ps_only(Indicator.LFPR, place, Sex.PERSON, Sector.RURAL_URBAN)
            stated = {"activity_measure": ActivityMeasure.PS}
            claim = level_claim(Indicator.LFPR, place, Decimal(source.value), stated)
            how = "the usual principal status (ps only) value from Table 16.1, not ingested"
            return Plan("NOT_VERIFIABLE-3", n, None, ["definition_mismatch"], claim, how, [source])

        plans.append(
            b.first("NOT_VERIFIABLE-3", ["Himachal Pradesh", "Chhattisgarh", "Goa"], ps_only)
        )

        def health(topic: tuple[str, str, str]) -> Plan:
            metric_text, place, extra_facts = topic
            claim = SpecClaim(None, place, PERIOD, None, None, None)
            return Plan(
                "NOT_VERIFIABLE-4",
                n,
                None,
                [],
                claim,
                "no number (your choice): no stored dataset covers the indicator",
                [],
                metric_text=metric_text,
                extra_facts=extra_facts,
            )

        stunting = "child stunting is among the worst in India (no number)"
        infants = "infant mortality is among the highest in India (no number)"
        topics = [
            ("child stunting rate", "West Bengal", stunting),
            ("infant mortality rate", "Uttar Pradesh", infants),
            ("child stunting rate", "Odisha", stunting),
        ]
        plans.append(b.first("NOT_VERIFIABLE-4", topics, health))
        return plans

    def extra_slots(self) -> list[Plan]:
        b = self

        def out_of_scope(name: str) -> Plan:
            claim = SpecClaim(None, None, None, None, None, None, out_of_scope=True)
            return Plan(
                "OUT_OF_SCOPE",
                Outcome.OUT_OF_SCOPE,
                None,
                ["out_of_scope"],
                claim,
                "a statement about an invented person's character; no data involved",
                [],
                extra_facts=(
                    f"an invented politician, {name}, is dishonest and corrupt (invented name; "
                    "never a real person)"
                ),
            )

        def vague(wording: str) -> Plan:
            claim = SpecClaim(None, None, None, None, None, None, needs_clarification=True)
            return Plan(
                "NEEDS_CLARIFICATION",
                Outcome.NEEDS_CLARIFICATION,
                None,
                ["ambiguous"],
                claim,
                "no statistic, place or year named",
                [],
                clarification_reason=ClarificationReason.MISSING_METRIC,
                extra_facts=wording,
            )

        return [
            b.first("OUT_OF_SCOPE", ["Ketan Varmuri", "Talvik Morandi"], out_of_scope),
            b.first("NEEDS_CLARIFICATION", VAGUE_WORDINGS, vague),
        ]


VAGUE_WORDINGS = [
    "something rose a lot there (no statistic, no place, no year)",
    "it dropped sharply after that (no statistic, no place, no year)",
]


# =============================================================================================
# Variety and output
# =============================================================================================


def check_variety(plans: Sequence[Plan]) -> list[str]:
    problems: list[str] = []
    places = {p.claim.place for p in plans if p.claim.place and p.claim.place != "All India"}
    places |= {p.extra_place for p in plans if p.extra_place}
    if len(places) < 12:
        problems.append(f"only {len(places)} States/UTs: {sorted(places)}")
    indicators = {p.claim.indicator for p in plans if p.claim.indicator}
    if indicators != set(Indicator):
        problems.append(f"indicators used: {sorted(indicators)}")
    stated = [v for p in plans for v in p.claim.stated.values()]
    needed = (
        ActivityMeasure.PS_SS,
        ActivityMeasure.CWS,
        Sex.MALE,
        Sex.FEMALE,
        Sector.RURAL,
        Sector.URBAN,
    )
    for item in needed:
        if item not in stated:
            problems.append(f"{item.value} is never stated")
    ages = {v for v in stated if isinstance(v, AgeGroup)}
    ages |= {p.label.row.age_group for p in plans if p.label and p.label.row}
    missing = set(AgeGroup) - ages
    if missing:
        problems.append(f"age groups never used: {sorted(a.value for a in missing)}")
    if not any(p.breakdown_words for p in plans):
        problems.append("no breakdown slot")
    return problems


def facts(plan: Plan) -> str:
    c = plan.claim
    parts: list[str] = []
    if c.indicator:
        parts.append(f"indicator: {METRIC_TEXT[c.indicator]}")
    elif plan.metric_text:
        parts.append(f"indicator: {plan.metric_text}")
    if plan.breakdown_words:
        parts.append(f"group: {plan.breakdown_words}")
    if c.place:
        parts.append(f"place: {c.place}")
    if c.period:
        parts.append(f"period: {c.period}")
    if c.stated:
        parts.append("state: " + ", ".join(WORDS[v] for v in c.stated.values()))
    if plan.extra_facts:
        parts.append(plan.extra_facts)
    return "; ".join(parts)


def value_text(plan: Plan) -> str:
    c = plan.claim
    if c.value is None:
        return "no number"
    if c.unit is Unit.OTHER:
        return f"{c.value} per thousand"
    if plan.baseline_value is not None:
        return f"{plan.baseline_value} → {c.value} percent"
    return f"{c.value} percent"


def engine_text(verdict: Verdict) -> str:
    rule = f"/{verdict.rule.value}" if verdict.rule else ""
    return f"{verdict.outcome.value}/{verdict.reason.value}{rule}"


def agrees(plan: Plan) -> bool:
    assert plan.label is not None and plan.engine is not None
    return plan.engine.outcome is plan.label.outcome and plan.engine.rule is plan.label.rule


def table_row(cells: Sequence[str]) -> str:
    return "| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |"


def worksheet_line(plan: Plan) -> str:
    assert plan.label is not None and plan.engine is not None
    c = plan.claim
    unstated = ", ".join(unstated_of(c.stated)) if c.indicator else "—"
    unit = c.unit.value if c.unit else "—"
    sources = "<br>".join(s.cite() for s in plan.sources) or "none (no value used)"
    engine = ("agrees" if agrees(plan) else "**DISAGREES**") + f": {engine_text(plan.engine)}"
    tags = ", ".join(plan.tags) or "—"
    return table_row(
        [
            plan.slot,
            plan.label.text(),
            plan.label.citation,
            tags,
            facts(plan),
            unstated,
            value_text(plan),
            unit,
            plan.how,
            sources,
            engine,
        ]
    )


SLOT_ALIASES: dict[tuple[str, str], str] = {}


def slot_alias(slot: str, prefix: str = "C") -> str:
    """Neutral ids for ChatGPT (C01..C22 dev, T01..T22 test) so the slot name doesn't give the
    verdict away."""
    key = (prefix, slot)
    if key not in SLOT_ALIASES:
        taken = sum(1 for p, _ in SLOT_ALIASES if p == prefix)
        SLOT_ALIASES[key] = f"{prefix}{taken + 1:02d}"
    return SLOT_ALIASES[key]


def chatgpt_line(plan: Plan, prefix: str = "C") -> str:
    c = plan.claim
    unstated = ", ".join(unstated_of(c.stated)) if c.indicator else "nothing"
    unit = (
        {Unit.PERCENT: "percent", Unit.OTHER: "per thousand"}.get(c.unit, "none")
        if c.unit
        else "none"
    )
    return (
        f"{slot_alias(plan.slot, prefix)} | facts: {facts(plan)} | value: {value_text(plan)} | "
        f"unit: {unit} | leave unstated: {unstated}"
    )


def disagreements_file(plans: Sequence[Plan]) -> str:
    rows = [p for p in plans if not agrees(p)]
    lines = [
        "# Worksheet: where decide() disagrees with the spec label",
        "",
        "Generated by `scripts/build_claim_worksheet.py`. The worksheet keeps the spec label "
        "(from the ADRs); decide() is only reported. Each row is a possible engine bug or spec "
        "ambiguity to look at, never a reason to change the claim.",
        "",
    ]
    if not rows:
        lines.append(f"None: decide() agreed with the spec label on all {len(plans)} slots.")
        return "\n".join(lines) + "\n"
    lines += [
        "| Slot | Facts | Value | Spec label | Rule/ADR that gives it | "
        "decide() verdict and reason |",
        "|---|---|---|---|---|---|",
    ]
    for p in rows:
        assert p.label is not None and p.engine is not None
        lines.append(
            table_row(
                [
                    p.slot,
                    facts(p),
                    value_text(p),
                    p.label.text(),
                    p.label.citation,
                    engine_text(p.engine),
                ]
            )
        )
    return "\n".join(lines) + "\n"


def git_sha() -> str:
    done = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=REPO
    )
    return done.stdout.strip()


def write_outputs(
    out: Path, plans: Sequence[Plan], header: list[str], name: str = "", alias: str = "C"
) -> None:
    """worksheet.md, worksheet-disagreements.md and worksheet-for-chatgpt.txt, each prefixed
    with `name` ("test-" for the held-out set)."""
    (out / f"{name}worksheet.md").write_text(
        "\n".join(header + [worksheet_line(p) for p in plans]) + "\n", encoding="utf-8"
    )
    (out / f"{name}worksheet-disagreements.md").write_text(
        disagreements_file(plans), encoding="utf-8"
    )
    chat_lines = [chatgpt_line(p, alias) for p in plans]
    for line in chat_lines:
        if not chatgpt_line_is_neutral(line):
            raise WorksheetError(f"ChatGPT line gives the verdict away: {line}")
    chat_header = [
        "Write one natural-sounding claim sentence for each line below, the kind a person "
        "might post or say.",
        "Use exactly the facts, value and unit given. Do not mention anything listed under "
        '"leave unstated".',
        "Never name a real person; only the invented name given. Keep each sentence under "
        "40 words.",
        "Reply with one line per item: the id, then the sentence.",
        "",
    ]
    (out / f"{name}worksheet-for-chatgpt.txt").write_text(
        "\n".join(chat_header + chat_lines) + "\n", encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the 22-slot claim worksheet.")
    parser.add_argument("--pdf", type=Path, default=DEFAULT_PDF)
    parser.add_argument("--out-dir", type=Path, default=REPO / "eval/claims")
    parser.add_argument(
        "--split",
        choices=["dev", "test"],
        default="dev",
        help="test: the held-out worksheet, sharing no fact with the dev one (test-*.md/txt)",
    )
    args = parser.parse_args(argv)
    test = args.split == "test"

    settings = get_settings()
    engine = make_engine(settings)
    with Session(engine) as session:
        data = Data(session, settings)
        pdf = Pdf(args.pdf, data)
        avoid: set[tuple[Any, ...]] = set()
        if test:  # the dev worksheet's facts, rebuilt (same inputs, same choices)
            for dev_plan in Builder(data, pdf).build():
                avoid |= fact_keys(dev_plan)
        builder = Builder(data, pdf, avoid)
        plans = builder.build()
        fingerprint = data_fingerprint(session)
    engine.dispose()

    overlap = [p.slot for p in plans if fact_keys(p) & avoid]
    if overlap:
        raise WorksheetError(f"test slots share a fact with the dev worksheet: {overlap}")

    if len(plans) != 22:
        raise WorksheetError(f"{len(plans)} slots, expected 22")
    problems = check_variety(plans)
    if problems:
        raise WorksheetError("variety: " + "; ".join(problems))

    pdf_sha = hashlib.sha256(args.pdf.read_bytes()).hexdigest()
    places = sorted(
        {p.claim.place for p in plans if p.claim.place}
        | {p.extra_place for p in plans if p.extra_place}
    )
    disagreeing = [p for p in plans if not agrees(p)]
    bands = data.bands
    title = (
        "# Held-out TEST worksheet: the 22 GUIDE.md slots, sharing no fact with the dev worksheet"
        if test
        else "# Claim worksheet: the 22 GUIDE.md slots"
    )
    command = "uv run python scripts/build_claim_worksheet.py" + (" --split test" if test else "")
    test_lines = (
        [
            "- **Held-out test set.** Never used for tuning. No slot shares a fact (indicator, "
            "place and group; or topic, place and wording) with `worksheet.md`; the script "
            "checks it. "
            "Claim files go in `eval/claims/test/` and are locked by `eval/locked.sha256` "
            "(CLAUDE.md rule 10: written by the project's author, not by Claude Code).",
        ]
        if test
        else []
    )
    header = [
        title,
        "",
        f"Generated by `{command}`; don't edit by hand.",
        "",
        *test_lines,
        "- **Labels come from the spec** (ADR 0012, refined by 0014, 0016, 0017, 0018 and 0029), "
        "computed in the script independently of the engine. decide() is run only to report "
        "(last column); a disagreement never changes a label or a choice "
        "(`worksheet-disagreements.md`).",
        '- **Every value was re-read from the PDF** with the golden reader ("PDF ✓"); '
        '"golden gNN" marks cells in the golden sample.',
        "- **Claim files written from this worksheet** get `constructed: worksheet`. They test "
        "extraction + matching + the engine end to end against spec labels; the friend's blind "
        "claims stay the independent check.",
        f"- PDF: `data/raw/plfs/plfs_2025_annual_report_rev.pdf`, sha256 `{pdf_sha}`",
        f"- Database: data fingerprint `{fingerprint}` (max observation id : sources)",
        f"- Spec bands (configured): SUPPORTED cap {bands.supported_cap} pp, misleading cap "
        f"{bands.misleading_cap} pp",
        f"- Code: git `{git_sha()}`",
        f"- Places: {len(places)} ({', '.join(places)})",
        f"- Candidates replaced: {len(builder.replaced)}"
        + ("" if not builder.replaced else " — " + "; ".join(builder.replaced)),
        f"- decide() disagreements: {len(disagreeing)}",
        "- Numbers are copied as the report prints them (the API sometimes drops a trailing `.0`).",
        "",
        "| Slot | Spec label | Rule/ADR that gives it | Tags | Facts to state | Leave unstated | "
        "Value | Unit | How the value was chosen | Sources (table, PDF page, row, column) | "
        "decide() (report only) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    write_outputs(
        args.out_dir, plans, header, name="test-" if test else "", alias="T" if test else "C"
    )

    for plan in plans:
        assert plan.label is not None
        mark = "agrees" if agrees(plan) else "DISAGREES"
        place = plan.claim.place or "—"
        print(
            f"{plan.slot:20} spec {plan.label.text():44} {place:18} {value_text(plan):22} "
            f"decide(): {mark}"
        )
    print(f"candidates replaced: {len(builder.replaced)}")
    for item in builder.replaced:
        print(f"  {item}")
    print(f"decide() disagreements: {len(disagreeing)}")
    for plan in disagreeing:
        assert plan.engine is not None and plan.label is not None
        print(f"  {plan.slot}: spec {plan.label.text()} vs decide() {engine_text(plan.engine)}")
    print(f"places: {len(places)}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except WorksheetError as exc:
        print(f"worksheet: {exc}", file=sys.stderr)
        sys.exit(1)
