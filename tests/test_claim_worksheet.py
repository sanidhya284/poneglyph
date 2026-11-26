"""The claim worksheet builder (scripts/build_claim_worksheet.py): its value pickers, and the
committed worksheet files. Pure; no database or PDF."""

import importlib.util
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import ModuleType

from poneglyph.dimensions import ActivityMeasure, AgeGroup, Indicator, Sector, Sex
from poneglyph.verdict.tolerance import ToleranceConfig
from poneglyph.verdict.types import Row

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "build_claim_worksheet.py"
WORKSHEET = REPO / "eval" / "claims" / "worksheet.md"
CHATGPT = REPO / "eval" / "claims" / "worksheet-for-chatgpt.txt"
TOLERANCE = ToleranceConfig()


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_claim_worksheet", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


worksheet = load_script()


def row(value: str, age: AgeGroup = AgeGroup.ALL_AGES) -> Row:
    return Row(
        indicator=Indicator.UR,
        geography_id=1,
        geography_name="Placeholder State",
        geography_level="state",
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        period_label="January–December 2025",
        activity_measure=ActivityMeasure.PS_SS,
        age_group=age,
        sex=Sex.PERSON,
        sector=Sector.RURAL_URBAN,
        breakdown_type=None,
        breakdown_value=None,
        value=Decimal(value),
    )


# --- the pickers ------------------------------------------------------------------------


def test_rounded_claim_is_visible_and_within_the_band() -> None:
    assert worksheet.rounded_claim(Decimal("45.7"), TOLERANCE) == Decimal(46)
    assert worksheet.rounded_claim(Decimal("45.3"), TOLERANCE) == Decimal(45)
    assert worksheet.rounded_claim(Decimal("45.9"), TOLERANCE) is None  # too close to look rounded


def test_contradicted_value_is_clear_of_every_band() -> None:
    accepted = [row("10.0"), row("10.4", AgeGroup.AGE_15_PLUS)]
    near = [row("25.0", AgeGroup.AGE_15_29)]
    # Inside the SUPPORTED band of an accepted row, or the misleading band of a neighbour: no.
    assert not worksheet.clear_of_bands(Decimal("10.0"), accepted, near, TOLERANCE)
    assert not worksheet.clear_of_bands(Decimal("10.4"), accepted, near, TOLERANCE)
    assert not worksheet.clear_of_bands(Decimal("25.0"), accepted, near, TOLERANCE)
    assert not worksheet.clear_of_bands(Decimal("25"), accepted, near, TOLERANCE)  # ±0.3 band
    assert worksheet.clear_of_bands(Decimal("12.0"), accepted, near, TOLERANCE)
    assert worksheet.clear_of_bands(Decimal("25.2"), accepted, near, TOLERANCE)  # ±0.05 band


def test_contradicted_candidates_are_whole_points_away() -> None:
    candidates = worksheet.contradicted_candidates(Decimal("3.1"))
    assert candidates[:3] == [Decimal("5.1"), Decimal("1.1"), Decimal("6.1")]
    assert all(abs(c - Decimal("3.1")) >= 2 and Decimal(0) < c < Decimal(100) for c in candidates)


def test_chatgpt_lines_are_checked_for_verdict_words() -> None:
    assert worksheet.chatgpt_line_is_neutral("C01 | facts: unemployment rate; place: Kerala")
    assert not worksheet.chatgpt_line_is_neutral("C01 | this one is MISLEADING")


# --- the committed files ----------------------------------------------------------------


def slot_rows() -> list[str]:
    lines = WORKSHEET.read_text(encoding="utf-8").splitlines()
    return [line for line in lines if re.match(r"^\| [A-Z_]+(-\d)? \|", line)]


def test_worksheet_has_the_22_slots_in_guide_proportions() -> None:
    slots = [line.split(" | ")[0].removeprefix("| ") for line in slot_rows()]
    assert len(slots) == 22
    counts = {
        prefix: sum(s.startswith(prefix) for s in slots)
        for prefix in ("SUPPORTED", "CONTRADICTED", "MISLEADING", "NOT_VERIFIABLE")
    }
    assert counts == {"SUPPORTED": 8, "CONTRADICTED": 5, "MISLEADING": 3, "NOT_VERIFIABLE": 4}
    assert "OUT_OF_SCOPE" in slots and "NEEDS_CLARIFICATION" in slots


def test_every_slot_got_its_expected_verdict_from_decide() -> None:
    for line in slot_rows():
        cells = line.split(" | ")
        expected, got = cells[1], cells[8]
        outcome = expected.split(" ")[0]
        assert got.startswith(f"decide(): {outcome}/"), line[:80]
        if "(" in expected:  # a misleading rule
            assert got.endswith(expected.split("(")[1].rstrip(")")), line[:80]


def test_every_value_used_was_reread_from_the_pdf() -> None:
    for line in slot_rows():
        sources = line.split(" | ")[9]
        if sources.startswith("none"):
            continue
        for source in sources.split("<br>"):
            assert "PDF ✓" in source, source


def test_chatgpt_file_has_22_neutral_lines() -> None:
    lines = [line for line in CHATGPT.read_text(encoding="utf-8").splitlines() if line[:1] == "C"]
    assert len(lines) == 22
    assert all(worksheet.chatgpt_line_is_neutral(line) for line in lines)
    assert not any("Table" in line or "PDF" in line for line in lines)
