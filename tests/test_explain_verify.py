"""Evidence numbers and verify_numbers (P17, rule 3, ADR 0004)."""

from datetime import date
from decimal import Decimal

from poneglyph.dimensions import ActivityMeasure, AgeGroup, Indicator, Sector, Sex
from poneglyph.explain.evidence import build_evidence
from poneglyph.explain.verify import verify_numbers
from poneglyph.verdict.types import Outcome, ReasonCode, Row, Verdict


def row(value: str, age: AgeGroup = AgeGroup.ALL_AGES) -> Row:
    return Row(
        indicator=Indicator.UR,
        geography_id=1,
        geography_name="Placeholder State",
        geography_level="state",
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        period_label="January–December 2025",
        activity_measure=ActivityMeasure.PS_SS,
        age_group=age,
        sex=Sex.PERSON,
        sector=Sector.RURAL_URBAN,
        breakdown_type=None,
        breakdown_value=None,
        value=Decimal(value),
        report_table="18.0",
        report_page=155,
    )


VERDICT = Verdict(
    Outcome.MISLEADING_WITHOUT_CONTEXT,
    ReasonCode.RULE_FIRED,
    rows_used=(row("10.0"), row("25.0", AgeGroup.AGE_15_29)),
)
EVIDENCE = build_evidence(Decimal("25"), VERDICT)


def test_row_values_definitions_and_locators_are_evidence() -> None:
    text = (
        "The claim's 25% matches the 15-29 figure of 25.0 for January–December 2025, "
        "not the all-ages 10.0 (Table 18.0, page 155)."
    )
    assert verify_numbers(text, EVIDENCE).ok


def test_derived_values_are_added_by_code() -> None:
    # |25 - 10.0| = 15 and |25.0 - 10.0| = 15: the gap between the two rows.
    assert verify_numbers("The claim is 15 points above the headline figure.", EVIDENCE).ok


def test_formatting_differences_are_allowed() -> None:
    assert verify_numbers("The rate was 10 percent, against 25.00 for youth.", EVIDENCE).ok


def test_an_unlisted_number_fails_and_is_reported() -> None:
    result = verify_numbers("The rate was 10.0, up from 8.3.", EVIDENCE)
    assert not result.ok and result.unknown == (Decimal("8.3"),)


def test_text_without_numbers_passes() -> None:
    assert verify_numbers("The claim matches the published figure.", EVIDENCE).ok


def test_labels_name_each_number() -> None:
    labels = {n.label for n in EVIDENCE.numbers}
    assert "the claimed value" in labels
    assert any(label.startswith("Placeholder State") for label in labels)
