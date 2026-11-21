"""Inspect a raw data file before writing a parser for it. Read-only; prints a report.

Usage:
    uv run python scripts/inspect_file.py PATH [--pages 3,7-9] [--find TEXT]

What it reports, by file type:
    .xlsx  sheets, dimensions, first 15 rows, merged cells, guessed header/footnote rows
    .csv   dimensions, first 15 rows, guessed header/footnote rows
    .pdf   page count, whether text is extractable (characters per page), and for the
           pages given in --pages: the first lines of text and every table pdfplumber finds.
           --find TEXT lists the pages whose text contains TEXT (case-insensitive).
    .json  envelope keys, record count, fields, first 15 records, distinct values per field

"Guessed" rows come from simple rules (see guess_header_rows / guess_footnote_rows);
they are hints for a human, not facts about the file.
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PREVIEW_ROWS = 15
MAX_DISTINCT_SHOWN = 40
MIN_TEXT_CHARS = 20  # fewer characters than this on a page: probably no text layer
FOOTNOTE_PATTERN = re.compile(
    r"^\s*(note|notes|source|sources|\*|#|@|\(?\d{1,2}[).:])", re.IGNORECASE
)

Row = list[str]


def cell_text(value: object) -> str:
    """Show a cell as text; empty for None."""
    return "" if value is None else str(value).strip()


def looks_numeric(text: str) -> bool:
    """True for things like 12, -3.5, 1,234.0 or 45.6% (not for codes mixed with letters)."""
    return re.fullmatch(r"[-+]?[\d,]*\.?\d+%?", text.replace(" ", "")) is not None


def guess_header_rows(rows: list[Row]) -> list[int]:
    """Rows (0-based) before the first mostly-numeric row that have some text: likely headers."""
    headers: list[int] = []
    for index, row in enumerate(rows):
        filled = [c for c in row if c]
        if not filled:
            continue
        numeric = sum(1 for c in filled if looks_numeric(c))
        if numeric >= max(1, len(filled) // 2):
            break
        headers.append(index)
    return headers


def guess_footnote_rows(rows: list[Row]) -> list[int]:
    """Rows near the end with one filled cell that starts like a note: likely footnotes."""
    footnotes: list[int] = []
    for index in range(len(rows) - 1, max(-1, len(rows) - 30), -1):
        filled = [c for c in rows[index] if c]
        if not filled:
            continue
        if len(filled) == 1 and (FOOTNOTE_PATTERN.match(filled[0]) or len(filled[0]) > 60):
            footnotes.append(index)
        else:
            break
    return sorted(footnotes)


def print_rows(rows: list[Row], start_number: int = 1) -> None:
    for offset, row in enumerate(rows):
        print(f"  {start_number + offset:>4}: {row}")


def print_row_guesses(rows: list[Row]) -> None:
    headers = guess_header_rows(rows)
    footnotes = guess_footnote_rows(rows)
    print(f"  header rows (guessed, 1-based): {[i + 1 for i in headers]}")
    print(f"  footnote rows (guessed, 1-based): {[i + 1 for i in footnotes]}")
    for i in footnotes:
        print(f"    {i + 1}: {' | '.join(c for c in rows[i] if c)[:200]}")


def inspect_xlsx(path: Path) -> None:
    from openpyxl import load_workbook  # dev dependency; imported only when needed

    workbook = load_workbook(path, read_only=False, data_only=True)
    print(f"sheets: {workbook.sheetnames}")
    for sheet in workbook.worksheets:
        print(f"\n== sheet {sheet.title!r}: {sheet.max_row} rows x {sheet.max_column} columns")
        rows: list[Row] = [[cell_text(v) for v in row] for row in sheet.iter_rows(values_only=True)]
        print(f"first {PREVIEW_ROWS} rows:")
        print_rows(rows[:PREVIEW_ROWS])
        merged = [str(r) for r in sheet.merged_cells.ranges]
        print(f"merged cells ({len(merged)}): {merged[:50]}")
        print_row_guesses(rows)


def inspect_csv(path: Path) -> None:
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows: list[Row] = [[c.strip() for c in row] for row in csv.reader(f)]
    widths = Counter(len(r) for r in rows)
    print(f"{len(rows)} rows; row widths (columns: count): {dict(widths)}")
    print(f"first {PREVIEW_ROWS} rows:")
    print_rows(rows[:PREVIEW_ROWS])
    print_row_guesses(rows)


def parse_pages(spec: str, page_count: int) -> list[int]:
    """'3,7-9' -> [3, 7, 8, 9] (1-based), limited to pages that exist."""
    pages: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            first, last = (int(x) for x in part.split("-", 1))
            pages.extend(range(first, last + 1))
        else:
            pages.append(int(part))
    return [p for p in pages if 1 <= p <= page_count]


def inspect_pdf(path: Path, pages_spec: str | None, find: str | None) -> None:
    import pdfplumber  # dev dependency; imported only when needed

    with pdfplumber.open(path) as pdf:
        page_count = len(pdf.pages)
        print(f"pages: {page_count}")
        texts = [page.extract_text() or "" for page in pdf.pages]
        char_counts = [len(t.strip()) for t in texts]
        empty = [i + 1 for i, n in enumerate(char_counts) if n < MIN_TEXT_CHARS]
        more_empty = " ..." if len(empty) > 60 else ""
        print(
            f"text extractable on {page_count - len(empty)} of {page_count} pages "
            f"(pages with < {MIN_TEXT_CHARS} chars: {empty[:60]}{more_empty})"
        )
        print(f"chars per page (first 40): {char_counts[:40]}")

        if find:
            needle = find.lower()
            hits = [i + 1 for i, t in enumerate(texts) if needle in t.lower()]
            print(f"\npages containing {find!r}: {hits}")

        if not pages_spec:
            return
        for number in parse_pages(pages_spec, page_count):
            page = pdf.pages[number - 1]
            lines = texts[number - 1].splitlines()
            print(f"\n== page {number}: {len(lines)} text lines; first 25:")
            for line in lines[:25]:
                print(f"  | {line}")
            tables = page.extract_tables()
            print(f"-- tables found on page {number}: {len(tables)}")
            for t_index, table in enumerate(tables, start=1):
                rows = [[cell_text(c) for c in row] for row in table]
                width = max((len(r) for r in rows), default=0)
                print(f"   table {t_index}: {len(rows)} rows x {width} columns", end="")
                print(f"; first {PREVIEW_ROWS}:")
                print_rows(rows[:PREVIEW_ROWS])


def find_records(document: Any) -> tuple[str, list[dict[str, Any]]]:
    """The first list of objects in the document (top level or one level down)."""
    if isinstance(document, list) and all(isinstance(x, dict) for x in document):
        return "<top level>", document
    if isinstance(document, dict):
        for key, value in document.items():
            if isinstance(value, list) and value and all(isinstance(x, dict) for x in value):
                return key, value
    return "", []


def inspect_json(path: Path) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(document, dict):
        print(f"envelope keys: {list(document)}")
        for key, value in document.items():
            if not isinstance(value, list | dict):
                print(f"  {key} = {value!r}")
            elif isinstance(value, dict):
                print(f"  {key} = {json.dumps(value, ensure_ascii=False)[:600]}")
    key, records = find_records(document)
    if not records:
        print("no list of records found")
        return
    print(f"\nrecords under {key!r}: {len(records)}")
    fields: list[str] = []
    for record in records:
        for field in record:
            if field not in fields:
                fields.append(field)
    print(f"fields ({len(fields)}): {fields}")
    print(f"first {PREVIEW_ROWS} records:")
    for index, record in enumerate(records[:PREVIEW_ROWS], start=1):
        print(f"  {index:>4}: {json.dumps(record, ensure_ascii=False)}")
    print("\ndistinct values per field (value: count):")
    for field in fields:
        counts = Counter(json.dumps(r.get(field), ensure_ascii=False) for r in records)
        missing = sum(1 for r in records if field not in r)
        shown = ", ".join(f"{v}: {n}" for v, n in counts.most_common(MAX_DISTINCT_SHOWN))
        hidden = len(counts) - MAX_DISTINCT_SHOWN
        more = f" ... (+{hidden} more)" if hidden > 0 else ""
        print(f"  {field} [{len(counts)} distinct, {missing} missing]: {shown}{more}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect a raw data file (read-only).")
    parser.add_argument("path", type=Path)
    parser.add_argument("--pages", help="PDF pages to show tables for, e.g. '3,7-9'")
    parser.add_argument("--find", help="PDF: list pages whose text contains this")
    args = parser.parse_args(argv)

    path: Path = args.path
    if not path.is_file():
        print(f"not a file: {path}", file=sys.stderr)
        return 2
    print(f"file: {path} ({path.stat().st_size:,} bytes)")
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        inspect_xlsx(path)
    elif suffix == ".csv":
        inspect_csv(path)
    elif suffix == ".pdf":
        inspect_pdf(path, args.pages, args.find)
    elif suffix == ".json":
        inspect_json(path)
    else:
        print(f"unsupported file type: {suffix}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
