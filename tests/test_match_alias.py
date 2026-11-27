"""AliasMatcher (P14, ADR 0027): exact, normalised and phrase hits, the plain-"s" plural rule,
no hit, ambiguous (kept, never collapsed), vague places, and breakdown gating."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from poneglyph.dimensions import BreakdownType, Indicator
from poneglyph.extract.claim import Claim, ClarificationReason
from poneglyph.ingest.approved_synonyms import load_approved_synonyms
from poneglyph.ingest.geographies import load_geographies
from poneglyph.ingest.indicator_aliases import load_indicator_aliases
from poneglyph.ingest.plfs import ingest_plfs
from poneglyph.ingest.plfs_files import PlfsApiFiles
from poneglyph.match.matcher import (
    AliasMatcher,
    BreakdownRef,
    GeographyRef,
    MatchStatus,
    resolve,
    series_is_candidate,
)
from poneglyph.pipeline import group_label
from tests.test_plfs_ingest import add_sources

KERALA = GeographyRef(id=2, code="plfs_api_state_code:32", name="Kerala", level="state")
BIHAR = GeographyRef(id=3, code="plfs_api_state_code:10", name="Bihar", level="state")
INDIA = GeographyRef(id=1, code="plfs_api_state_code:99", name="All India", level="national")
ANDAMAN = GeographyRef(
    id=4, code="plfs_api_state_code:35", name="Andaman & Nicobar Islands", level="ut"
)

MATCHER = AliasMatcher(
    indicator_aliases=[
        ("lfpr", Indicator.LFPR),
        ("labour force participation rate", Indicator.LFPR),
        ("wpr", Indicator.WPR),
        ("worker population ratio", Indicator.WPR),
        ("unemployment rate", Indicator.UR),
    ],
    place_aliases={
        "kerala": KERALA,
        "bihar": BIHAR,
        "all india": INDIA,
        "india": INDIA,
        "andaman and nicobar islands": ANDAMAN,
        "andaman and n island": ANDAMAN,
    },
    breakdown_labels=[
        (BreakdownType.EDUCATION, "7.graduate"),
        (BreakdownType.EDUCATION, "8.post graduate & above"),
        (BreakdownType.EDUCATION, "all"),
        (BreakdownType.SOCIAL_GROUP, "scheduled caste"),
        (BreakdownType.SOCIAL_GROUP, "others"),
        (BreakdownType.RELIGION, "Islam"),
    ],
)


# --- metric ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "indicator"),
    [
        ("unemployment rate", Indicator.UR),  # exact
        ("Unemployment  RATE", Indicator.UR),  # normalised
        ("Labour-Force Participation Rate", Indicator.LFPR),  # normalised punctuation
        ("LFPR", Indicator.LFPR),
        ("the unemployment rate among women", Indicator.UR),  # phrase inside a longer text
        ("unemployment rates", Indicator.UR),  # plural rule
    ],
)
def test_metric_hit(text: str, indicator: Indicator) -> None:
    match = MATCHER.match_metric(text)
    assert match.status is MatchStatus.HIT
    assert match.indicators == (indicator,)


@pytest.mark.parametrize("text", ["literacy rate", "unemployment", "joblessness", "ur", ""])
def test_metric_no_hit(text: str) -> None:
    """Synonyms like "unemployment" or "joblessness" wait for the user's approval (ADR 0027);
    "ur" is deliberately not an alias."""
    match = MATCHER.match_metric(text)
    assert match.status is MatchStatus.NO_MATCH and match.indicators == ()


def test_metric_ambiguous_keeps_both() -> None:
    match = MATCHER.match_metric("LFPR and WPR")
    assert match.status is MatchStatus.AMBIGUOUS
    assert set(match.indicators) == {Indicator.LFPR, Indicator.WPR}


def test_plural_rule_is_only_a_trailing_s() -> None:
    """No other stemming: "rated" or "participating" don't match."""
    assert MATCHER.match_metric("unemployment rated").status is MatchStatus.NO_MATCH
    assert MATCHER.match_metric("labour force participating rate").status is MatchStatus.NO_MATCH


