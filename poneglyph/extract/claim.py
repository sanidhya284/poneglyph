"""The Claim schema: what an extractor produces from one pasted claim (ADR 0025).

Field names match the eval claim files' `expected_fields` (ADR 0012). Every field is filled
only from what the claim text says; null means "the claim doesn't say", never a default:
- a null dimension (sex, sector, activity measure, age group) is "unstated" (ADR 0017/0018);
- a missing metric, place or period makes the claim needs_clarification (ADR 0012, rule 5).

Numbers and units are separate, strictly typed fields. Every numeric field's JSON schema is
number-only, because a model offered "number or string" returned "7 percent" (P11b). The
schema has no verdict field: the LLM never decides a verdict (rule 1).
"""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, WithJsonSchema, model_validator

from poneglyph.dimensions import ActivityMeasure, AgeGroup, Sector, Sex

# A number in Python (Decimal, exact), but number-only in the JSON schema sent to a model.
# Pydantic's default schema for Decimal also allows a string.
NumberOrNull = Annotated[
    Decimal | None,
    WithJsonSchema({"anyOf": [{"type": "number"}, {"type": "null"}]}),
]


class Comparison(StrEnum):
    EQUALS = "equals"
    ABOVE = "above"
    BELOW = "below"
    INCREASED = "increased"
    DECREASED = "decreased"
    HIGHEST = "highest"
    LOWEST = "lowest"
    # A ratio between two values ("double", "half", "three times") or a difference stated as
    # an amount ("4 points higher than"). Not checked in v1: NOT_VERIFIABLE (ADR 0014).
    RATIO = "ratio"
    DIFFERENCE = "difference"


class Unit(StrEnum):
    """The unit the claim states. PLFS publishes percentages only (docs/datasets/plfs.md)."""

    PERCENT = "percent"
    # A change between two percentages, e.g. "rose by 2 points".
    PERCENTAGE_POINTS = "percentage_points"
    # An absolute number of people, e.g. "3 crore unemployed".
    COUNT = "count"
    # Any other unit the claim states.
    OTHER = "other"


class ClarificationReason(StrEnum):
    MISSING_METRIC = "missing_metric"
    MISSING_PLACE = "missing_place"
    MISSING_PERIOD = "missing_period"
    # Set by code, never by a model:
    TOO_LONG = "too_long"  # longer than MAX_CLAIM_CHARS; no extraction call was made
    EXTRACTION_FAILED = "extraction_failed"  # invalid output twice (one retry)


class Claim(BaseModel):
    """One extracted claim. Unknown keys are errors, so a model can't add a "verdict"."""

    model_config = ConfigDict(extra="forbid")

    metric: str | None
    place: str | None
    period: str | None
    baseline_period: str | None
    comparison: Comparison | None
    value: NumberOrNull
    unit: Unit | None
    # True when the claim hedges the number ("about 7%", "nearly 7 percent"); the verdict
    # engine uses it for rounding tolerance.
    approximate: bool
    sex: Sex | None
    sector: Sector | None
    activity_measure: ActivityMeasure | None
    age_group: AgeGroup | None
    # The population group the claim is about, as written ("Scheduled Tribes", "Muslims",
    # "graduates"), or None. The matcher reads a breakdown from it (ADR 0041).
    group: str | None
    # A claim about a person's character or crimes (ADR 0005): gets a fixed response.
    out_of_scope: bool
    needs_clarification: bool
    clarification_reason: ClarificationReason | None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.value is not None and self.comparison is None:
            raise ValueError("comparison must be set when value is set")
        if self.needs_clarification != (self.clarification_reason is not None):
            raise ValueError("clarification_reason is set exactly when needs_clarification is")
        return self


REQUIRED_FIELDS: tuple[tuple[str, ClarificationReason], ...] = (
    ("metric", ClarificationReason.MISSING_METRIC),
    ("place", ClarificationReason.MISSING_PLACE),
    ("period", ClarificationReason.MISSING_PERIOD),
)


def needing_clarification(claim: Claim, reason: ClarificationReason) -> Claim:
    """The same claim marked needs_clarification. No field is filled in or changed."""
    return claim.model_copy(update={"needs_clarification": True, "clarification_reason": reason})


def clarification_from_fields(claim: Claim) -> Claim:
    """The code, not the model, decides whether a claim needs clarification (ADR 0042).

    The model's needs_clarification and clarification_reason are dropped, then
    enforce_required_fields marks the claim from its metric, place and period alone. Its only
    reasons are those three fields, so the flag adds nothing the fields don't say, and a model
    can contradict itself (dev-0020: "missing_metric" with the metric filled in).
    """
    cleared = claim.model_copy(update={"needs_clarification": False, "clarification_reason": None})
    return enforce_required_fields(cleared)


def enforce_required_fields(claim: Claim) -> Claim:
    """A claim missing its metric, place or period needs clarification (ADR 0012, rule 5).
    Out-of-scope claims are left alone: they get a fixed response, not a question."""
    if claim.needs_clarification or claim.out_of_scope:
        return claim
    for field, reason in REQUIRED_FIELDS:
        if getattr(claim, field) is None:
            return needing_clarification(claim, reason)
    return claim


def unextracted(reason: ClarificationReason) -> Claim:
    """A claim with nothing extracted (too long, or extraction failed): every field null."""
    return Claim(
        metric=None,
        place=None,
        period=None,
        baseline_period=None,
        comparison=None,
        value=None,
        unit=None,
        approximate=False,
        sex=None,
        sector=None,
        activity_measure=None,
        age_group=None,
        group=None,
        out_of_scope=False,
        needs_clarification=True,
        clarification_reason=reason,
    )
