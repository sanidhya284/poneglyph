"""Seed indicator aliases from the PLFS data itself (P14, ADR 0027).

Two sources, both strings the ingester already checks against the data:
- the API `indicator` labels (`EXPECTED_INDICATOR_LABEL`), e.g.
  "LFPR (Labour Force Participation Rate, in per cent)" → "lfpr", "labour force participation rate";
- the report's definitions (`INDICATOR_DEFINITIONS`), e.g. "Unemployment rate (UR) is defined
  as ..." → "unemployment rate".
Every alias is normalised with match/normalise.py and stored with added_by "plfs_data".

Not seeded:
- "ur": texting shorthand for "your", so a bare "ur" would match the wrong thing;
- synonyms from domain knowledge (e.g. "jobless rate"): only after the user approves them,
  with added_by "user_approved";
- wording from eval claims: never without approval.
"""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from poneglyph.db.models import IndicatorAlias
from poneglyph.dimensions import Indicator
from poneglyph.ingest.plfs import EXPECTED_INDICATOR_LABEL, INDICATOR_DEFINITIONS
from poneglyph.match.normalise import normalise_name

SOURCE = "plfs_data"
EXCLUDED = frozenset({"ur"})

# "ABBR (Full Name, in per cent)"
_API_LABEL = re.compile(r"^(?P<abbr>[A-Z]+) \((?P<name>[^,]+), in per cent\)$")
# "... Full Name (ABBR) is ..." in a definition
_DEFINITION = re.compile(r"(?P<name>[A-Z][A-Za-z ]+?) \((?P<abbr>[A-Z]+)\)")


@dataclass
class AliasLoadResult:
    created: int = 0
    existing: int = 0


def data_aliases() -> set[tuple[str, str]]:
    """(normalised alias, indicator) pairs found in the API labels and the definitions."""
    pairs: set[tuple[str, str]] = set()
    for indicator, label in EXPECTED_INDICATOR_LABEL.items():
        match = _API_LABEL.match(label)
        if match is None:
            raise ValueError(f"unexpected API indicator label: {label!r}")
        pairs.add((normalise_name(match.group("abbr")), indicator.value))
        pairs.add((normalise_name(match.group("name")), indicator.value))
    for indicator, definition in INDICATOR_DEFINITIONS.items():
        for match in _DEFINITION.finditer(definition):
            if match.group("abbr") == indicator.value:
                name = re.sub(r"^The ", "", match.group("name"))
                pairs.add((normalise_name(name), indicator.value))
    return {(alias, indicator) for alias, indicator in pairs if alias not in EXCLUDED}


def load_indicator_aliases(session: Session) -> AliasLoadResult:
    """Insert every data alias that isn't there yet. Safe to run again."""
    result = AliasLoadResult()
    for alias, indicator in sorted(data_aliases()):
        Indicator(indicator)  # a typo here is a bug, not data
        existing = session.scalar(
            select(IndicatorAlias).where(
                IndicatorAlias.alias == alias, IndicatorAlias.indicator == indicator
            )
        )
        if existing is not None:
            result.existing += 1
            continue
        session.add(IndicatorAlias(alias=alias, indicator=indicator, added_by=SOURCE))
        result.created += 1
    session.flush()
    return result
