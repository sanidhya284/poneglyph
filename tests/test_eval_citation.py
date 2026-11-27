"""Citation correctness in the eval harness (ADR 0031, refined by ADR 0043).

For a SUPPORTED verdict the row that must match `expected_evidence[0]` is the row the claim
matched: the verdict's last row. It is the framing row F when F matched, and the accepted
alternative (e.g. CWS, age 15+) when one did; the engine cites F first, then the alternative.
CONTRADICTED is checked on F; MISLEADING on F and the neighbour, in that order.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from poneglyph.dimensions import ActivityMeasure, AgeGroup, Indicator, Sector, Sex
from poneglyph.evaluation.claim_file import ClaimFile
from poneglyph.evaluation.harness import citation_correct
from poneglyph.verdict.types import Outcome, ReasonCode, Row, Verdict
from tests.test_match_alias import KERALA, MATCHER

SOURCE_ID = 2
SOURCE = "data/raw/plfs/plfs_2025_annual_lfpr.json"
PATHS = {SOURCE_ID: SOURCE}
PERIOD = "January–December 2025"


def row(measure: ActivityMeasure, age: AgeGroup, value: str) -> Row:
    return Row(
        indicator=Indicator.LFPR,
        geography_id=KERALA.id,
        geography_name=KERALA.name,
        geography_level=KERALA.level,
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        period_label=PERIOD,
        activity_measure=measure,
        age_group=age,
        sex=Sex.PERSON,
        sector=Sector.RURAL_URBAN,
        breakdown_type=None,
        breakdown_value=None,
        value=Decimal(value),
        source_id=SOURCE_ID,
    )


# Placeholder values, not real statistics.
F = row(ActivityMeasure.PS_SS, AgeGroup.ALL_AGES, "50.0")
ALTERNATIVE = row(ActivityMeasure.CWS, AgeGroup.AGE_15_PLUS, "60.0")


def evidence(r: Row) -> dict[str, Any]:
    return {
        "source": SOURCE,
        "report_table": None,
        "report_page": None,
        "place": "Kerala",
        "period": PERIOD,
        "sex": r.sex.value,
        "sector": r.sector.value,
        "activity_measure": r.activity_measure.value,
        "age_group": r.age_group.value,
        "breakdown": None,
    }


def claim_file(verdict: str, expected_row: Row, value: str) -> ClaimFile:
    return ClaimFile.model_validate(
        {
            "id": "dev-0001",
            "text": "Placeholder claim text.",
            "expected_verdict": verdict,
            "expected_fields": {
                "metric": "labour force participation rate",
                "place": "Kerala",
                "period": "2025",
                "baseline_period": None,
                "comparison": "equals",
                "value": value,
                "unit": "percent",
                "approximate": False,
                "sex": None,
                "sector": None,
                "activity_measure": None,
                "age_group": None,
                "out_of_scope": False,
            },
            "expected_evidence": [evidence(expected_row)],
            "expected_misleading_rule": None,
            "tags": [],
            "phrasing": "human",
            "author": "test",
            "notes": None,
        }
    )


def verdict(outcome: Outcome, reason: ReasonCode, *rows: Row) -> Verdict:
    return Verdict(outcome, reason, None, rows)


def test_supported_through_an_alternative_is_scored_on_the_matched_row() -> None:
    # dev-0004: the engine cites (F, alternative); the claim file names the alternative.
    claim = claim_file("SUPPORTED", ALTERNATIVE, "60.0")
    used = verdict(Outcome.SUPPORTED, ReasonCode.MATCHED_MEASURE_SEARCH, F, ALTERNATIVE)
    assert citation_correct(claim, used, MATCHER, PATHS) is True


def test_supported_through_an_alternative_is_wrong_if_the_file_names_f() -> None:
    claim = claim_file("SUPPORTED", F, "60.0")
    used = verdict(Outcome.SUPPORTED, ReasonCode.MATCHED_MEASURE_SEARCH, F, ALTERNATIVE)
    assert citation_correct(claim, used, MATCHER, PATHS) is False


def test_supported_on_f_is_scored_on_f() -> None:
    claim = claim_file("SUPPORTED", F, "50.0")
    used = verdict(Outcome.SUPPORTED, ReasonCode.MATCHED_FRAMING, F)
    assert citation_correct(claim, used, MATCHER, PATHS) is True


def test_contradicted_is_scored_on_f() -> None:
    claim = claim_file("CONTRADICTED", F, "70.0")
    used = verdict(Outcome.CONTRADICTED, ReasonCode.NO_MATCH, F)
    assert citation_correct(claim, used, MATCHER, PATHS) is True
