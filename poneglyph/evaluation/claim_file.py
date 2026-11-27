"""The eval claim-file format: one YAML file per hand-labelled claim (ADR 0006).

Files live in eval/claims/dev/<id>.yaml (and eval/claims/test/, which is never edited).
Vocabularies for sex, sector, activity measure and age group are the PLFS values in
docs/datasets/plfs.md, with spaces and "+" normalised. Misleading rule ids are the closed
list in ADR 0012.
"""

from decimal import Decimal
from enum import StrEnum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from poneglyph.config import Settings
from poneglyph.dimensions import ActivityMeasure, AgeGroup, Sector, Sex
from poneglyph.extract.claim import Comparison, Unit
from poneglyph.verdict.framing import DIMENSIONS, HEADLINE_DEFAULT, SEARCHED_WHEN_UNSTATED
from poneglyph.verdict.types import DISABLED_RULES_V1, MisleadingRule

# Re-exported: claim files use the Claim schema's enums and the verdict engine's rule list, so
# each is defined once.
__all__ = [
    "DIMENSIONS",
    "DISABLED_RULES_V1",
    "HEADLINE_DEFAULT",
    "SEARCHED_WHEN_UNSTATED",
    "Comparison",
    "MisleadingRule",
    "Unit",
]

# Same limit the API will apply to pasted claims (Settings.max_claim_chars default).
MAX_CLAIM_CHARS: int = Settings.model_fields["max_claim_chars"].default


class ExpectedVerdict(StrEnum):
    """The four verdicts plus the two non-verdict outcomes from ADR 0005."""

    SUPPORTED = "SUPPORTED"
    CONTRADICTED = "CONTRADICTED"
    MISLEADING_WITHOUT_CONTEXT = "MISLEADING_WITHOUT_CONTEXT"
    NOT_VERIFIABLE = "NOT_VERIFIABLE"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"


# Outcomes that are decided from evidence rows, so the claim file must name them.
VERDICTS_WITH_EVIDENCE = {
    ExpectedVerdict.SUPPORTED,
    ExpectedVerdict.CONTRADICTED,
    ExpectedVerdict.MISLEADING_WITHOUT_CONTEXT,
}


# ADR 0012/0017: rules that fire on one dimension, and that dimension. M3-M5 fire on a stated
# or defaulted value; M2 only on a stated activity measure (STATED_ONLY_RULES).
DIMENSION_OF_RULE = {
    MisleadingRule.M2_ACTIVITY_MEASURE: "activity_measure",
    MisleadingRule.M3_AGE_GROUP: "age_group",
    MisleadingRule.M4_SECTOR: "sector",
    MisleadingRule.M5_SEX: "sex",
}
STATED_ONLY_RULES = {MisleadingRule.M2_ACTIVITY_MEASURE}


class Phrasing(StrEnum):
    """Who wrote the claim's wording (every eval metric is split by it, P18)."""

    HUMAN = "human"  # written by a person, in their own words
    LLM_ASSISTED = "llm_assisted"  # drafted or reworded with an LLM's help


class Constructed(StrEnum):
    """How the claim was made, so reports can split them (worksheet-built claims test extraction,
    matching and the engine end to end against spec labels; blind claims are the independent
    check)."""

    WORKSHEET = (
        "worksheet"  # built from eval/claims/worksheet.md (scripts/build_claim_worksheet.py)
    )
    HAND_WRITTEN = "hand_written"  # written by the project's author without the worksheet
    FRIEND_WRITTEN = "friend_written"  # written blind by someone else


class Tag(StrEnum):
    """Closed list. Adding a tag is a code change, so typos can't create new ones."""

    ROUNDING = "rounding"
    OUTDATED = "outdated"
    UNIT_MIX = "unit_mix"
    STATE_VS_NATIONAL = "state_vs_national"
    DEFINITION_MISMATCH = "definition_mismatch"
    OUT_OF_SCOPE = "out_of_scope"
    ACTIVITY_MEASURE_MISMATCH = "activity_measure_mismatch"
    AGE_GROUP_MISMATCH = "age_group_mismatch"
    SECTOR_MISMATCH = "sector_mismatch"
    SEX_MISMATCH = "sex_mismatch"
    DESIGN_CHANGE = "design_change"
    AMBIGUOUS = "ambiguous"


