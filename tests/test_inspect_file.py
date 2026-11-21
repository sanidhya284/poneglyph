"""Tests for scripts/inspect_file.py on small fixture files (xlsx, csv, json)."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest
from openpyxl import Workbook

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "inspect_file.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("inspect_file", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


inspect_file = load_script()

TABLE_ROWS = [
    ["Table 1: Rate by State"],
    ["State", "rural", "urban"],
    ["Assam", "3.5", "5.2"],
    ["Bihar", "3.6", "9.4"],
    ["Note: estimates are provisional."],
]


def test_guess_header_and_footnote_rows() -> None:
    rows = [[*r, *([""] * (3 - len(r)))] for r in TABLE_ROWS]

    assert inspect_file.guess_header_rows(rows) == [0, 1]
    assert inspect_file.guess_footnote_rows(rows) == [4]


def test_parse_pages_limits_to_existing_pages() -> None:
    assert inspect_file.parse_pages("3,7-9,40", page_count=10) == [3, 7, 8, 9]


def test_xlsx_report_shows_merged_cells_and_guesses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "T1"
    for row in TABLE_ROWS:
        sheet.append(row)
    sheet.merge_cells("A1:C1")
    path = tmp_path / "t.xlsx"
    workbook.save(path)

    assert inspect_file.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "sheets: ['T1']" in out
    assert "merged cells (1): ['A1:C1']" in out
    assert "header rows (guessed, 1-based): [1, 2]" in out
    assert "footnote rows (guessed, 1-based): [5]" in out


def test_csv_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "t.csv"
    path.write_text("\n".join(",".join(r) for r in TABLE_ROWS) + "\n", encoding="utf-8")

    assert inspect_file.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "5 rows" in out
    assert "footnote rows (guessed, 1-based): [5]" in out


def test_json_report_lists_distinct_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "t.json"
    document = {
        "statusCode": True,
        "data": [{"state": "Assam", "value": 3.5}, {"state": "Bihar", "value": 3.6}],
    }
    path.write_text(json.dumps(document), encoding="utf-8")

    assert inspect_file.main([str(path)]) == 0
    out = capsys.readouterr().out
    assert "records under 'data': 2" in out
    assert 'state [2 distinct, 0 missing]: "Assam": 1, "Bihar": 1' in out


def test_missing_file_returns_2(tmp_path: Path) -> None:
    assert inspect_file.main([str(tmp_path / "nope.csv")]) == 2
