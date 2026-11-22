"""Tests for the single name-normalisation function used for aliases (poneglyph/match)."""

import pytest

from poneglyph.match.normalise import normalise_name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("All India", "all india"),
        ("all India", "all india"),
        ("all-India", "all india"),
        ("Jammu & Kashmir", "jammu and kashmir"),
        ("Jammu&Kashmir", "jammu and kashmir"),
        ("Andaman & N. Island", "andaman and n island"),
        ("Dadra & Nagar Haveli & Daman & Diu", "dadra and nagar haveli and daman and diu"),
        ("  Tamil   Nadu \n", "tamil nadu"),
        ("ＴＡＭＩＬ Ｎａｄｕ", "tamil nadu"),  # full-width letters (NFKC)
        ("Puduchery", "puduchery"),
    ],
)
def test_normalise_name(raw: str, expected: str) -> None:
    assert normalise_name(raw) == expected


def test_spelling_variants_stay_distinct() -> None:
    """Normalisation is not fuzzy matching: a different spelling needs its own alias."""
    assert normalise_name("Tamilnadu") != normalise_name("Tamil Nadu")


@pytest.mark.parametrize("raw", ["All India", "Jammu&Kashmir", "  x  "])
def test_normalise_is_idempotent(raw: str) -> None:
    once = normalise_name(raw)
    assert normalise_name(once) == once


@pytest.mark.parametrize("raw", ["Jammu & Kashmir", "all-India", "Andaman & N. Island"])
def test_output_satisfies_alias_check_constraint(raw: str) -> None:
    """The alias tables require: non-empty, lower case, no surrounding spaces."""
    out = normalise_name(raw)
    assert out != ""
    assert out == out.lower()
    assert out == out.strip()


@pytest.mark.parametrize("raw", ["", "   ", "&", "--"])
def test_names_with_no_letters_or_digits_are_rejected(raw: str) -> None:
    with pytest.raises(ValueError, match="no letters or digits"):
        normalise_name(raw)
