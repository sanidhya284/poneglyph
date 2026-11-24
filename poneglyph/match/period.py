"""Map the ways a claim writes a PLFS period to one canonical label (docs/datasets/plfs.md).

PLFS 2025 is stored with the period label "January–December 2025" ("How period and geography
are encoded"). Claims write it as "2025", "2025 calendar year", "PLFS 2025",
"January 2025 - December 2025" and so on; all of those map to that label.

Earlier annual rounds used July–June years: plfs.md documents that "the 2023-24 report covers
July 2023–June 2024", so "YYYY-YY" maps to "July YYYY–June YYYY+1".

Anything else returns None (unmappable): callers then compare the raw text. A bare year other
than 2025 is unmappable, because only 2025 is a calendar-year round in the stored data.
"""

import re

PLFS_2025_LABEL = "January–December 2025"

# Dashes: hyphen, en dash, em dash; with optional spaces around.
_DASH = r"\s*[-–—]\s*"

_PLFS_2025_PATTERNS = [
    r"2025",
    r"2025 calendar year",
    r"calendar year 2025",
    r"plfs 2025",
    rf"january{_DASH}december 2025",
    rf"jan{_DASH}dec 2025",
    rf"january 2025{_DASH}december 2025",
]
_JULY_JUNE = re.compile(rf"(?:plfs )?(\d{{4}}){_DASH}(\d{{2}})")
# The canonical July–June label itself, so the mapping is idempotent.
_JULY_JUNE_LABEL = re.compile(rf"july (\d{{4}}){_DASH}june (\d{{4}})")


def _clean(text: str) -> str:
    return " ".join(text.casefold().split())


def canonical_period(text: str) -> str | None:
    """The canonical period label for `text`, or None if it isn't a recognised form."""
    cleaned = _clean(text)
    if not cleaned:
        return None
    for pattern in _PLFS_2025_PATTERNS:
        if re.fullmatch(pattern, cleaned):
            return PLFS_2025_LABEL
    match = _JULY_JUNE.fullmatch(cleaned)
    if match is not None:
        start = int(match.group(1))
        end_short = int(match.group(2))
        if end_short == (start + 1) % 100:
            return f"July {start}–June {start + 1}"
    match = _JULY_JUNE_LABEL.fullmatch(cleaned)
    if match is not None:
        start = int(match.group(1))
        if int(match.group(2)) == start + 1:
            return f"July {start}–June {start + 1}"
    return None
