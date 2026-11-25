"""Match results and the breakdown gate: plain data, no I/O (P14, ADR 0027).

Kept apart from match/matcher.py (which reads the database) so the verdict engine can use
these types and the gate while staying free of I/O imports (rule 2).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from poneglyph.dimensions import BreakdownType, Indicator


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
