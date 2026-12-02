"""Two claims reported as answered "needs verification" (2026-12-02).

Poneglyph has no "needs verification" outcome (ADR 0005: SUPPORTED, CONTRADICTED,
MISLEADING_WITHOUT_CONTEXT, NOT_VERIFIABLE, plus NEEDS_CLARIFICATION and OUT_OF_SCOPE). These
tests pin what each claim gets, given the data Poneglyph stores: PLFS 2025 only (ADR 0011,
ADR 0047). Extraction is replaced by the fields a correct extraction gives, so no model or
cassette is needed; everything after it (match, rows_for, decide, explain, citations) is real.
"""

from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from poneglyph.config import Settings
from poneglyph.dimensions import ActivityMeasure, AgeGroup
from poneglyph.explain.writer import ExplanationWriter
from poneglyph.extract.claim import Claim, Comparison, Unit, clarification_from_fields
from poneglyph.llm.provider import Usage
from poneglyph.pipeline import Pipeline, evaluate_claim
from tests.test_api_check import engine  # noqa: F401 (fixture: migrated db + PLFS fixtures)

UNSTATED: dict[str, Any] = {
    "baseline_period": None,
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


class FixedExtractor:
    """Returns the extraction a correct model gives, through the same clarification rule."""

    def __init__(self, fields: dict[str, Any]) -> None:
        self._claim = clarification_from_fields(Claim(**(UNSTATED | fields)))
        self.last_usage = Usage()

    def extract(self, text: str) -> Claim:
        return self._claim


def run(engine: Engine, url: str, text: str, fields: dict[str, Any]) -> Any:  # noqa: F811
    settings = Settings(database_url=url, llm_provider="none", llm_mode="replay")
    pipeline = Pipeline(
        extractor=FixedExtractor(fields),  # type: ignore[arg-type]
        writer=ExplanationWriter(None, settings.explain_max_tokens),  # templates only
        settings=settings,
        provider="none",
        model="",
    )
    with Session(engine) as session:
        result = evaluate_claim(session, text, pipeline)
        session.rollback()
    return result


def test_unemployment_3_2_in_2023_24_is_not_verifiable(
    engine: Engine,  # noqa: F811
    migrated_db_url: str,
) -> None:
    """PLFS 2023-24 isn't stored, only 2025; the claim can't be settled, which is never "false"."""
    result = run(
        engine,
        migrated_db_url,
        "India's unemployment rate was 3.2% in 2023-24",
        {
            "metric": "unemployment rate",
            "place": "India",
            "period": "2023-24",
            "comparison": Comparison.EQUALS,
            "value": Decimal("3.2"),
            "unit": Unit.PERCENT,
            "age_group": AgeGroup.AGE_15_PLUS,
            "activity_measure": ActivityMeasure.PS_SS,
        },
    )
    assert result.metric is not None and [i.value for i in result.metric.indicators] == ["UR"]
    assert result.place is not None and result.place.geographies[0].name == "All India"
    assert (result.response.verdict, result.response.reason) == (
        "NOT_VERIFIABLE",
        "period_not_stored",
    )
    assert result.response.citations == []


def test_sex_ratio_without_a_year_asks_for_the_period(
    engine: Engine,  # noqa: F811
    migrated_db_url: str,
) -> None:
    """No period stated: CLAUDE.md rule 5 asks rather than guess (and no sex ratio is stored)."""
    result = run(
        engine,
        migrated_db_url,
        "India's sex ratio is 1,020 women per 1,000 men",
        {
            "metric": "sex ratio",
            "place": "India",
            "period": None,
            "comparison": Comparison.EQUALS,
            "value": Decimal("1020"),
            "unit": Unit.OTHER,
        },
    )
    assert (result.response.verdict, result.response.reason) == (
        "NEEDS_CLARIFICATION",
        "needs_clarification",
    )


@pytest.mark.parametrize("period", ["2019-21", "2025"])
def test_sex_ratio_with_a_year_is_not_verifiable(
    engine: Engine,  # noqa: F811
    migrated_db_url: str,
    period: str,
) -> None:
    """No sex-ratio indicator is stored (NFHS isn't ingested, ADR 0047), whatever the year."""
    result = run(
        engine,
        migrated_db_url,
        f"India's sex ratio was 1,020 women per 1,000 men in {period}",
        {
            "metric": "sex ratio",
            "place": "India",
            "period": period,
            "comparison": Comparison.EQUALS,
            "value": Decimal("1020"),
            "unit": Unit.OTHER,
        },
    )
    assert (result.response.verdict, result.response.reason) == (
        "NOT_VERIFIABLE",
        "metric_not_matched",
    )
