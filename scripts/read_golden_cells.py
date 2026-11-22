"""Read P09 golden values from the PLFS report PDF (never the API) into tests/golden/plfs.yaml.

Each cell is read with pdfplumber's table extraction and cross-checked: the row's full sequence
of numbers must also appear in the page's plain text. A blank cell must be empty in the table.
Independent of poneglyph/ingest/plfs.py on purpose: only the cell positions are chosen here.

Usage:
    uv run python scripts/read_golden_cells.py
"""

import re
import sys
from pathlib import Path
from typing import Any

import pdfplumber
import yaml

PDF = Path("data/raw/plfs/plfs_2025_annual_report_rev.pdf")
OUT = Path("tests/golden/plfs.yaml")
APPENDIX_OFFSET = 77  # printed page "A-n" = PDF page - 77 (docs/datasets/plfs.md)

# Columns of the State/UT tables (Tables 16.0-18.0, 30-32) and Table 48: (sector, sex).
STATE_COLUMNS = [
    (sector, sex)
    for sector in ("rural", "urban", "rural_urban")
    for sex in ("male", "female", "person")
]
# Columns of the education tables (22-24): PDF header -> API General_Education label.
EDUCATION_COLUMNS = [
    ("not literate", "1.not literate"),
    ("literate & upto primary", "2.literate & upto primary"),
    ("middle", "3.middle"),
    ("secondary", "4.secondary"),
    ("higher secondary", "5.higher secondary"),
    ("diploma/ certificate course", "6.diploma/ certificate course"),
    ("graduate", "7.graduate"),
    ("post graduate & above", "8.post graduate & above"),
    ("secondary & above", "9.secondary & above"),
    ("all", "all"),
]

# (pdf page, table, row label as printed, column number, dimensions of the cell)
CELLS: list[tuple[int, str, str, int, dict[str, Any]]] = [
    (
        152,
        "18.0",
        "Bihar",
        5,
        {"indicator": "UR", "activity_measure": "ps_ss", "age_group": "15-29"},
    ),
    (
        152,
        "18.0",
        "all India",
        9,
        {"indicator": "UR", "activity_measure": "ps_ss", "age_group": "15-29"},
    ),
    (
        152,
        "18.0",
        "Chandigarh",
        1,
        {"indicator": "UR", "activity_measure": "ps_ss", "age_group": "15-29"},
    ),
    (
        143,
        "16.0",
        "Kerala",
        1,
        {"indicator": "LFPR", "activity_measure": "ps_ss", "age_group": "15-59"},
    ),
    (
        145,
        "16.0",
        "Goa",
        6,
        {"indicator": "LFPR", "activity_measure": "ps_ss", "age_group": "all_ages"},
    ),
    (
        149,
        "17.0",
        "Gujarat",
        2,
        {"indicator": "WPR", "activity_measure": "ps_ss", "age_group": "15_plus"},
    ),
    (
        150,
        "17.0",
        "Tamil Nadu",
        7,
        {"indicator": "WPR", "activity_measure": "ps_ss", "age_group": "all_ages"},
    ),
    (
        154,
        "18.0",
        "Mizoram",
        2,
        {"indicator": "UR", "activity_measure": "ps_ss", "age_group": "15_plus"},
    ),
    (
        155,
        "18.0",
        "Delhi",
        4,
        {"indicator": "UR", "activity_measure": "ps_ss", "age_group": "all_ages"},
    ),
    (
        275,
        "30",
        "Punjab",
        2,
        {"indicator": "LFPR", "activity_measure": "cws", "age_group": "15_plus"},
    ),
    (
        276,
        "30",
        "all India",
        6,
        {"indicator": "LFPR", "activity_measure": "cws", "age_group": "all_ages"},
    ),
    (
        277,
        "31",
        "Assam",
        8,
        {"indicator": "WPR", "activity_measure": "cws", "age_group": "15_plus"},
    ),
    (
        280,
        "32",
        "Kerala",
        5,
        {"indicator": "UR", "activity_measure": "cws", "age_group": "all_ages"},
    ),
    (
        279,
        "32",
        "Andhra Pradesh",
        1,
        {"indicator": "UR", "activity_measure": "cws", "age_group": "15_plus"},
    ),
    (
        142,
        "16.0",
        "Jharkhand",
        5,
        {"indicator": "LFPR", "activity_measure": "ps_ss", "age_group": "15-29"},
    ),
    (
        148,
        "17.0",
        "Haryana",
        9,
        {"indicator": "WPR", "activity_measure": "ps_ss", "age_group": "15-59"},
    ),
    (
        153,
        "18.0",
        "Telangana",
        6,
        {"indicator": "UR", "activity_measure": "ps_ss", "age_group": "15-59"},
    ),
    (
        276,
        "30",
        "Andaman & N. Island",
        7,
        {"indicator": "LFPR", "activity_measure": "cws", "age_group": "all_ages"},
    ),
]
# Education: Table 23 (WPR), page 215 = urban female; column 4 = secondary.
EDUCATION_CELL = (215, "23", "Bihar", 4, {"indicator": "WPR", "sector": "urban", "sex": "female"})
# Social group: Table 48, page 360 = scheduled caste; LFPR row for 15+, column 9.
SOCIAL_CELL = (
    360,
    "48",
    "Labour Force Participation Rate (LFPR) for persons of 15 years and above",
    9,
)


