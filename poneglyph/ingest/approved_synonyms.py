"""User-approved synonyms for indicators and breakdown labels (P14b, ADR 0028).

These come from general domain knowledge, proposed in ADR 0027 and approved by the user on
2026-11-25. They are NOT taken from eval-claim wording. Stored with added_by "user_approved".

Rejected in that review (not one-to-one, contested or a definition mismatch): "employment
rate", "workforce participation", "dalit", "adivasi", "tribal"; and "ur" (texting shorthand).

Every breakdown synonym must point at a label that exists in `series.breakdown_value`, so
nothing here can invent a category. Loading is idempotent; run it after `ingest plfs`.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from poneglyph.db.models import BreakdownAlias, IndicatorAlias, Series
from poneglyph.dimensions import BreakdownType, Indicator

SOURCE = "user_approved"

APPROVED_INDICATOR_SYNONYMS: dict[str, Indicator] = {
    "unemployment": Indicator.UR,
    "jobless rate": Indicator.UR,
    "joblessness": Indicator.UR,
    "labour force participation": Indicator.LFPR,
    "labor force participation rate": Indicator.LFPR,
    "labor force participation": Indicator.LFPR,
    "participation rate": Indicator.LFPR,  # contested outside labour topics (ADR 0027)
    # Census term, same definition (workers / population), different survey (ADR 0027).
    "work participation rate": Indicator.WPR,
    "employment to population ratio": Indicator.WPR,
}

APPROVED_BREAKDOWN_SYNONYMS: dict[str, tuple[BreakdownType, str]] = {
    "hindu": (BreakdownType.RELIGION, "Hinduism"),
    "muslim": (BreakdownType.RELIGION, "Islam"),
    "christian": (BreakdownType.RELIGION, "Christianity"),
    "sikh": (BreakdownType.RELIGION, "Sikhism"),
    "sc": (BreakdownType.SOCIAL_GROUP, "scheduled caste"),  # also "Supreme Court" (ADR 0027)
    "st": (BreakdownType.SOCIAL_GROUP, "scheduled tribe"),  # also "St." (ADR 0027)
    "obc": (BreakdownType.SOCIAL_GROUP, "other backward class"),
    # The plain-"s" plural rule can't turn "classes" into "class".
    "other backward classes": (BreakdownType.SOCIAL_GROUP, "other backward class"),
}


class SynonymLoadError(Exception):
    """A synonym points at a breakdown label that isn't stored."""


@dataclass
class SynonymLoadResult:
    created: int = 0
    existing: int = 0


def load_approved_synonyms(session: Session) -> SynonymLoadResult:
    """Insert every approved synonym that isn't there yet. Safe to run again."""
    stored_labels = {
        (breakdown_type, value)
        for breakdown_type, value in session.execute(
            select(Series.breakdown_type, Series.breakdown_value)
            .where(Series.breakdown_type.is_not(None))
            .distinct()
        )
    }
    for alias, (breakdown_type, label) in APPROVED_BREAKDOWN_SYNONYMS.items():
        if (breakdown_type.value, label) not in stored_labels:
            raise SynonymLoadError(
                f"{alias!r} points at {breakdown_type.value} {label!r}, which is not a stored "
                "breakdown label (run `poneglyph ingest plfs` first)"
            )

    result = SynonymLoadResult()
    for alias, indicator in sorted(APPROVED_INDICATOR_SYNONYMS.items()):
        existing = session.scalar(
            select(IndicatorAlias).where(
                IndicatorAlias.alias == alias, IndicatorAlias.indicator == indicator.value
            )
        )
        if existing is not None:
            result.existing += 1
            continue
        session.add(IndicatorAlias(alias=alias, indicator=indicator.value, added_by=SOURCE))
        result.created += 1
    for alias, (breakdown_type, label) in sorted(APPROVED_BREAKDOWN_SYNONYMS.items()):
        existing_breakdown = session.scalar(
            select(BreakdownAlias).where(
                BreakdownAlias.alias == alias,
                BreakdownAlias.breakdown_type == breakdown_type.value,
                BreakdownAlias.breakdown_value == label,
            )
        )
        if existing_breakdown is not None:
            result.existing += 1
            continue
        session.add(
            BreakdownAlias(
                alias=alias,
                breakdown_type=breakdown_type.value,
                breakdown_value=label,
                added_by=SOURCE,
            )
        )
        result.created += 1
    session.flush()
    return result