class _Strict(BaseModel):
    """Unknown keys are errors, so a typo in a claim file can't be silently ignored."""

    model_config = ConfigDict(extra="forbid")


class ExpectedFields(_Strict):
    """What a correct extraction of the claim should produce. null = the claim doesn't say."""

    metric: str | None
    place: str | None
    period: str | None
    baseline_period: str | None
    comparison: Comparison | None
    value: Decimal | None
    unit: Unit | None
    # True when the claim hedges its number ("about 7%"). Required: never defaulted.
    approximate: bool
    sex: Sex | None
    sector: Sector | None
    activity_measure: ActivityMeasure | None
    age_group: AgeGroup | None
    # The population group as written ("Scheduled Tribes"), or null (ADR 0041). Optional so
    # files written before the field existed stay valid; there it means "states no group".
    group: str | None = None
    # True only for a claim about a person's character or crimes (ADR 0005).
    out_of_scope: bool

    @field_validator("value", mode="before")
    @classmethod
    def value_must_be_quoted(cls, raw: Any) -> Any:
        """YAML reads 4.2 as a float, which can't hold every decimal exactly. Require '4.2'."""
        if raw is None or isinstance(raw, str):
            return raw
        raise ValueError(f"value must be a quoted string like '4.2', got {raw!r}")

    @model_validator(mode="after")
    def value_needs_comparison(self) -> Self:
        if self.value is not None and self.comparison is None:
            raise ValueError("comparison must be set when value is set")
        return self


class EvidenceRef(_Strict):
    """One expected evidence row: where it is, and which definition (dimensions) it has.

    Recording the row's dimensions shows which definition a claim's number matched, e.g.
    when an unstated dimension matched a non-headline value (ADR 0012, step 3b).
    """

    source: str = Field(min_length=1)  # a "path" in data/raw/manifest.json
    report_table: str | None = Field(default=None, pattern=r"^\d+(\.\d+)?$")
    report_page: int | None = Field(default=None, ge=1)  # PDF page number
    place: str = Field(min_length=1)
    period: str = Field(min_length=1)
    sex: Sex | None
    sector: Sector | None
    activity_measure: ActivityMeasure | None
    age_group: AgeGroup | None
    breakdown: str | None  # e.g. an education level or social group, as the report names it