def clean(cell: str | None) -> str:
    return " ".join((cell or "").split())


def find_row(table: list[list[str | None]], label: str) -> list[str]:
    rows = [[clean(c) for c in row] for row in table if clean(row[0]) == label]
    if len(rows) != 1:
        raise SystemExit(f"row {label!r}: found {len(rows)} rows")
    return rows[0]


def cross_check(page_text: str, row: list[str], label: str) -> None:
    """The row's numbers, in order, must appear in the page text too."""
    numbers = [c for c in row[1:] if re.fullmatch(r"\d+(\.\d+)?", c)]
    flat = " ".join(page_text.split())
    if " ".join(numbers) not in flat:
        raise SystemExit(f"row {label!r}: numbers {numbers} not found in page text")


def read(pdf: Any, page: int, label: str, column: int) -> tuple[str | None, str]:
    """(value as printed or None if blank, table title line)."""
    tables = pdf.pages[page - 1].extract_tables()
    if len(tables) != 1:
        raise SystemExit(f"page {page}: expected 1 table, found {len(tables)}")
    row = find_row(tables[0], label)
    cross_check(pdf.pages[page - 1].extract_text() or "", row, label)
    value = row[column]
    return (value or None), clean(tables[0][0][0])


def entry(
    page: int,
    table: str,
    label: str,
    column: int,
    column_name: str,
    value: str | None,
    dims: dict[str, Any],
    place: str,
) -> dict[str, Any]:
    return {
        "pdf_page": page,
        "printed_page": f"A-{page - APPENDIX_OFFSET}",
        "table": f"Table ({table})",
        "row": label,
        "column": f"({column + 1}) {column_name}",
        "value": value,
        "place": place,
        **dims,
    }


def main() -> int:
    golden: list[dict[str, Any]] = []
    with pdfplumber.open(PDF) as pdf:
        for page, table, label, column, dims in CELLS:
            value, _ = read(pdf, page, label, column)
            sector, sex = STATE_COLUMNS[column - 1]
            full = {
                **dims,
                "sector": sector,
                "sex": sex,
                "breakdown_type": None,
                "breakdown_value": None,
            }
            golden.append(entry(page, table, label, column, f"{sector} {sex}", value, full, label))

        page, table, label, column, dims = EDUCATION_CELL
        value, _ = read(pdf, page, label, column)
        header, api_label = EDUCATION_COLUMNS[column - 1]
        full = {
            **dims,
            "activity_measure": "ps_ss",
            "age_group": "15_plus",
            "breakdown_type": "education",
            "breakdown_value": api_label,
        }
        golden.append(entry(page, table, label, column, header, value, full, label))

        page, table, label, column = SOCIAL_CELL
        value, _ = read(pdf, page, label, column)
        sector, sex = STATE_COLUMNS[column - 1]
        full = {
            "indicator": "LFPR",
            "activity_measure": "ps_ss",
            "age_group": "15_plus",
            "sector": sector,
            "sex": sex,
            "breakdown_type": "social_group",
            "breakdown_value": "scheduled caste",
        }
        golden.append(
            entry(page, table, label, column, f"{sector} {sex}", value, full, "all India")
        )

    for n, item in enumerate(golden, start=1):
        item["id"] = f"g{n:02d}"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# P09 golden values, read from data/raw/plfs/plfs_2025_annual_report_rev.pdf\n"
        "# (sha256 134bf2de5e4b1142d3bae4899c90ec5be3bf5ec03a2ff4b3f7b0bba34eee0da7) by\n"
        "# scripts/read_golden_cells.py: pdfplumber table cell, cross-checked against the page\n"
        "# text. Not from the API. value null = blank cell (no observation expected).\n"
        "# `place` is the row label as printed; `column` is the table's column number.\n"
    )
    body = yaml.safe_dump(
        [{"id": g.pop("id"), **g} for g in golden], sort_keys=False, allow_unicode=True
    )
    OUT.write_text(header + body, encoding="utf-8")
    for g in golden:
        print(
            f"p{g['pdf_page']:<4} {g['table']:<13} {g['row'][:28]:<28} {g['column']:<30}",
            g["value"],
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
