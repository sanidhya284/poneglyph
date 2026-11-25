"""Rules baseline extractor (P13): regex, keywords and the geography alias lookup only.
Texts here are synthetic; their numbers are invented."""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from poneglyph.evaluation.field_accuracy import FIELDS, load_examples, score
from poneglyph.extract.claim import ClarificationReason, Comparison, Unit
from poneglyph.extract.rules_extractor import RulesExtractor
from poneglyph.ingest.geographies import load_geographies
from poneglyph.ingest.plfs_files import PlfsApiFiles
from poneglyph.match.geography import load_place_aliases
from tests.conftest import REPO_ROOT

# A small alias table in the shape load_place_aliases returns: normalised alias -> name.
ALIASES = {
    "kerala": "Kerala",
    "all india": "All India",
    "andaman and nicobar islands": "Andaman & Nicobar Islands",
    "jammu and kashmir": "Jammu & Kashmir",
}
RULES = RulesExtractor(ALIASES)


def test_level_claim() -> None:
    claim = RULES.extract("Synthetic: the unemployment rate in Kerala was about 7 percent in 2025.")
    assert claim.metric == "unemployment rate"
    assert claim.place == "Kerala"
    assert claim.period == "2025"
    assert (claim.value, claim.unit, claim.comparison) == (
        Decimal("7"),
        Unit.PERCENT,
        Comparison.EQUALS,
    )
    assert claim.approximate is True
    assert not claim.needs_clarification and not claim.out_of_scope


def test_place_keeps_the_claims_own_spelling() -> None:
    claim = RULES.extract("Synthetic: LFPR in Andaman & Nicobar Islands was 50% in 2025.")
    assert claim.place == "Andaman & Nicobar Islands"
    assert claim.metric == "LFPR"


def test_longest_alias_wins() -> None:
    claim = RULES.extract("Synthetic: the jobless rate in all India was 3.2% in 2025.")
    assert claim.place == "all India"


def test_change_claim_with_dimensions() -> None:
    claim = RULES.extract(
        "Synthetic: female labour force participation in rural Kerala rose to 35 percent in "
        "2025 from 2023-24, by current weekly status."
    )
    assert claim.comparison is Comparison.INCREASED
    assert (claim.period, claim.baseline_period) == ("2025", "2023-24")
    assert (claim.sex, claim.sector, claim.activity_measure) == ("female", "rural", "cws")
    assert claim.approximate is False


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("rose by 2 percentage points", "2", Unit.PERCENTAGE_POINTS),
        ("rose by 2.5 points", "2.5", Unit.PERCENTAGE_POINTS),
        ("was 7 per cent", "7", Unit.PERCENT),
        ("reached 3 crore people", "3", Unit.COUNT),
        ("was 12 lakh", "12", Unit.COUNT),
    ],
)
def test_value_and_unit(text: str, value: str, unit: Unit) -> None:
    claim = RULES.extract(f"Synthetic: unemployment in Kerala {text} in 2025.")
    assert (claim.value, claim.unit) == (Decimal(value), unit)


@pytest.mark.parametrize(
    ("text", "field", "expected"),
    [
        ("among women", "sex", "female"),
        ("among men", "sex", "male"),
        ("in urban areas", "sector", "urban"),
        ("in rural and urban areas", "sector", "rural_urban"),
        ("by usual status", "activity_measure", "ps_ss"),
        ("by usual principal status", "activity_measure", "ps"),
        ("for youth", "age_group", "15-29"),
        ("for ages 15-59", "age_group", "15-59"),
        ("for persons aged 15 years and above", "age_group", "15_plus"),
    ],
)
def test_dimension_keywords(text: str, field: str, expected: str) -> None:
    claim = RULES.extract(f"Synthetic: the unemployment rate in Kerala {text} was 7% in 2025.")
    assert getattr(claim, field) == expected


def test_unstated_dimensions_stay_null() -> None:
    claim = RULES.extract("Synthetic: the unemployment rate in Kerala was 7% in 2025.")
    assert (claim.sex, claim.sector, claim.activity_measure, claim.age_group) == (
        None,
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("Synthetic: it went up a lot there last year.", ClarificationReason.MISSING_METRIC),
        ("Synthetic: the unemployment rate was 7% in 2025.", ClarificationReason.MISSING_PLACE),
        ("Synthetic: the unemployment rate in Kerala is 7%.", ClarificationReason.MISSING_PERIOD),
        # "India" is not an alias in the table (only "all india"): no place, no guess.
        (
            "Synthetic: the unemployment rate in India was 3% in 2025.",
            ClarificationReason.MISSING_PLACE,
        ),
    ],
)
def test_missing_fields_need_clarification_and_are_not_filled(
    text: str, reason: ClarificationReason
) -> None:
    claim = RULES.extract(text)
    assert claim.clarification_reason is reason


def test_over_long_text_needs_clarification() -> None:
    claim = RulesExtractor(ALIASES, max_chars=20).extract("x" * 21)
    assert claim.clarification_reason is ClarificationReason.TOO_LONG


def test_scores_on_the_synthetic_examples() -> None:
    examples = load_examples(REPO_ROOT / "eval/claims/synthetic")
    scores = score(RULES, examples)
    assert scores.examples == 3 and set(scores.correct) == set(FIELDS)


@pytest.fixture
def geo_engine(migrated_db_url: str, plfs_fixture_files: PlfsApiFiles) -> Iterator[Engine]:
    engine = create_engine(migrated_db_url)
    with Session(engine) as session, session.begin():
        load_geographies(session, plfs_fixture_files)
    yield engine
    engine.dispose()


def test_load_place_aliases_from_the_table(geo_engine: Engine) -> None:
    with Session(geo_engine) as session:
        aliases = load_place_aliases(session)
    assert aliases["kerala"] == "Kerala"
    assert aliases["all india"] == "All India"
    assert all(alias == alias.casefold().strip() for alias in aliases)


@pytest.mark.parametrize(
    ("text", "comparison"),
    [
        ("Synthetic: unemployment in Kerala doubled in 2025.", Comparison.RATIO),
        ("Synthetic: unemployment in Kerala is twice the 2025 level.", Comparison.RATIO),
        ("Synthetic: LFPR in Kerala is 3 times lower in 2025.", Comparison.RATIO),
        ("Synthetic: unemployment in Kerala was 4 points higher in 2025.", Comparison.DIFFERENCE),
        (
            "Synthetic: unemployment in Kerala was 2.5 percentage points lower in 2025.",
            Comparison.DIFFERENCE,
        ),
    ],
)
def test_ratio_and_difference_are_not_forced_into_above_below(
    text: str, comparison: Comparison
) -> None:
    assert RULES.extract(text).comparison is comparison
