"""The numbers an explanation may use (rule 3, ADR 0004), each with a label.

Built by code only, from:
- each row the verdict rests on: its value, the numbers in its period label and definition
  (e.g. "age 15-29"), its report table and page;
- the claim's own number (a Decimal from the validated Claim);
- values derived by code: |claimed − published| for each row, and the gap between two rows
  (a misleading rule's two rows, M1's two periods, or two places).
The labels are shown to the explanation model so it knows what each number is.
"""

from dataclasses import dataclass
from decimal import Decimal

from poneglyph.explain.numbers import extract_numbers, same_number
from poneglyph.verdict.framing import describe
from poneglyph.verdict.types import Row, Verdict


@dataclass(frozen=True)
class EvidenceNumber:
    value: Decimal
    label: str


@dataclass(frozen=True)
class Evidence:
    numbers: tuple[EvidenceNumber, ...]

    def allows(self, number: Decimal) -> bool:
        return any(same_number(number, item.value) for item in self.numbers)


def _row_label(row: Row) -> str:
    return f"{row.geography_name}, {row.period_label}, {describe(row)}"


def build_evidence(claimed: Decimal | None, verdict: Verdict) -> Evidence:
    items: list[EvidenceNumber] = []
    for row in verdict.rows_used:
        label = _row_label(row)
        items.append(EvidenceNumber(row.value, f"{label}: published value"))
        for number in extract_numbers(row.period_label):
            items.append(EvidenceNumber(number, f"{label}: period"))
        for number in extract_numbers(describe(row)):
            items.append(EvidenceNumber(number, f"{label}: definition"))
        if row.report_table:
            for number in extract_numbers(row.report_table):
                items.append(EvidenceNumber(number, f"{label}: report table"))
        if row.report_page is not None:
            items.append(EvidenceNumber(Decimal(row.report_page), f"{label}: report page"))
        if claimed is not None:
            items.append(
                EvidenceNumber(abs(claimed - row.value), f"{label}: gap from the claimed value")
            )
    if claimed is not None:
        items.append(EvidenceNumber(claimed, "the claimed value"))
    if len(verdict.rows_used) == 2:
        first, second = verdict.rows_used
        items.append(EvidenceNumber(abs(first.value - second.value), "gap between the two rows"))
    return Evidence(tuple(items))
