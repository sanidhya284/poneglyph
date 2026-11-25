"""Verdict types: rows in, a verdict out (P16). Plain data, no I/O (rule 2)."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from poneglyph.dimensions import ActivityMeasure, AgeGroup, BreakdownType, Indicator, Sector, Sex


class MisleadingRule(StrEnum):
    """Closed list of misleading-context rules, in precedence order (ADR 0012)."""

    M1_DESIGN_CHANGE = "M1_design_change"
    M2_ACTIVITY_MEASURE = "M2_activity_measure"
    M3_AGE_GROUP = "M3_age_group"
    M4_SECTOR = "M4_sector"
    M5_SEX = "M5_sex"
    M6A_NATIONAL_AS_STATE = "M6a_national_as_state"
    M6B_STATE_AS_NATIONAL = "M6b_state_as_national"


# ADR 0016: rules switched off in v1 by the chance-match check.
DISABLED_RULES_V1 = frozenset({MisleadingRule.M6B_STATE_AS_NATIONAL})
ENABLED_RULES = tuple(rule for rule in MisleadingRule if rule not in DISABLED_RULES_V1)


class Outcome(StrEnum):
    """The four verdicts plus the two non-verdict outcomes (ADR 0005)."""

    SUPPORTED = "SUPPORTED"
    CONTRADICTED = "CONTRADICTED"
    MISLEADING_WITHOUT_CONTEXT = "MISLEADING_WITHOUT_CONTEXT"
    NOT_VERIFIABLE = "NOT_VERIFIABLE"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"


class ReasonCode(StrEnum):
    """Why the engine reached its outcome. Closed list; each is tested."""

    # SUPPORTED
    MATCHED_FRAMING = "matched_framing"  # the value matches F
    MATCHED_MEASURE_SEARCH = "matched_measure_search"  # unstated measure: matched CWS
    MATCHED_AGE_15_PLUS = "matched_age_15_plus"  # unstated age: matched 15 and above
    UNIT_WORDING = "unit_wording"  # right number, stated in "points" for a level (ADR 0014)
    COMPARISON_HOLDS = "comparison_holds"
    RANK_HOLDS = "rank_holds"
    # MISLEADING_WITHOUT_CONTEXT
    RULE_FIRED = "rule_fired"
    # CONTRADICTED
    NO_MATCH = "no_match"
    UNIT_MIX = "unit_mix"
    COMPARISON_FAILS = "comparison_fails"
    RANK_FAILS = "rank_fails"
    # NOT_VERIFIABLE
    FRAMING_ROW_MISSING = "framing_row_missing"
    PERIOD_NOT_STORED = "period_not_stored"
    METRIC_NOT_MATCHED = "metric_not_matched"
    PLACE_NOT_MATCHED = "place_not_matched"
    COUNT_NOT_STORED = "count_not_stored"
    BASELINE_NOT_STORED = "baseline_not_stored"
    COMPARISON_UNSUPPORTED = "comparison_unsupported"
    # NEEDS_CLARIFICATION
    NEEDS_CLARIFICATION = "needs_clarification"
    PLACE_VAGUE = "place_vague"
    PLACE_AMBIGUOUS = "place_ambiguous"
    METRIC_AMBIGUOUS = "metric_ambiguous"
    BREAKDOWN_AMBIGUOUS = "breakdown_ambiguous"
    NO_CHECKABLE_VALUE = "no_checkable_value"
    # OUT_OF_SCOPE
    OUT_OF_SCOPE = "out_of_scope"


@dataclass(frozen=True)
class Row:
    """One stored observation with its definition (read from `latest_observations`, ADR 0021)."""

    indicator: Indicator
    geography_id: int
    geography_name: str
    geography_level: str  # national | state | ut | district
    period_start: date
    period_end: date
    period_label: str
    activity_measure: ActivityMeasure
    age_group: AgeGroup
    sex: Sex
    sector: Sector
    breakdown_type: BreakdownType | None
    breakdown_value: str | None
    value: Decimal
    source_id: int = 0
    report_table: str | None = None
    report_page: int | None = None
    series_code: str = ""


@dataclass(frozen=True)
class Verdict:
    """The decision, why, which rule (if any), and the rows it rests on (F first)."""

    outcome: Outcome
    reason: ReasonCode
    rule: MisleadingRule | None = None
    rows_used: tuple[Row, ...] = ()
    # The definition of the row that matched, e.g. "current weekly status, all ages, person,
    # rural + urban", so the response can say which definition the number belongs to.
    matched_definition: str | None = None
