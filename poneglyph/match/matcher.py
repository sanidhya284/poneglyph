"""The matcher interface and the alias matcher (P14, ADR 0027).

A matcher maps a claim's metric and place text to things in the stored data:
- `match_metric(text)`: the indicators named (LFPR, WPR, UR) and any breakdown named
  (an education level, social group or religion, or just the breakdown type);
- `match_place(text)`: the geographies named.

AliasMatcher rules:
- Text is normalised exactly like the alias tables (match/normalise.py), then aliases are
  found as whole-word phrases. A phrase inside a longer one is dropped ("graduate" inside
  "post graduate and above"), so the longest wins.
- Plural rule: a text word ending in "s" also matches an alias word without that "s"
  ("graduates" → "graduate", "rates" → "rate"). No other stemming.
- Several distinct indicators or geographies are kept, never collapsed: status AMBIGUOUS.
  Two places with a comparison ("higher in Kerala than in Bihar") is a comparison claim, not
  a mistake; the verdict engine (P16) decides that from the claim's `comparison`.
- A vague place ("there", "the region", "North India") is VAGUE: the claim needs
  clarification. A specific place with no alias ("Mumbai") is NO_MATCH: the stored sources
  can't settle it (NOT_VERIFIABLE, decided in P16).
- Breakdown terms come from the stored series' breakdown labels (numbering such as "7." is
  dropped), plus the type names "education", "religion" and "social group", plus the
  user-approved synonyms in `breakdown_aliases` (ADR 0028, e.g. "muslim" → Islam). "all" and
  "others" are too generic to name a breakdown.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from poneglyph.db.models import (
    BreakdownAlias,
    Geography,
    GeographyAlias,
    IndicatorAlias,
    Series,
)
from poneglyph.dimensions import BreakdownType, Indicator
from poneglyph.extract.claim import Claim, ClarificationReason, needing_clarification
from poneglyph.match.normalise import normalise_name


class MatchStatus(StrEnum):
    HIT = "hit"
    AMBIGUOUS = "ambiguous"
    NO_MATCH = "no_match"
    VAGUE = "vague"  # places only


@dataclass(frozen=True)
class GeographyRef:
    id: int
    code: str
    name: str
    level: str


@dataclass(frozen=True)
class BreakdownRef:
    """A breakdown the claim names. `value` is the stored label, or None when the claim names
    only the type ("by education")."""

    type: BreakdownType
    value: str | None


@dataclass(frozen=True)
class MetricMatch:
    status: MatchStatus
    indicators: tuple[Indicator, ...]
    breakdowns: tuple[BreakdownRef, ...]


@dataclass(frozen=True)
class PlaceMatch:
    status: MatchStatus
    geographies: tuple[GeographyRef, ...]


class Matcher(Protocol):
    def match_metric(self, text: str) -> MetricMatch: ...

    def match_place(self, text: str) -> PlaceMatch: ...


# Breakdown labels too generic to count as naming a breakdown.
GENERIC_BREAKDOWN_LABELS = frozenset({"all", "others"})
BREAKDOWN_TYPE_TERMS = {
    "education": BreakdownType.EDUCATION,
    "religion": BreakdownType.RELIGION,
    "social group": BreakdownType.SOCIAL_GROUP,
}
_NUMBERING = re.compile(r"^\d+\.\s*")

# Vague places: a fixed, documented list (ADR 0027). Matched against the whole normalised text.
_VAGUE_WORDS = frozenset({"there", "here", "somewhere", "everywhere"})
_VAGUE_NOUN = re.compile(
    r"^(?:the |this |that |my |our |your |their )?"
    r"(?:place|state|states|region|regions|area|areas|city|town|country|district|part)$"
)
_VAGUE_COMPASS = re.compile(
    r"^(?:the )?(?:north|south|east|west|central|northeast|north east|northwest|north west|"
    r"southeast|south east|southwest|south west|northern|southern|eastern|western|central)"
    r"(?: india| region| part of india| states| part)?$"
)


def _tokens(text: str) -> list[str]:
    try:
        return normalise_name(text).split()
    except ValueError:  # nothing but punctuation
        return []


def _word_matches(text_word: str, alias_word: str) -> bool:
    """Equal, or the text word is the alias word plus a plain trailing "s"."""
    return text_word == alias_word or (text_word.endswith("s") and text_word[:-1] == alias_word)


def _find_phrases[T](words: list[str], phrases: Iterable[tuple[list[str], T]]) -> list[T]:
    """Targets of every phrase found as consecutive whole words; a match lying inside a
    longer match is dropped. Results keep first-seen order and are de-duplicated."""
    spans: list[tuple[int, int, T]] = []
    for phrase, target in phrases:
        size = len(phrase)
        for start in range(len(words) - size + 1):
            if all(_word_matches(words[start + k], phrase[k]) for k in range(size)):
                spans.append((start, start + size, target))
    kept = [
        (start, end, target)
        for start, end, target in spans
        if not any(
            o_start <= start and end <= o_end and (o_end - o_start) > (end - start)
            for o_start, o_end, _ in spans
        )
    ]
    found: list[T] = []
    for _, _, target in sorted(kept, key=lambda span: span[0]):
        if target not in found:
            found.append(target)
    return found


def is_vague_place(text: str) -> bool:
    normal = " ".join(_tokens(text))
    return (
        normal in _VAGUE_WORDS
        or _VAGUE_NOUN.fullmatch(normal) is not None
        or _VAGUE_COMPASS.fullmatch(normal) is not None
    )


def _status(count: int) -> MatchStatus:
    if count == 0:
        return MatchStatus.NO_MATCH
    return MatchStatus.HIT if count == 1 else MatchStatus.AMBIGUOUS


class AliasMatcher:
    """Exact, normalised and whole-word-phrase alias matching. Pure once constructed."""

    def __init__(
        self,
        indicator_aliases: Iterable[tuple[str, Indicator]],
        place_aliases: Mapping[str, GeographyRef],
        breakdown_labels: Iterable[tuple[BreakdownType, str]],
        breakdown_aliases: Iterable[tuple[str, BreakdownRef]] = (),
    ) -> None:
        self._indicator_phrases = [(alias.split(), ind) for alias, ind in indicator_aliases]
        self._place_aliases = dict(place_aliases)
        self._place_phrases = [(alias.split(), geo) for alias, geo in place_aliases.items()]
        breakdown_phrases: list[tuple[list[str], BreakdownRef]] = []
        for breakdown_type, label in breakdown_labels:
            term = _NUMBERING.sub("", label)
            if term.casefold() in GENERIC_BREAKDOWN_LABELS:
                continue
            breakdown_phrases.append((_tokens(term), BreakdownRef(breakdown_type, label)))
        for term, breakdown_type in BREAKDOWN_TYPE_TERMS.items():
            breakdown_phrases.append((term.split(), BreakdownRef(breakdown_type, None)))
        # User-approved synonyms for stored labels (ADR 0028), e.g. "muslim" → Islam.
        for alias, ref in breakdown_aliases:
            breakdown_phrases.append((alias.split(), ref))
        self._breakdown_phrases = breakdown_phrases

    @classmethod
    def from_session(cls, session: Session) -> "AliasMatcher":
        """Aliases and breakdown labels as stored in the database."""
        indicators = [
            (alias, Indicator(indicator))
            for alias, indicator in session.execute(
                select(IndicatorAlias.alias, IndicatorAlias.indicator)
            )
        ]
        places = {
            alias: GeographyRef(geo_id, code, name, level)
            for alias, geo_id, code, name, level in session.execute(
                select(
                    GeographyAlias.alias,
                    Geography.id,
                    Geography.code,
                    Geography.name,
                    Geography.level,
                ).join(Geography, GeographyAlias.geography_id == Geography.id)
            )
        }
        breakdowns = [
            (BreakdownType(breakdown_type), value)
            for breakdown_type, value in session.execute(
                select(Series.breakdown_type, Series.breakdown_value)
                .where(Series.breakdown_type.is_not(None))
                .distinct()
            )
            if breakdown_type is not None and value is not None
        ]
        breakdown_aliases = [
            (alias, BreakdownRef(BreakdownType(breakdown_type), value))
            for alias, breakdown_type, value in session.execute(
                select(
                    BreakdownAlias.alias,
                    BreakdownAlias.breakdown_type,
                    BreakdownAlias.breakdown_value,
                )
            )
        ]
        return cls(indicators, places, breakdowns, breakdown_aliases)

    def match_metric(self, text: str) -> MetricMatch:
        words = _tokens(text)
        indicators = _find_phrases(words, self._indicator_phrases)
        breakdowns = _find_phrases(words, self._breakdown_phrases)
        return MetricMatch(_status(len(indicators)), tuple(indicators), tuple(breakdowns))

    def match_place(self, text: str) -> PlaceMatch:
        if is_vague_place(text):
            return PlaceMatch(MatchStatus.VAGUE, ())
        words = _tokens(text)
        exact = self._place_aliases.get(" ".join(words))
        if exact is not None:
            return PlaceMatch(MatchStatus.HIT, (exact,))
        geographies = _find_phrases(words, self._place_phrases)
        return PlaceMatch(_status(len(geographies)), tuple(geographies))


def series_is_candidate(
    breakdown_type: BreakdownType | str | None,
    breakdown_value: str | None,
    named: Sequence[BreakdownRef],
) -> bool:
    """Breakdown gating (devlog P10 follow-up): a series without a breakdown is always a
    candidate; a breakdown series only if the claim names its type, or its exact value."""
    if breakdown_type is None:
        return True
    return any(
        ref.type == breakdown_type and (ref.value is None or ref.value == breakdown_value)
        for ref in named
    )


@dataclass(frozen=True)
class Resolution:
    """A claim with its matches. A vague place makes the claim need clarification; the claim's
    own fields are never changed or filled in."""

    claim: Claim
    metric: MetricMatch | None
    place: PlaceMatch | None


def resolve(claim: Claim, matcher: Matcher) -> Resolution:
    if claim.needs_clarification or claim.out_of_scope:
        return Resolution(claim, None, None)
    assert claim.metric is not None and claim.place is not None  # enforced by the extractor
    metric = matcher.match_metric(claim.metric)
    place = matcher.match_place(claim.place)
    if place.status is MatchStatus.VAGUE:
        claim = needing_clarification(claim, ClarificationReason.MISSING_PLACE)
    return Resolution(claim, metric, place)
