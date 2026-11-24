"""canonical_period: the ways a claim writes a PLFS period map to the stored label."""

import pytest

from poneglyph.match.period import PLFS_2025_LABEL, canonical_period


@pytest.mark.parametrize(
    "text",
    [
        "2025",
        " 2025 ",
        "2025 calendar year",
        "calendar year 2025",
        "Calendar Year 2025",
        "PLFS 2025",
        "January–December 2025",
        "January-December 2025",
        "january - december 2025",
        "January 2025 - December 2025",
        "January 2025 – December 2025",
        "Jan-Dec 2025",
    ],
)
def test_plfs_2025_forms_map_to_the_stored_label(text: str) -> None:
    assert canonical_period(text) == PLFS_2025_LABEL == "January–December 2025"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2023-24", "July 2023–June 2024"),
        ("2023–24", "July 2023–June 2024"),
        ("2017-18", "July 2017–June 2018"),
        ("PLFS 2022-23", "July 2022–June 2023"),
    ],
)
def test_earlier_july_june_rounds(text: str, expected: str) -> None:
    assert canonical_period(text) == expected


@pytest.mark.parametrize(
    "text",
    ["last year", "2024", "2023-25", "Q1 2025", "", "July 2025", "2025-26 budget"],
)
def test_anything_else_is_unmappable(text: str) -> None:
    assert canonical_period(text) is None


@pytest.mark.parametrize(
    "label", ["January–December 2025", "July 2023–June 2024", "july 2023 - june 2024"]
)
def test_canonical_labels_map_to_themselves(label: str) -> None:
    result = canonical_period(label)
    assert result is not None
    assert canonical_period(result) == result
