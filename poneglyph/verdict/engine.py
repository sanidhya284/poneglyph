"""The verdict engine: one claim, its matches and the stored rows in; one verdict out (P16).

Pure Python (rule 2): no I/O, no LLM. The caller supplies the rows (from `latest_observations`):
every row for the matched indicator and period at the claim's place(s), plus All India (for
M6a) and every State/UT (for highest/lowest), plus the baseline period's rows for a change.

Order (ADR 0012, as refined by 0016, 0017, 0018 and 0014):
0. Questions and scope: out of scope; needs clarification (from extraction, a vague place, two
   metrics, two places without a comparison, two breakdown values); no metric or place match
   → NOT_VERIFIABLE. Ratios and stated differences → NOT_VERIFIABLE (comparison_unsupported).
1. NOT_VERIFIABLE: a count unit; a period that isn't stored; no framing row F (nor any accepted
   alternative for an unstated measure or age group).
2. M1_design_change: a change whose two periods straddle 2025-01-01 (both rows stored).
3. SUPPORTED: the value matches F, then the accepted alternatives in order (ADR 0018); above /
   below against F; highest / lowest among the States/UTs; two places compared directly.
4. M2..M6a, first that fires (M6b is disabled in v1, ADR 0016), always with the
   misleading-rules band (ADR 0029).
5. CONTRADICTED.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from enum import StrEnum

from poneglyph.dimensions import AgeGroup, BreakdownType
from poneglyph.extract.claim import Claim, Comparison, Unit
from poneglyph.match.period import canonical_period
from poneglyph.match.types import GeographyRef, MatchStatus, MetricMatch, PlaceMatch
from poneglyph.verdict.framing import (
    Definition,
    accepted_definitions,
    definition_of,
    describe,
    find,
    framing_definition,
    neighbours,
)
from poneglyph.verdict.tolerance import (
    ToleranceConfig,
    hedge_band,
    matches,
    misleading_band,
    supported_band,
)
from poneglyph.verdict.types import (
    ENABLED_RULES,
    MisleadingRule,
    Outcome,
    ReasonCode,
    Row,
    Verdict,
)

DESIGN_CHANGE_DATE = date(2025, 1, 1)  # PLFS sample design revamped (docs/datasets/plfs.md)
RANKED_LEVELS = ("state", "ut")
_RULE_DIMENSION = {
    MisleadingRule.M2_ACTIVITY_MEASURE: "activity_measure",
    MisleadingRule.M3_AGE_GROUP: "age_group",
    MisleadingRule.M4_SECTOR: "sector",
    MisleadingRule.M5_SEX: "sex",
}
# ADR 0018: with the age group unstated, these are accepted, so M3 never fires on them.
_ACCEPTED_AGES = (AgeGroup.ALL_AGES, AgeGroup.AGE_15_PLUS)


def _verdict(
    outcome: Outcome,
    reason: ReasonCode,
    rows: tuple[Row, ...] = (),
    rule: MisleadingRule | None = None,
    matched: Row | None = None,
) -> Verdict:
    return Verdict(outcome, reason, rule, rows, describe(matched) if matched else None)


def _question(reason: ReasonCode) -> Verdict:
    return _verdict(Outcome.NEEDS_CLARIFICATION, reason)


def _not_verifiable(reason: ReasonCode, rows: tuple[Row, ...] = ()) -> Verdict:
    return _verdict(Outcome.NOT_VERIFIABLE, reason, rows)


def _stated(claim: Claim) -> dict[str, StrEnum | None]:
    return {
        "sex": claim.sex,
        "sector": claim.sector,
        "activity_measure": claim.activity_measure,
        "age_group": claim.age_group,
    }


def _framing_row(rows: Sequence[Row], geography_id: int, accepted: list[Definition]) -> Row | None:
    """F, or (if F itself isn't published) the first accepted alternative that is."""
    for definition in accepted:
        found = find(rows, geography_id, definition)
        if found is not None:
            return found
    return None


def decide(
    claim: Claim,
    metric: MetricMatch | None,
    place: PlaceMatch | None,
    rows: Sequence[Row],
    tolerance: ToleranceConfig,
) -> Verdict:
    # --- 0. questions and scope ----------------------------------------------------------
    if claim.out_of_scope:
        return _verdict(Outcome.OUT_OF_SCOPE, ReasonCode.OUT_OF_SCOPE)
    if claim.needs_clarification or metric is None or place is None:
        return _question(ReasonCode.NEEDS_CLARIFICATION)
    if place.status is MatchStatus.VAGUE:
        return _question(ReasonCode.PLACE_VAGUE)
    if metric.status is MatchStatus.AMBIGUOUS:
        return _question(ReasonCode.METRIC_AMBIGUOUS)
    if metric.status is MatchStatus.NO_MATCH:
        return _not_verifiable(ReasonCode.METRIC_NOT_MATCHED)
    if place.status is MatchStatus.NO_MATCH:
        return _not_verifiable(ReasonCode.PLACE_NOT_MATCHED)
    comparison = claim.comparison
    if comparison in (Comparison.RATIO, Comparison.DIFFERENCE):
        return _not_verifiable(ReasonCode.COMPARISON_UNSUPPORTED)
    two_places = place.status is MatchStatus.AMBIGUOUS
    if two_places:
        if comparison not in (Comparison.ABOVE, Comparison.BELOW) or len(place.geographies) != 2:
            return _question(ReasonCode.PLACE_AMBIGUOUS)
        if claim.unit is Unit.PERCENTAGE_POINTS:  # "4 points higher than": a difference
            return _not_verifiable(ReasonCode.COMPARISON_UNSUPPORTED)

    named: set[tuple[BreakdownType, str]] = {
        (ref.type, ref.value) for ref in metric.breakdowns if ref.value is not None
    }
    if len(named) > 1:
        return _question(ReasonCode.BREAKDOWN_AMBIGUOUS)
    breakdown = next(iter(named)) if named else None

    # --- 1. NOT_VERIFIABLE ------------------------------------------------------------------
    if claim.unit is Unit.COUNT:
        return _not_verifiable(ReasonCode.COUNT_NOT_STORED)
    period_label = canonical_period(claim.period or "")
    if period_label is None or period_label not in {row.period_label for row in rows}:
        return _not_verifiable(ReasonCode.PERIOD_NOT_STORED)

    stated = _stated(claim)
    indicator = metric.indicators[0]
    nominal_f = framing_definition(indicator, period_label, stated, breakdown)
    accepted = accepted_definitions(nominal_f, stated)

    if two_places:
        return _two_places(claim, place.geographies, rows, accepted)

    geography = place.geographies[0]
    f_row = _framing_row(rows, geography.id, accepted)
    if f_row is None:
        return _not_verifiable(ReasonCode.FRAMING_ROW_MISSING)
    if claim.unit is Unit.OTHER:
        return _verdict(Outcome.CONTRADICTED, ReasonCode.UNIT_MIX, (f_row,))

    # --- 2. changes over time: M1, or the baseline isn't stored ------------------------------
    if comparison in (Comparison.INCREASED, Comparison.DECREASED):
        return _change(claim, comparison, f_row, rows)

    # --- 3.. levels, comparisons and ranks -----------------------------------------------------
    if comparison in (Comparison.HIGHEST, Comparison.LOWEST):
        return _rank(comparison, geography, f_row, rows)
    if claim.value is None or comparison is None:
        return _question(ReasonCode.NO_CHECKABLE_VALUE)
    if comparison in (Comparison.ABOVE, Comparison.BELOW):
        holds = (
            f_row.value > claim.value
            if comparison is Comparison.ABOVE
            else f_row.value < claim.value
        )
        reason = ReasonCode.COMPARISON_HOLDS if holds else ReasonCode.COMPARISON_FAILS
        return _verdict(Outcome.SUPPORTED if holds else Outcome.CONTRADICTED, reason, (f_row,))
    return _level(claim, claim.value, geography, nominal_f, accepted, f_row, rows, tolerance)


def _level(
    claim: Claim,
    value: Decimal,
    geography: GeographyRef,
    nominal_f: Definition,
    accepted: list[Definition],
    f_row: Row,
    rows: Sequence[Row],
    tolerance: ToleranceConfig,
) -> Verdict:
    """An "equals" claim: SUPPORTED, then M2..M6a, then CONTRADICTED."""
    # SUPPORTED: F, then the accepted alternatives (the hedge band only applies here).
    for definition in accepted:
        candidate = find(rows, geography.id, definition)
        if candidate is None:
            continue
        band = (
            hedge_band(value, candidate.value, tolerance)
            if claim.approximate
            else supported_band(value, tolerance)
        )
        if matches(value, candidate.value, band):
            used = (f_row,) if candidate is f_row else (f_row, candidate)
            return _verdict(
                Outcome.SUPPORTED,
                _supported_reason(claim, nominal_f, candidate),
                used,
                None,
                candidate,
            )

    # M2..M6a with the misleading-rules band (ADR 0029), on F's own definition.
    exact = misleading_band(value, tolerance)
    f_definition = definition_of(f_row)
    for rule in ENABLED_RULES:
        matched = _rule_match(rule, claim, value, exact, geography, f_definition, rows)
        if matched is not None:
            return _verdict(
                Outcome.MISLEADING_WITHOUT_CONTEXT,
                ReasonCode.RULE_FIRED,
                (f_row, matched),
                rule,
                matched,
            )
    return _verdict(Outcome.CONTRADICTED, ReasonCode.NO_MATCH, (f_row,))


def _supported_reason(claim: Claim, nominal_f: Definition, matched: Row) -> ReasonCode:
    if claim.unit is Unit.PERCENTAGE_POINTS:
        return ReasonCode.UNIT_WORDING  # right number, "points" used for a level (ADR 0014)
    if matched.activity_measure != nominal_f.activity_measure:
        return ReasonCode.MATCHED_MEASURE_SEARCH
    if matched.age_group != nominal_f.age_group:
        return ReasonCode.MATCHED_AGE_15_PLUS
    return ReasonCode.MATCHED_FRAMING


def _rule_match(
    rule: MisleadingRule,
    claim: Claim,
    value: Decimal,
    band: Decimal,
    geography: GeographyRef,
    f_definition: Definition,
    rows: Sequence[Row],
) -> Row | None:
    if rule is MisleadingRule.M1_DESIGN_CHANGE:
        return None  # a change rule, handled in _change
    if rule is MisleadingRule.M6A_NATIONAL_AS_STATE:
        if geography.level not in RANKED_LEVELS:
            return None
        for row in rows:
            if row.geography_level == "national" and definition_of(row) == f_definition:
                return row if matches(value, row.value, band) else None
        return None
    dimension = _RULE_DIMENSION[rule]
    if rule is MisleadingRule.M2_ACTIVITY_MEASURE and claim.activity_measure is None:
        return None  # M2 needs the measure stated (ADR 0012/0017)
    for definition in neighbours(f_definition, dimension):
        if (
            rule is MisleadingRule.M3_AGE_GROUP
            and claim.age_group is None
            and definition.age_group in _ACCEPTED_AGES
        ):
            continue
        candidate = find(rows, geography.id, definition)
        if candidate is not None and matches(value, candidate.value, band):
            return candidate
    return None


def _change(claim: Claim, comparison: Comparison, f_row: Row, rows: Sequence[Row]) -> Verdict:
    baseline_label = canonical_period(claim.baseline_period or "")
    baseline = (
        find(rows, f_row.geography_id, replace(definition_of(f_row), period_label=baseline_label))
        if baseline_label is not None
        else None
    )
    if baseline is None:
        return _not_verifiable(ReasonCode.BASELINE_NOT_STORED, (f_row,))
    straddles = (f_row.period_start >= DESIGN_CHANGE_DATE) != (
        baseline.period_start >= DESIGN_CHANGE_DATE
    )
    if straddles:
        return _verdict(
            Outcome.MISLEADING_WITHOUT_CONTEXT,
            ReasonCode.RULE_FIRED,
            (f_row, baseline),
            MisleadingRule.M1_DESIGN_CHANGE,
            baseline,
        )
    rose = f_row.value > baseline.value
    fell = f_row.value < baseline.value
    holds = rose if comparison is Comparison.INCREASED else fell
    reason = ReasonCode.COMPARISON_HOLDS if holds else ReasonCode.COMPARISON_FAILS
    return _verdict(Outcome.SUPPORTED if holds else Outcome.CONTRADICTED, reason, (f_row, baseline))


def _rank(
    comparison: Comparison, geography: GeographyRef, f_row: Row, rows: Sequence[Row]
) -> Verdict:
    if geography.level not in RANKED_LEVELS:
        return _not_verifiable(ReasonCode.COMPARISON_UNSUPPORTED, (f_row,))
    f_definition = definition_of(f_row)
    peers = [
        row
        for row in rows
        if row.geography_level in RANKED_LEVELS and definition_of(row) == f_definition
    ]
    pick = max if comparison is Comparison.HIGHEST else min
    top = pick(peers, key=lambda row: row.value)
    holds = f_row.value == top.value  # ties count
    if holds:
        return _verdict(Outcome.SUPPORTED, ReasonCode.RANK_HOLDS, (f_row,))
    return _verdict(Outcome.CONTRADICTED, ReasonCode.RANK_FAILS, (f_row, top))


def _two_places(
    claim: Claim,
    geographies: tuple[GeographyRef, ...],
    rows: Sequence[Row],
    accepted: list[Definition],
) -> Verdict:
    """ "Higher in A than in B": compare the two places' F rows (P14 note)."""
    first = _framing_row(rows, geographies[0].id, accepted)
    second = _framing_row(rows, geographies[1].id, accepted)
    if first is None or second is None:
        return _not_verifiable(ReasonCode.FRAMING_ROW_MISSING)
    if claim.comparison is Comparison.ABOVE:
        holds = first.value > second.value
    else:
        holds = first.value < second.value
    reason = ReasonCode.COMPARISON_HOLDS if holds else ReasonCode.COMPARISON_FAILS
    return _verdict(Outcome.SUPPORTED if holds else Outcome.CONTRADICTED, reason, (first, second))
