"""The probe schema sent to models: numeric fields are number-only (no string alternative)."""

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from poneglyph.llm.probe import ProbeClaim

NUMERIC_FIELDS = ["value"]


def allowed_types(field_schema: dict[str, Any]) -> set[str]:
    if "anyOf" in field_schema:
        return {option["type"] for option in field_schema["anyOf"]}
    return {field_schema["type"]}


@pytest.mark.parametrize("field", NUMERIC_FIELDS)
def test_numeric_fields_have_no_string_alternative(field: str) -> None:
    schema = ProbeClaim.model_json_schema()
    assert allowed_types(schema["properties"][field]) == {"number", "null"}


def test_value_still_validates_as_an_exact_decimal() -> None:
    claim = ProbeClaim.model_validate_json(
        '{"metric": "m", "place": null, "period": null, "value": 7.1, "unit": null}'
    )
    assert claim.value == Decimal("7.1")


def test_a_number_with_its_unit_attached_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ProbeClaim.model_validate(
            {"metric": "m", "place": None, "period": None, "value": "7 percent", "unit": None}
        )
