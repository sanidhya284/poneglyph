"""The framing row F, the accepted alternatives and the one-dimension neighbours (P16).

- F: the claim's stated dimensions; unstated age group, sex and sector take the report's
  headline default (all ages, person, rural + urban; ADR 0017); an unstated activity measure
  starts at ps+ss.
- Accepted alternatives for unstated dimensions (ADR 0017, 0018), in this order:
  ps+ss all ages, ps+ss 15+, CWS all ages, CWS 15+ (only the unstated ones vary).
- A neighbour of F differs from it in exactly one dimension.
Breakdown gating (devlog P10): F carries the breakdown the claim names (or none), and every
row compared with F has the same breakdown, so a breakdown series only takes part when the
claim names it.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum

from poneglyph.dimensions import ActivityMeasure, AgeGroup, BreakdownType, Indicator, Sector, Sex
from poneglyph.verdict.types import Row

DIMENSIONS = ("sex", "sector", "activity_measure", "age_group")

# The report's headline definition (docs/datasets/plfs.md, "Headline definition"): the framing
# for any dimension a claim doesn't state (ADR 0012/0017).
HEADLINE_DEFAULT: dict[str, StrEnum] = {
    "sex": Sex.PERSON,
    "sector": Sector.RURAL_URBAN,
    "activity_measure": ActivityMeasure.PS_SS,
    "age_group": AgeGroup.ALL_AGES,
}
# Values accepted for an unstated dimension besides the headline default (ADR 0017, 0018).
SEARCHED_WHEN_UNSTATED: dict[str, set[StrEnum]] = {
    "activity_measure": {ActivityMeasure.PS_SS, ActivityMeasure.CWS},
    "age_group": {AgeGroup.ALL_AGES, AgeGroup.AGE_15_PLUS},
}
MEASURE_ORDER = (ActivityMeasure.PS_SS, ActivityMeasure.CWS)
AGE_ORDER = (AgeGroup.ALL_AGES, AgeGroup.AGE_15_PLUS)

_LABELS: dict[StrEnum, str] = {
    ActivityMeasure.PS_SS: "usual status (ps+ss)",
    ActivityMeasure.CWS: "current weekly status",
    ActivityMeasure.PS: "usual principal status",
    AgeGroup.ALL_AGES: "all ages",
    AgeGroup.AGE_15_PLUS: "age 15 and above",
    AgeGroup.AGE_15_29: "age 15-29",
    AgeGroup.AGE_15_59: "age 15-59",
    Sector.RURAL_URBAN: "rural + urban",
    Sector.RURAL: "rural",
    Sector.URBAN: "urban",
}


@dataclass(frozen=True)
class Definition:
    """Everything that identifies a row except the place and the value."""

    indicator: Indicator
    period_label: str
    activity_measure: ActivityMeasure
    age_group: AgeGroup
    sex: Sex
    sector: Sector
    breakdown_type: BreakdownType | None
    breakdown_value: str | None


def definition_of(row: Row) -> Definition:
    return Definition(
        row.indicator,
        row.period_label,
        row.activity_measure,
        row.age_group,
        row.sex,
        row.sector,
        row.breakdown_type,
        row.breakdown_value,
    )


def describe(row: Row) -> str:
    """e.g. "current weekly status, all ages, person, rural + urban" (+ the breakdown)."""
    parts = [
        _LABELS[row.activity_measure],
        _LABELS[row.age_group],
        row.sex.value,
        _LABELS[row.sector],
    ]
    if row.breakdown_type is not None:
        parts.append(f"{row.breakdown_type.value}: {row.breakdown_value}")
    return ", ".join(parts)


def find(rows: Sequence[Row], geography_id: int, wanted: Definition) -> Row | None:
    for row in rows:
        if row.geography_id == geography_id and definition_of(row) == wanted:
            return row
    return None


def framing_definition(
    indicator: Indicator,
    period_label: str,
    stated: dict[str, StrEnum | None],
    breakdown: tuple[BreakdownType, str] | None,
) -> Definition:
    """F's definition: stated values, the headline default for the rest."""

    def pick(dimension: str) -> StrEnum:
        value = stated.get(dimension)
        return value if value is not None else HEADLINE_DEFAULT[dimension]

    return Definition(
        indicator=indicator,
        period_label=period_label,
        activity_measure=ActivityMeasure(pick("activity_measure")),
        age_group=AgeGroup(pick("age_group")),
        sex=Sex(pick("sex")),
        sector=Sector(pick("sector")),
        breakdown_type=breakdown[0] if breakdown else None,
        breakdown_value=breakdown[1] if breakdown else None,
    )


def accepted_definitions(f: Definition, stated: dict[str, StrEnum | None]) -> list[Definition]:
    """F first, then the alternatives an unstated measure or age group accepts (ADR 0018
    order: the measure varies slowest)."""
    measures = MEASURE_ORDER if stated.get("activity_measure") is None else (f.activity_measure,)
    ages = AGE_ORDER if stated.get("age_group") is None else (f.age_group,)
    found: list[Definition] = []
    for measure in measures:
        for age in ages:
            candidate = replace(f, activity_measure=measure, age_group=age)
            if candidate not in found:
                found.append(candidate)
    if f in found:
        found.remove(f)
    return [f, *found]


def neighbours(f: Definition, dimension: str) -> list[Definition]:
    """Definitions equal to F except on `dimension`, in the enum's order."""
    if dimension == "activity_measure":
        return [replace(f, activity_measure=v) for v in ActivityMeasure if v != f.activity_measure]
    if dimension == "age_group":
        return [replace(f, age_group=v) for v in AgeGroup if v != f.age_group]
    if dimension == "sex":
        return [replace(f, sex=v) for v in Sex if v != f.sex]
    if dimension == "sector":
        return [replace(f, sector=v) for v in Sector if v != f.sector]
    raise ValueError(f"not a dimension: {dimension!r}")
