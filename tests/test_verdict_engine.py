"""Verdict engine (P16, ADRs 0012/0016/0017/0018/0014), table-driven.

The rows are a small in-memory set with PLACEHOLDER values chosen to exercise each rule; they
are not PLFS figures. Order under test: NOT_VERIFIABLE → M1 → SUPPORTED → M2..M6a →
CONTRADICTED, with M6b disabled.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from poneglyph.dimensions import ActivityMeasure, AgeGroup, BreakdownType, Indicator, Sector, Sex
from poneglyph.extract.claim import Claim, ClarificationReason
from poneglyph.match.types import BreakdownRef, GeographyRef, MatchStatus, MetricMatch, PlaceMatch
from poneglyph.verdict.engine import decide
from poneglyph.verdict.tolerance import ToleranceConfig
from poneglyph.verdict.types import ENABLED_RULES, MisleadingRule, Outcome, ReasonCode, Row

PS, CWS = ActivityMeasure.PS_SS, ActivityMeasure.CWS
ALL, A15, A1529, A1559 = (
    AgeGroup.ALL_AGES,
    AgeGroup.AGE_15_PLUS,
    AgeGroup.AGE_15_29,
    AgeGroup.AGE_15_59,
)
PERSON, FEMALE, MALE = Sex.PERSON, Sex.FEMALE, Sex.MALE
RU, RURAL, URBAN = Sector.RURAL_URBAN, Sector.RURAL, Sector.URBAN

INDIA = GeographyRef(1, "c:99", "All India", "national")
KERALA = GeographyRef(2, "c:32", "Kerala", "state")
BIHAR = GeographyRef(3, "c:10", "Bihar", "state")
CHANDIGARH = GeographyRef(4, "c:4", "Chandigarh", "ut")

P2025 = (date(2025, 1, 1), date(2025, 12, 31), "January–December 2025")
P2324 = (date(2023, 7, 1), date(2024, 6, 30), "July 2023–June 2024")
P2223 = (date(2022, 7, 1), date(2023, 6, 30), "July 2022–June 2023")
GRADUATE = (BreakdownType.EDUCATION, "7.graduate")


def row(
    geo: GeographyRef,
    value: str,
    measure: ActivityMeasure = PS,
    age: AgeGroup = ALL,
    sex: Sex = PERSON,
    sector: Sector = RU,
    period: tuple[date, date, str] = P2025,
    breakdown: tuple[BreakdownType, str] | None = None,
) -> Row:
    return Row(
        indicator=Indicator.UR,
        geography_id=geo.id,
        geography_name=geo.name,
        geography_level=geo.level,
        period_start=period[0],
        period_end=period[1],
        period_label=period[2],
        activity_measure=measure,
        age_group=age,
        sex=sex,
        sector=sector,
        breakdown_type=breakdown[0] if breakdown else None,
        breakdown_value=breakdown[1] if breakdown else None,
        value=Decimal(value),
    )


ROWS = [
    # Kerala, F at the headline default = 10.0
    row(KERALA, "10.0"),
    row(KERALA, "10.4", age=A15),
    row(KERALA, "25.0", age=A1529),
    row(KERALA, "11.5", age=A1559),
    row(KERALA, "12.0", measure=CWS),
    row(KERALA, "12.6", measure=CWS, age=A15),
    row(KERALA, "14.0", sex=FEMALE),
    row(KERALA, "8.0", sex=MALE),
    row(KERALA, "9.0", sector=URBAN),
    row(KERALA, "10.8", sector=RURAL),
    row(KERALA, "16.0", sex=FEMALE, sector=URBAN),
    row(KERALA, "30.0", age=A15, breakdown=GRADUATE),
    row(KERALA, "9.0", period=P2324),  # earlier rounds (before the 2025 design change)
    row(KERALA, "8.0", period=P2223),
    # Bihar
    row(BIHAR, "5.5"),
    # All India
    row(INDIA, "6.0"),
    # Chandigarh: only an urban row (its rural cells are blank)
    row(CHANDIGARH, "7.0", sector=URBAN),
]

# Mechanism tests use explicit settings (cap 0.5, hedge min(1.0 pp, 10%)) so each case pins
# one rule or boundary; the ADR 0014 defaults are pinned in test_verdict_tolerance.py.
TOLERANCE = ToleranceConfig(
    supported_cap=Decimal("0.5"),
    misleading_cap=Decimal("0.5"),
    approx_band=Decimal("1.0"),
    approx_rel=Decimal("0.10"),
)


def claim(**changes: Any) -> Claim:
    data: dict[str, Any] = {
        "metric": "unemployment rate",
        "place": "Kerala",
        "period": "2025",
        "baseline_period": None,
        "comparison": "equals",
        "value": None,
        "unit": "percent",
        "approximate": False,
        "sex": None,
        "sector": None,
        "activity_measure": None,
        "age_group": None,
        "group": None,
        "out_of_scope": False,
        "needs_clarification": False,
        "clarification_reason": None,
    }
    data.update(changes)
    return Claim.model_validate(data)


def metric(*breakdowns: tuple[BreakdownType, str | None], indicators: int = 1) -> MetricMatch:
    found = (Indicator.UR, Indicator.LFPR)[:indicators]
    status = {0: MatchStatus.NO_MATCH, 1: MatchStatus.HIT}.get(indicators, MatchStatus.AMBIGUOUS)
    return MetricMatch(status, found, tuple(BreakdownRef(t, v) for t, v in breakdowns))


def place(*geos: GeographyRef, status: MatchStatus | None = None) -> PlaceMatch:
    if status is None:
        status = {0: MatchStatus.NO_MATCH, 1: MatchStatus.HIT}.get(len(geos), MatchStatus.AMBIGUOUS)
    return PlaceMatch(status, geos)


@dataclass
class Case:
    id: str
    claim: dict[str, Any]
    outcome: Outcome
    reason: ReasonCode
    rule: MisleadingRule | None = None
    metric: MetricMatch = field(default_factory=metric)
    place: PlaceMatch = field(default_factory=lambda: place(KERALA))
    rows_used: tuple[str, ...] = ()  # expected values of rows_used, F first
    tolerance: ToleranceConfig = TOLERANCE


S, C, M, N = (
    Outcome.SUPPORTED,
    Outcome.CONTRADICTED,
    Outcome.MISLEADING_WITHOUT_CONTEXT,
    Outcome.NOT_VERIFIABLE,
)
R = ReasonCode

CASES = [
    # --- SUPPORTED and tolerance boundaries -------------------------------------------
    Case("one decimal, exact", {"value": "10.0"}, S, R.MATCHED_FRAMING, rows_used=("10.0",)),
    Case("integer within half a unit", {"value": "10"}, S, R.MATCHED_FRAMING),
    Case(
        "integer at the inclusive edge",
        {"value": "5", "place": "Bihar"},
        S,
        R.MATCHED_FRAMING,
        place=place(BIHAR),
    ),
    Case(
        "integer just outside",
        {"value": "4", "place": "Bihar"},
        C,
        R.NO_MATCH,
        place=place(BIHAR),
    ),
    Case(
        "cap narrows the integer band",
        {"value": "5", "place": "Bihar"},
        C,
        R.NO_MATCH,
        place=place(BIHAR),
        tolerance=ToleranceConfig(
            supported_cap=Decimal("0.3"),
            misleading_cap=Decimal("0.3"),
            approx_band=Decimal("1.0"),
            approx_rel=Decimal("0.10"),
        ),
    ),
    Case("one decimal just outside", {"value": "10.1"}, C, R.NO_MATCH),
    Case(
        "unstated measure: CWS accepted",
        {"value": "12.0"},
        S,
        R.MATCHED_MEASURE_SEARCH,
        rows_used=("10.0", "12.0"),
    ),
    Case(
        "unstated age: 15 and above accepted",
        {"value": "10.4"},
        S,
        R.MATCHED_AGE_15_PLUS,
        rows_used=("10.0", "10.4"),
    ),
    Case(
        "stated CWS frames the claim",
        {"value": "12.0", "activity_measure": "cws"},
        S,
        R.MATCHED_FRAMING,
        rows_used=("12.0",),
    ),
    Case(
        "hedged claim inside the hedge band",
        {"value": "11", "approximate": True},
        S,
        R.MATCHED_FRAMING,
    ),
    Case(
        "hedged, relative band edge (10% of 5.5)",
        {"value": "6.0", "approximate": True, "place": "Bihar"},
        S,
        R.MATCHED_FRAMING,
        place=place(BIHAR),
    ),
    Case(
        "hedged, just outside the relative band",
        {"value": "6.2", "approximate": True, "place": "Bihar"},
        C,
        R.NO_MATCH,
        place=place(BIHAR),
    ),
    Case(
        "percentage points used for a level, number right",
        {"value": "10", "unit": "percentage_points"},
        S,
        R.UNIT_WORDING,
    ),
    Case(
        "percentage points used for a level, number wrong",
        {"value": "3", "unit": "percentage_points"},
        C,
        R.NO_MATCH,
    ),
    Case(
        "no unit stated is compared as percent", {"value": "10", "unit": None}, S, R.MATCHED_FRAMING
    ),
    # --- misleading rules, each with a near-miss ---------------------------------------
    Case(
        "M2: stated usual status, number is CWS",
        {"value": "12.0", "activity_measure": "ps_ss"},
        M,
        R.RULE_FIRED,
        MisleadingRule.M2_ACTIVITY_MEASURE,
        rows_used=("10.0", "12.0"),
    ),
    Case(
        "M2 near-miss",
        {"value": "12.2", "activity_measure": "ps_ss"},
        C,
        R.NO_MATCH,
    ),
    Case(
        "M3: unstated age, youth figure",
        {"value": "25.0"},
        M,
        R.RULE_FIRED,
        MisleadingRule.M3_AGE_GROUP,
        rows_used=("10.0", "25.0"),
    ),
    Case("M3 near-miss", {"value": "25.2"}, C, R.NO_MATCH),
    Case(
        "M3: stated 15-29, all-ages figure",
        {"value": "10.0", "age_group": "15-29"},
        M,
        R.RULE_FIRED,
        MisleadingRule.M3_AGE_GROUP,
        rows_used=("25.0", "10.0"),
    ),
    Case(
        "M3 with an exact integer, hedge would have supported it",
        {"value": "11"},
        M,
        R.RULE_FIRED,
        MisleadingRule.M3_AGE_GROUP,
        rows_used=("10.0", "11.5"),
    ),
    Case(
        "M4: stated urban, rural + urban figure",
        {"value": "10.0", "sector": "urban"},
        M,
        R.RULE_FIRED,
        MisleadingRule.M4_SECTOR,
        rows_used=("9.0", "10.0"),
    ),
    Case(
        "M4 on a defaulted sector: urban figure",
        {"value": "9.0"},
        M,
        R.RULE_FIRED,
        MisleadingRule.M4_SECTOR,
        rows_used=("10.0", "9.0"),
    ),
    Case("M4 near-miss", {"value": "9.2"}, C, R.NO_MATCH),
    Case(
        "M5: stated female, person figure",
        {"value": "10.0", "sex": "female"},
        M,
        R.RULE_FIRED,
        MisleadingRule.M5_SEX,
        rows_used=("14.0", "10.0"),
    ),
    Case("M5 near-miss", {"value": "10.3", "sex": "female"}, C, R.NO_MATCH),
    Case(
        "M6a: All India figure for a State",
        {"value": "6.0"},
        M,
        R.RULE_FIRED,
        MisleadingRule.M6A_NATIONAL_AS_STATE,
        rows_used=("10.0", "6.0"),
    ),
    Case("M6a near-miss", {"value": "6.2"}, C, R.NO_MATCH),
    Case(
        "M6b is disabled: a State's figure for India is CONTRADICTED",
        {"value": "10.0", "place": "India"},
        C,
        R.NO_MATCH,
        place=place(INDIA),
    ),
    Case(
        "hedged claims use the exact band for misleading rules",
        {"value": "8.6", "approximate": True},
        C,
        R.NO_MATCH,
    ),
    Case(
        "two stated dimensions off at once is CONTRADICTED",
        {"value": "10.0", "sex": "female", "sector": "urban"},
        C,
        R.NO_MATCH,
        rows_used=("16.0",),
    ),
    # --- breakdown gating ---------------------------------------------------------------
    Case("breakdown row ignored unless named", {"value": "30.0"}, C, R.NO_MATCH),
    Case(
        "named breakdown frames the claim",
        {"value": "30.0"},
        S,
        R.MATCHED_AGE_15_PLUS,
        metric=metric(GRADUATE),
    ),
    Case(
        "two breakdown values named",
        {"value": "30.0"},
        Outcome.NEEDS_CLARIFICATION,
        R.BREAKDOWN_AMBIGUOUS,
        metric=metric(GRADUATE, (BreakdownType.EDUCATION, "8.post graduate & above")),
    ),
    # --- NOT_VERIFIABLE -----------------------------------------------------------------
    Case(
        "blank cell: no framing row",
        {"value": "7.0", "place": "Chandigarh", "sector": "rural"},
        N,
        R.FRAMING_ROW_MISSING,
        place=place(CHANDIGARH),
    ),
    Case("period not stored", {"value": "10.0", "period": "2024"}, N, R.PERIOD_NOT_STORED),
    Case(
        "metric not matched",
        {"value": "10.0"},
        N,
        R.METRIC_NOT_MATCHED,
        metric=metric(indicators=0),
    ),
    Case("place not matched", {"value": "10.0"}, N, R.PLACE_NOT_MATCHED, place=place()),
    Case("count unit", {"value": "3", "unit": "count"}, N, R.COUNT_NOT_STORED),
    Case("ratio", {"value": "2", "comparison": "ratio", "unit": None}, N, R.COMPARISON_UNSUPPORTED),
    Case(
        "difference between two places",
        {"value": "4", "comparison": "difference", "place": "Kerala and Bihar"},
        N,
        R.COMPARISON_UNSUPPORTED,
        place=place(KERALA, BIHAR),
    ),
    Case(
        "points higher between two places is a difference",
        {
            "value": "4",
            "comparison": "above",
            "unit": "percentage_points",
            "place": "Kerala and Bihar",
        },
        N,
        R.COMPARISON_UNSUPPORTED,
        place=place(KERALA, BIHAR),
    ),
    Case(
        "baseline not stored",
        {"comparison": "increased", "baseline_period": "2021-22", "unit": None},
        N,
        R.BASELINE_NOT_STORED,
    ),
    Case(
        "change without a baseline",
        {"comparison": "increased", "unit": None},
        N,
        R.BASELINE_NOT_STORED,
    ),
    # --- M1 ---------------------------------------------------------------------------
    Case(
        "M1: a change across the 2025 design change",
        {"comparison": "increased", "baseline_period": "2023-24", "unit": None},
        M,
        R.RULE_FIRED,
        MisleadingRule.M1_DESIGN_CHANGE,
        rows_used=("10.0", "9.0"),
    ),
    Case(
        "a change within the old design holds",
        {
            "comparison": "increased",
            "period": "2023-24",
            "baseline_period": "2022-23",
            "unit": None,
        },
        S,
        R.COMPARISON_HOLDS,
        rows_used=("9.0", "8.0"),
    ),
    Case(
        "a change within the old design fails",
        {
            "comparison": "decreased",
            "period": "2023-24",
            "baseline_period": "2022-23",
            "unit": None,
        },
        C,
        R.COMPARISON_FAILS,
    ),
    # --- units --------------------------------------------------------------------------
    Case("other unit", {"value": "10", "unit": "other"}, C, R.UNIT_MIX),
    # --- above / below / rank / two places ------------------------------------------------
    Case("above holds", {"value": "9", "comparison": "above"}, S, R.COMPARISON_HOLDS),
    Case("above fails", {"value": "11", "comparison": "above"}, C, R.COMPARISON_FAILS),
    Case("below holds", {"value": "11", "comparison": "below"}, S, R.COMPARISON_HOLDS),
    Case(
        "two places: Kerala above Bihar",
        {"comparison": "above", "place": "Kerala and Bihar", "unit": None},
        S,
        R.COMPARISON_HOLDS,
        place=place(KERALA, BIHAR),
        rows_used=("10.0", "5.5"),
    ),
    Case(
        "two places: Bihar above Kerala",
        {"comparison": "above", "place": "Bihar and Kerala", "unit": None},
        C,
        R.COMPARISON_FAILS,
        place=place(BIHAR, KERALA),
    ),
    Case(
        "two places: Bihar below Kerala",
        {"comparison": "below", "place": "Bihar and Kerala", "unit": None},
        S,
        R.COMPARISON_HOLDS,
        place=place(BIHAR, KERALA),
    ),
    Case(
        "two places: one has no framing row",
        {"comparison": "above", "place": "Kerala and Chandigarh", "unit": None},
        N,
        R.FRAMING_ROW_MISSING,
        place=place(KERALA, CHANDIGARH),
    ),
    Case("highest holds", {"comparison": "highest", "unit": None}, S, R.RANK_HOLDS),
    Case(
        "highest fails",
        {"comparison": "highest", "place": "Bihar", "unit": None},
        C,
        R.RANK_FAILS,
        place=place(BIHAR),
    ),
    Case(
        "lowest holds",
        {"comparison": "lowest", "place": "Bihar", "unit": None},
        S,
        R.RANK_HOLDS,
        place=place(BIHAR),
    ),
    Case(
        "rank for India is unsupported",
        {"comparison": "highest", "place": "India", "unit": None},
        N,
        R.COMPARISON_UNSUPPORTED,
        place=place(INDIA),
    ),
    # --- questions and scope ------------------------------------------------------------
    Case(
        "needs clarification",
        {"place": None, "needs_clarification": True, "clarification_reason": "missing_place"},
        Outcome.NEEDS_CLARIFICATION,
        R.NEEDS_CLARIFICATION,
    ),
    Case(
        "vague place",
        {"value": "10.0", "place": "there"},
        Outcome.NEEDS_CLARIFICATION,
        R.PLACE_VAGUE,
        place=place(status=MatchStatus.VAGUE),
    ),
    Case(
        "two metrics",
        {"value": "10.0"},
        Outcome.NEEDS_CLARIFICATION,
        R.METRIC_AMBIGUOUS,
        metric=metric(indicators=2),
    ),
    Case(
        "two places without a comparison",
        {"value": "10.0", "place": "Kerala and Bihar"},
        Outcome.NEEDS_CLARIFICATION,
        R.PLACE_AMBIGUOUS,
        place=place(KERALA, BIHAR),
    ),
    Case(
        "no number and no comparison",
        {"comparison": None, "unit": None},
        Outcome.NEEDS_CLARIFICATION,
        R.NO_CHECKABLE_VALUE,
    ),
    Case(
        "out of scope",
        {"metric": None, "out_of_scope": True},
        Outcome.OUT_OF_SCOPE,
        R.OUT_OF_SCOPE,
    ),
]


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_verdict(case: Case) -> None:
    verdict = decide(claim(**case.claim), case.metric, case.place, ROWS, case.tolerance)
    assert (verdict.outcome, verdict.reason, verdict.rule) == (case.outcome, case.reason, case.rule)
    if case.rows_used:
        assert tuple(str(r.value) for r in verdict.rows_used) == case.rows_used


def test_there_are_at_least_30_cases() -> None:
    assert len(CASES) >= 30


def test_m6b_is_not_enabled() -> None:
    assert MisleadingRule.M6B_STATE_AS_NATIONAL not in ENABLED_RULES


def test_matched_definition_is_named() -> None:
    verdict = decide(claim(value="12.0"), metric(), place(KERALA), ROWS, TOLERANCE)
    assert verdict.matched_definition == "current weekly status, all ages, person, rural + urban"


def test_needs_clarification_reason_is_kept_from_the_claim() -> None:
    c = claim(place=None, needs_clarification=True, clarification_reason="missing_place")
    verdict = decide(c, None, None, ROWS, TOLERANCE)
    assert verdict.outcome is Outcome.NEEDS_CLARIFICATION
    assert c.clarification_reason is ClarificationReason.MISSING_PLACE
    assert verdict.rows_used == ()


# --- ADR 0029: split bands, with the default settings --------------------------------------

SPLIT_GEO = GeographyRef(9, "c:9", "Split State", "state")
SPLIT_ROWS = [
    row(SPLIT_GEO, "6.6"),  # F
    row(SPLIT_GEO, "6.9", sector=URBAN),  # urban neighbour, 0.1 from F
    row(GeographyRef(1, "c:99", "All India", "national"), "6.6"),
]


def split_verdict(value: str, rows: list[Row] | None = None) -> Outcome:
    c = claim(value=value, place="Split State")
    return decide(c, metric(), place(SPLIT_GEO), rows or SPLIT_ROWS, ToleranceConfig()).outcome


@pytest.mark.parametrize(
    ("value", "published", "supported"),
    [
        ("7", "6.6", True),  # correct rounding: SUPPORTED (ADR 0005, 0029)
        ("7", "7.6", False),  # more than half a unit away
        ("7.1", "7.2", False),  # one-decimal claim: ±0.05
        ("7", "6.5", True),  # inclusive edge of the SUPPORTED band
    ],
)
def test_supported_band_follows_the_claims_precision(
    value: str, published: str, supported: bool
) -> None:
    rows = [row(SPLIT_GEO, published)]
    assert (split_verdict(value, rows) is S) is supported


@pytest.mark.parametrize(
    ("neighbour", "outcome"),
    [
        ("21.3", M),  # 0.3 from an integer claim: the misleading band (±0.3) fires
        ("21.4", C),  # 0.4: outside the misleading band, unchanged by ADR 0029
    ],
)
def test_misleading_band_is_still_0_3(neighbour: str, outcome: Outcome) -> None:
    rows = [row(SPLIT_GEO, "20.0"), row(SPLIT_GEO, neighbour, sector=URBAN)]
    verdict = decide(
        claim(value="21", place="Split State"), metric(), place(SPLIT_GEO), rows, ToleranceConfig()
    )
    assert verdict.outcome is outcome
    if outcome is M:
        assert verdict.rule is MisleadingRule.M4_SECTOR
