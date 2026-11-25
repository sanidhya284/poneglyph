"""Find the numbers in a piece of text, and compare numbers as numbers (ADR 0004).

- "17" and "17.0" are the same number; "1,000" and "1000" are the same number.
- Thousands separators are recognised in Western (12,345,678) and Indian (1,23,456) grouping.
  Commas that don't form a valid grouping separate numbers ("2023,2024" is two numbers).
- A hyphen between digits is a range ("15-29" is 15 and 29), never a minus sign.
- Numbers are compared by magnitude: a sign in prose ("fell by -2.5") doesn't change which
  published figure it refers to.
"""

import re
from decimal import Decimal

_TOKEN = re.compile(r"\d+(?:,\d+)*(?:\.\d+)?")
_WESTERN = re.compile(r"^\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
_INDIAN = re.compile(r"^\d{1,2}(?:,\d{2})*,\d{3}(?:\.\d+)?$")


def _parse(token: str) -> list[Decimal]:
    if "," not in token:
        return [Decimal(token)]
    if _WESTERN.match(token) or _INDIAN.match(token):
        return [Decimal(token.replace(",", ""))]
    return [Decimal(part) for part in token.split(",") if part]


def extract_numbers(text: str) -> list[Decimal]:
    """Every number in `text`, in order, as non-negative Decimals."""
    return [number for number, _end in number_spans(text)]


def number_spans(text: str) -> list[tuple[Decimal, int]]:
    """Every number in `text` with the position just after it, parsed as extract_numbers does.
    A token holding several numbers ("2023,2024") gives each the token's end position."""
    spans: list[tuple[Decimal, int]] = []
    for match in _TOKEN.finditer(text):
        spans.extend((number, match.end()) for number in _parse(match.group(0)))
    return spans


def same_number(a: Decimal, b: Decimal) -> bool:
    """Equal as numbers: 17 == 17.0, 1000 == 1000.00."""
    return abs(a) == abs(b)