# --- breakdowns ------------------------------------------------------------------------


def test_young_graduates_name_the_graduate_level() -> None:
    match = MATCHER.match_metric("unemployment rate among young graduates")
    assert match.indicators == (Indicator.UR,)
    assert match.breakdowns == (BreakdownRef(BreakdownType.EDUCATION, "7.graduate"),)


def test_longer_breakdown_label_wins_over_the_one_inside_it() -> None:
    match = MATCHER.match_metric("LFPR of post graduates and above")
    assert match.breakdowns == (BreakdownRef(BreakdownType.EDUCATION, "8.post graduate & above"),)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "unemployment rate among scheduled caste persons",
            (BreakdownType.SOCIAL_GROUP, "scheduled caste"),
        ),
        ("LFPR by education", (BreakdownType.EDUCATION, None)),  # names the type only
        ("WPR by social group", (BreakdownType.SOCIAL_GROUP, None)),
        ("LFPR for Islam", (BreakdownType.RELIGION, "Islam")),
    ],
)
def test_breakdowns_named(text: str, expected: tuple[BreakdownType, str | None]) -> None:
    assert MATCHER.match_metric(text).breakdowns == (BreakdownRef(*expected),)


@pytest.mark.parametrize("text", ["unemployment rate", "LFPR for all", "WPR of others"])
def test_no_breakdown_named(text: str) -> None:
    """ "all" and "others" are too generic to name a breakdown."""
    assert MATCHER.match_metric(text).breakdowns == ()


@pytest.mark.parametrize(
    ("series_type", "series_value", "named", "candidate"),
    [
        (None, None, (), True),  # a series without a breakdown is always a candidate
        (BreakdownType.EDUCATION, "7.graduate", (), False),  # not named: excluded
        (BreakdownType.EDUCATION, "7.graduate", ((BreakdownType.EDUCATION, "7.graduate"),), True),
        (BreakdownType.EDUCATION, "all", ((BreakdownType.EDUCATION, "7.graduate"),), False),
        (BreakdownType.EDUCATION, "all", ((BreakdownType.EDUCATION, None),), True),  # type named
        (BreakdownType.RELIGION, "Islam", ((BreakdownType.EDUCATION, None),), False),
    ],
)
def test_series_is_candidate(
    series_type: BreakdownType | None,
    series_value: str | None,
    named: tuple[tuple[BreakdownType, str | None], ...],
    candidate: bool,
) -> None:
    refs = [BreakdownRef(t, v) for t, v in named]
    assert series_is_candidate(series_type, series_value, refs) is candidate


# --- place -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "geography"),
    [
        ("Kerala", KERALA),  # exact
        ("KERALA ", KERALA),  # normalised
        ("India", INDIA),
        ("all-India", INDIA),
        ("Andaman & N. Island", ANDAMAN),
        ("rural India", INDIA),  # phrase inside a longer text
        ("Kerala's", KERALA),
    ],
)
def test_place_hit(text: str, geography: GeographyRef) -> None:
    match = MATCHER.match_place(text)
    assert match.status is MatchStatus.HIT and match.geographies == (geography,)


@pytest.mark.parametrize("text", ["Mumbai", "Pune district", "Atlantis"])
def test_named_place_without_alias_is_no_match(text: str) -> None:
    """A real but unstored place is "stored sources can't settle it" later, not a question."""
    assert MATCHER.match_place(text).status is MatchStatus.NO_MATCH


@pytest.mark.parametrize(
    "text",
    [
        "there",
        "here",
        "this state",
        "the region",
        "our area",
        "the country",
        "somewhere",
        "everywhere",
        "North India",
        "the north east",
        "southern states",
    ],
)
def test_vague_place(text: str) -> None:
    assert MATCHER.match_place(text).status is MatchStatus.VAGUE


