"""The Claim schema (ADR 0025): strict numbers, no verdict field, never-defaulted fields."""

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from poneglyph.extract.claim import (
    Claim,
    ClarificationReason,
    clarification_from_fields,
    enforce_required_fields,
    unextracted,
)

NUMERIC_JSON_TYPES = {"number", "integer"}


def full_claim(**changes: Any) -> dict[str, Any]:
    """A complete extraction. Values are placeholders, not real statistics."""
    claim: dict[str, Any] = {
        "metric": "placeholder metric",
        "place": "Placeholder State",
        "period": "placeholder period",
        "baseline_period": None,
        "comparison": "equals",
        "value": 1.5,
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
    claim.update(changes)
    return claim


def field_types(field_schema: dict[str, Any]) -> set[str]:
    """Every JSON type a field's schema allows (following anyOf; enums count as strings)."""
    if "anyOf" in field_schema:
        return set().union(*(field_types(option) for option in field_schema["anyOf"]))
    if "$ref" in field_schema:
        return {"string"}  # every $ref in this schema is a StrEnum
    return {field_schema["type"]}


def test_no_numeric_field_allows_a_string() -> None:
    schema = Claim.model_json_schema()
    numeric = {
        name: types
        for name, prop in schema["properties"].items()
        if (types := field_types(prop)) & NUMERIC_JSON_TYPES
    }
    assert numeric, "the schema should have at least one numeric field (value)"
    for name, types in numeric.items():
        assert "string" not in types, f"{name} allows a string: {types}"
    assert field_types(schema["properties"]["value"]) == {"number", "null"}


def test_schema_has_no_verdict_and_forbids_extra_keys() -> None:
    schema = Claim.model_json_schema()
    assert not any("verdict" in name for name in schema["properties"])
    assert schema.get("additionalProperties") is False
    with pytest.raises(ValidationError):
        Claim.model_validate(full_claim(verdict="SUPPORTED"))


def test_value_is_an_exact_decimal_and_rejects_text() -> None:
    assert Claim.model_validate(full_claim(value=7.1)).value == Decimal("7.1")
    with pytest.raises(ValidationError):
        Claim.model_validate(full_claim(value="7 percent"))


@pytest.mark.parametrize("field", ["approximate", "out_of_scope", "needs_clarification"])
def test_bools_are_required_never_defaulted(field: str) -> None:
    claim = full_claim()
    del claim[field]
    with pytest.raises(ValidationError):
        Claim.model_validate(claim)


@pytest.mark.parametrize(
    "changes",
    [
        {"comparison": None},  # a value needs a comparison
        {"needs_clarification": True},  # needs a reason
        {"clarification_reason": "missing_place"},  # a reason needs the flag
        {"unit": "%"},  # not in the enum
    ],
)
def test_inconsistent_claims_are_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Claim.model_validate(full_claim(**changes))


@pytest.mark.parametrize(
    ("missing", "reason"),
    [
        ("metric", ClarificationReason.MISSING_METRIC),
        ("place", ClarificationReason.MISSING_PLACE),
        ("period", ClarificationReason.MISSING_PERIOD),
    ],
)
def test_missing_required_field_needs_clarification_and_nothing_is_filled(
    missing: str, reason: ClarificationReason
) -> None:
    claim = Claim.model_validate(full_claim(**{missing: None}))
    checked = enforce_required_fields(claim)
    assert checked.needs_clarification and checked.clarification_reason is reason
    assert getattr(checked, missing) is None  # not defaulted
    assert checked.model_dump(exclude={"needs_clarification", "clarification_reason"}) == (
        claim.model_dump(exclude={"needs_clarification", "clarification_reason"})
    )


def test_out_of_scope_claim_is_not_turned_into_a_question() -> None:
    claim = Claim.model_validate(full_claim(metric=None, value=None, out_of_scope=True))
    assert enforce_required_fields(claim) == claim


def test_unextracted_claim_has_every_field_null() -> None:
    claim = unextracted(ClarificationReason.TOO_LONG)
    assert claim.needs_clarification and claim.clarification_reason is ClarificationReason.TOO_LONG
    nullable = claim.model_dump(
        exclude={"approximate", "out_of_scope", "needs_clarification", "clarification_reason"}
    )
    assert set(nullable.values()) == {None}


# --- ADR 0042: the code decides needs_clarification from the fields ------------------------


def test_a_models_flag_with_every_required_field_present_is_ignored() -> None:
    # dev-0020: the model said missing_metric but filled in metric, place and period.
    flagged = Claim.model_validate(
        full_claim(
            metric="child stunting rates",
            value=None,
            comparison="highest",
            unit=None,
            needs_clarification=True,
            clarification_reason="missing_metric",
        )
    )
    decided = clarification_from_fields(flagged)
    assert not decided.needs_clarification and decided.clarification_reason is None
    assert decided.metric == "child stunting rates"  # nothing else is changed


def test_the_reason_comes_from_the_first_missing_field_not_the_model() -> None:
    flagged = Claim.model_validate(
        full_claim(period=None, needs_clarification=True, clarification_reason="missing_place")
    )
    decided = clarification_from_fields(flagged)
    assert decided.needs_clarification
    assert decided.clarification_reason is ClarificationReason.MISSING_PERIOD


def test_a_missing_field_needs_clarification_even_when_the_model_did_not_say_so() -> None:
    claim = Claim.model_validate(full_claim(place=None))
    decided = clarification_from_fields(claim)
    assert decided.clarification_reason is ClarificationReason.MISSING_PLACE


def test_out_of_scope_is_never_a_question() -> None:
    flagged = Claim.model_validate(
        full_claim(
            metric=None,
            value=None,
            out_of_scope=True,
            needs_clarification=True,
            clarification_reason="missing_metric",
        )
    )
    decided = clarification_from_fields(flagged)
    assert decided.out_of_scope and not decided.needs_clarification
