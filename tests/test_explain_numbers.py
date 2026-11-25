"""Numbers in explanations (P17, ADR 0004): extraction and numeric comparison."""

from decimal import Decimal

import pytest

from poneglyph.explain.numbers import extract_numbers, same_number


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("The rate was 17.0 percent.", ["17.0"]),
        ("about 7% in 2025", ["7", "2025"]),
        ("1,000 people", ["1000"]),
        ("1,23,456 people", ["123456"]),  # Indian grouping
        ("12,345,678", ["12345678"]),  # Western grouping
        ("aged 15-29", ["15", "29"]),  # a range, not a negative number
        ("January–December 2025", ["2025"]),
        ("Table 18.0, page 155", ["18.0", "155"]),
        ("fell by -2.5 points", ["2.5"]),  # compared by magnitude
        ("2023,2024", ["2023", "2024"]),  # not a thousands separator
        ("no numbers here", []),
    ],
)
def test_extract_numbers(text: str, numbers: list[str]) -> None:
    assert extract_numbers(text) == [Decimal(n) for n in numbers]


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [("17", "17.0", True), ("1000", "1000.00", True), ("7.1", "7.10", True), ("7.1", "7.2", False)],
)
def test_same_number(a: str, b: str, same: bool) -> None:
    assert same_number(Decimal(a), Decimal(b)) is same