def test_two_places_are_kept_never_collapsed() -> None:
    """Two geographies may be a comparison claim ("higher in Kerala than in Bihar"):
    the matcher keeps both; the verdict engine (P16) decides from `comparison`."""
    match = MATCHER.match_place("Kerala and Bihar")
    assert match.status is MatchStatus.AMBIGUOUS
    assert set(match.geographies) == {KERALA, BIHAR}


# --- claim-level resolution ------------------------------------------------------------


def claim(place: str | None, metric: str | None = "unemployment rate") -> Claim:
    return Claim(
        metric=metric,
        place=place,
        period="2025",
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
        needs_clarification=place is None,
        clarification_reason=ClarificationReason.MISSING_PLACE if place is None else None,
    )


def test_vague_place_needs_clarification_and_keeps_the_text() -> None:
    resolution = resolve(claim("there"), MATCHER)
    assert resolution.claim.needs_clarification
    assert resolution.claim.clarification_reason is ClarificationReason.MISSING_PLACE
    assert resolution.claim.place == "there"  # nothing is changed or filled in
    assert resolution.place is not None and resolution.place.status is MatchStatus.VAGUE


def test_resolved_claim_carries_both_matches() -> None:
    resolution = resolve(claim("Kerala"), MATCHER)
    assert not resolution.claim.needs_clarification
    assert resolution.metric is not None and resolution.metric.indicators == (Indicator.UR,)
    assert resolution.place is not None and resolution.place.geographies == (KERALA,)


def with_group(c: Claim, group: str, metric: str | None = None) -> Claim:
    changes: dict[str, object] = {"group": group}
    if metric is not None:
        changes["metric"] = metric
    return Claim.model_validate(c.model_dump() | changes)


def test_group_field_names_the_breakdown() -> None:
    """dev-0008: "LFPR among Scheduled Tribes" extracts the group into `group`, not `metric`;
    the breakdown must still be found (ADR 0041)."""
    resolution = resolve(with_group(claim("Kerala"), "scheduled castes"), MATCHER)
    assert resolution.metric is not None
    assert resolution.metric.indicators == (Indicator.UR,)
    assert resolution.metric.breakdowns == (
        BreakdownRef(BreakdownType.SOCIAL_GROUP, "scheduled caste"),
    )


def test_the_indicator_comes_only_from_the_metric() -> None:
    group = with_group(claim("Kerala"), "labour force participation of graduates")
    resolution = resolve(group, MATCHER)
    assert resolution.metric is not None and resolution.metric.indicators == (Indicator.UR,)
    assert resolution.metric.breakdowns == (BreakdownRef(BreakdownType.EDUCATION, "7.graduate"),)


def test_a_group_named_in_both_fields_counts_once() -> None:
    both = with_group(
        claim("Kerala"), "scheduled caste", metric="unemployment rate among scheduled caste persons"
    )
    resolution = resolve(both, MATCHER)
    assert resolution.metric is not None
    assert resolution.metric.breakdowns == (
        BreakdownRef(BreakdownType.SOCIAL_GROUP, "scheduled caste"),
    )


def test_no_group_means_no_breakdown() -> None:
    resolution = resolve(claim("Kerala"), MATCHER)
    assert resolution.metric is not None and resolution.metric.breakdowns == ()


def test_claim_already_needing_clarification_is_not_matched() -> None:
    resolution = resolve(claim(None), MATCHER)
    assert resolution.metric is None and resolution.place is None


# --- from the database -----------------------------------------------------------------


@pytest.fixture
def loaded_engine(migrated_db_url: str, plfs_fixture_files: PlfsApiFiles) -> Iterator[Engine]:
    engine = create_engine(migrated_db_url)
    with Session(engine) as session, session.begin():
        load_geographies(session, plfs_fixture_files)
        load_indicator_aliases(session)
        sources = add_sources(session)
        ingest_plfs(session, plfs_fixture_files, sources)
        load_approved_synonyms(session)
    yield engine
    engine.dispose()