class ClaimFile(_Strict):
    """One labelled claim. File name must be <id>.yaml (checked by the validator)."""

    # dev-/test- for the splits; syn- only in eval/claims/synthetic-eval (checked by the
    # validator, which matches the prefix to the folder).
    id: str = Field(pattern=r"^(dev|test|syn)-\d{4}$")
    text: str = Field(min_length=1, max_length=MAX_CLAIM_CHARS)
    expected_verdict: ExpectedVerdict
    expected_fields: ExpectedFields
    expected_evidence: list[EvidenceRef]
    expected_misleading_rule: MisleadingRule | None
    tags: list[Tag]
    phrasing: Phrasing
    # Optional so earlier claim files stay valid; new files get it from the templates.
    constructed: Constructed | None = None
    author: str = Field(min_length=1)
    notes: str | None

    @model_validator(mode="after")
    def verdict_matches_evidence_and_rule(self) -> Self:
        needs_evidence = self.expected_verdict in VERDICTS_WITH_EVIDENCE
        if needs_evidence and not self.expected_evidence:
            raise ValueError(
                f"expected_evidence must not be empty for {self.expected_verdict.value}"
            )
        if not needs_evidence and self.expected_evidence:
            raise ValueError(f"expected_evidence must be empty for {self.expected_verdict.value}")

        is_misleading = self.expected_verdict is ExpectedVerdict.MISLEADING_WITHOUT_CONTEXT
        if is_misleading and self.expected_misleading_rule is None:
            raise ValueError("expected_misleading_rule is required for MISLEADING_WITHOUT_CONTEXT")
        if not is_misleading and self.expected_misleading_rule is not None:
            raise ValueError(
                "expected_misleading_rule must be null unless the verdict is "
                "MISLEADING_WITHOUT_CONTEXT"
            )

        if self.expected_misleading_rule is not None:
            self._check_rule(self.expected_misleading_rule)
        if self.expected_verdict is ExpectedVerdict.SUPPORTED:
            self._check_row_agrees_with_stated_dimensions(0)
            self._check_supported_row(0)
        if self.expected_verdict in (
            ExpectedVerdict.CONTRADICTED,
            ExpectedVerdict.MISLEADING_WITHOUT_CONTEXT,
        ):
            self._check_framing_row(0)

        if self.expected_fields.out_of_scope != (
            self.expected_verdict is ExpectedVerdict.OUT_OF_SCOPE
        ):
            raise ValueError(
                "expected_fields.out_of_scope is true exactly when the verdict is OUT_OF_SCOPE"
            )
        pairs = (
            (Tag.OUT_OF_SCOPE, ExpectedVerdict.OUT_OF_SCOPE),
            (Tag.AMBIGUOUS, ExpectedVerdict.NEEDS_CLARIFICATION),
        )
        for tag, verdict in pairs:
            if (tag in self.tags) != (self.expected_verdict is verdict):
                raise ValueError(f"the {tag.value} tag and the {verdict.value} verdict go together")
        return self

    def _stated(self, dimension: str) -> object:
        """The claim's value for a dimension; None means unstated."""
        return getattr(self.expected_fields, dimension)

    def _check_row_agrees_with_stated_dimensions(self, index: int) -> None:
        """Evidence row `index` must have the claim's value for every stated dimension."""
        row = self.expected_evidence[index]
        for dimension in DIMENSIONS:
            stated = self._stated(dimension)
            if stated is not None and getattr(row, dimension) != stated:
                raise ValueError(
                    f"expected_evidence.{index}.{dimension} disagrees with the claim's "
                    f"stated {dimension}"
                )

    def _check_rule(self, rule: MisleadingRule) -> None:
        """Consistency between the expected misleading rule and the claim (ADR 0012)."""
        if rule in DISABLED_RULES_V1:
            raise ValueError(f"expected_misleading_rule {rule.value} is disabled in v1 (ADR 0016)")
        if rule is MisleadingRule.M1_DESIGN_CHANGE and self.expected_fields.baseline_period is None:
            raise ValueError("M1_design_change needs expected_fields.baseline_period")
        dimension = DIMENSION_OF_RULE.get(rule)
        if dimension is None:
            return
        stated = self._stated(dimension)
        if stated is None and rule in STATED_ONLY_RULES:
            raise ValueError(f"{rule.value} only fires when the claim states {dimension}")
        # ADR 0017: an unstated dimension means the headline default.
        framed = stated if stated is not None else HEADLINE_DEFAULT[dimension]
        if len(self.expected_evidence) < 2:
            raise ValueError(
                f"{rule.value} needs two evidence rows: the framing row and the matched row"
            )
        matched = getattr(self.expected_evidence[1], dimension)
        if matched == framed:
            raise ValueError(
                f"expected_evidence.1 (the matched row) must differ from the claim on {dimension}"
            )
        if stated is None and matched in SEARCHED_WHEN_UNSTATED.get(dimension, set()):
            raise ValueError(
                f"expected_evidence.1 {dimension} '{matched}' is accepted for an unstated "
                f"{dimension.replace('_', ' ')}, so the claim is SUPPORTED, not {rule.value} "
                "(ADR 0018)"
            )

    def _unstated_off_default(self, index: int) -> list[str]:
        """Unstated dimensions where evidence row `index` is not at the headline default."""
        row = self.expected_evidence[index]
        return [
            dimension
            for dimension in DIMENSIONS
            if self._stated(dimension) is None
            and getattr(row, dimension) != HEADLINE_DEFAULT[dimension]
        ]

    def _check_supported_row(self, index: int) -> None:
        """ADR 0017/0018: the matched row is at the headline default for unstated sex and
        sector; an unstated activity measure or age group may be any accepted value."""
        row = self.expected_evidence[index]
        off = [
            dimension
            for dimension in self._unstated_off_default(index)
            if getattr(row, dimension) not in SEARCHED_WHEN_UNSTATED.get(dimension, set())
        ]
        if off:
            raise ValueError(
                f"expected_evidence.{index} must be at the headline default for unstated {off}; "
                "only the activity measure and age group are searched (ADR 0017/0018)"
            )

    def _check_framing_row(self, index: int) -> None:
        """The framing row has the stated dimensions and the headline default elsewhere."""
        self._check_row_agrees_with_stated_dimensions(index)
        off = self._unstated_off_default(index)
        if off:
            raise ValueError(
                f"expected_evidence.{index} is the framing row, so unstated {off} must be at "
                "the headline default (ADR 0017)"
            )