def test_from_session_uses_the_tables(loaded_engine: Engine) -> None:
    with Session(loaded_engine) as session:
        matcher = AliasMatcher.from_session(session)
    assert matcher.match_place("India").geographies[0].name == "All India"
    assert matcher.match_metric("worker population ratio").indicators == (Indicator.WPR,)
    assert matcher.match_metric("unemployment rate among graduates").breakdowns == (
        BreakdownRef(BreakdownType.EDUCATION, "7.graduate"),
    )
    synonym = matcher.match_metric("joblessness among Muslims")
    assert synonym.indicators == (Indicator.UR,)
    assert synonym.breakdowns == (BreakdownRef(BreakdownType.RELIGION, "Islam"),)


# --- user-approved synonyms (P14b, ADR 0028) --------------------------------------------

WITH_SYNONYMS = AliasMatcher(
    indicator_aliases=[
        ("unemployment rate", Indicator.UR),
        ("unemployment", Indicator.UR),
        ("jobless rate", Indicator.UR),
        ("labour force participation rate", Indicator.LFPR),
        ("participation rate", Indicator.LFPR),
        ("work participation rate", Indicator.WPR),
    ],
    place_aliases={"kerala": KERALA},
    breakdown_labels=[
        (BreakdownType.RELIGION, "Islam"),
        (BreakdownType.SOCIAL_GROUP, "scheduled caste"),
        (BreakdownType.SOCIAL_GROUP, "other backward class"),
    ],
    breakdown_aliases=[
        ("muslim", BreakdownRef(BreakdownType.RELIGION, "Islam")),
        ("sc", BreakdownRef(BreakdownType.SOCIAL_GROUP, "scheduled caste")),
        ("obc", BreakdownRef(BreakdownType.SOCIAL_GROUP, "other backward class")),
        (
            "other backward classes",
            BreakdownRef(BreakdownType.SOCIAL_GROUP, "other backward class"),
        ),
    ],
)


@pytest.mark.parametrize(
    ("text", "indicator"),
    [
        ("jobless rate", Indicator.UR),
        ("unemployment", Indicator.UR),
        ("the unemployment rate", Indicator.UR),  # "unemployment" inside it is not separate
        ("work participation rate", Indicator.WPR),  # not LFPR via "participation rate"
        ("participation rate", Indicator.LFPR),
    ],
)
def test_indicator_synonyms(text: str, indicator: Indicator) -> None:
    match = WITH_SYNONYMS.match_metric(text)
    assert match.status is MatchStatus.HIT and match.indicators == (indicator,)


@pytest.mark.parametrize(
    ("text", "breakdown"),
    [
        ("unemployment among Muslims", BreakdownRef(BreakdownType.RELIGION, "Islam")),
        (
            "unemployment among SC women",
            BreakdownRef(BreakdownType.SOCIAL_GROUP, "scheduled caste"),
        ),
        (
            "jobless rate for OBC youth",
            BreakdownRef(BreakdownType.SOCIAL_GROUP, "other backward class"),
        ),
        (
            "unemployment among other backward classes",
            BreakdownRef(BreakdownType.SOCIAL_GROUP, "other backward class"),
        ),
    ],
)
def test_breakdown_synonyms(text: str, breakdown: BreakdownRef) -> None:
    assert WITH_SYNONYMS.match_metric(text).breakdowns == (breakdown,)


def test_a_label_and_its_synonym_name_one_breakdown() -> None:
    match = WITH_SYNONYMS.match_metric("unemployment among Muslims (Islam)")
    assert match.breakdowns == (BreakdownRef(BreakdownType.RELIGION, "Islam"),)


def test_understood_as_group_is_the_stored_label_not_the_claims_words() -> None:
    resolution = resolve(with_group(claim("Kerala"), "Scheduled Castes!!"), MATCHER)
    assert group_label(resolution.metric) == "social group: scheduled caste"
    assert group_label(resolve(claim("Kerala"), MATCHER).metric) is None
    assert group_label(None) is None
