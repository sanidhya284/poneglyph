"""The claim worksheet builder (scripts/build_claim_worksheet.py).

- spec_label(): the ADR rules (0012, 0014, 0016, 0017, 0018, 0029), implemented in the script
  independently of poneglyph/verdict, checked here on a hand-made store;
- the committed worksheet files: 22 slots, spec labels, PDF-checked values, a neutral ChatGPT
  file, and a disagreements file.
No database or PDF is needed.
"""

import importlib.util
import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from poneglyph.dimensions import ActivityMeasure, AgeGroup, Indicator, Sector, Sex
from poneglyph.extract.claim import Comparison, Unit
from poneglyph.verdict.types import MisleadingRule, Outcome, Row

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "build_claim_worksheet.py"
CLAIMS = REPO / "eval" / "claims"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build_claim_worksheet", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ws = load_script()
BANDS = ws.SpecBands(Decimal("0.5"), Decimal("0.3"))
PS, CWS = ActivityMeasure.PS_SS, ActivityMeasure.CWS
ALL, P15, Y29, Y59 = AgeGroup.ALL_AGES, AgeGroup.AGE_15_PLUS, AgeGroup.AGE_15_29, AgeGroup.AGE_15_59
PERSON, FEMALE, MALE = Sex.PERSON, Sex.FEMALE, Sex.MALE
RU, URBAN, RURAL = Sector.RURAL_URBAN, Sector.URBAN, Sector.RURAL


def row(
    geo: int, value: str, measure: Any = PS, age: Any = ALL, sex: Any = PERSON, sector: Any = RU
) -> Row:
    return Row(
        indicator=Indicator.UR,
        geography_id=geo,
        geography_name="All India" if geo == 1 else "State A",
        geography_level="national" if geo == 1 else "state",
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
        period_label="January–December 2025",
        activity_measure=measure,
        age_group=age,
        sex=sex,
        sector=sector,
        breakdown_type=None,
        breakdown_value=None,
        value=Decimal(value),
    )


# State A: F = 5.0; every other cut is far enough apart that one test hits one rule.
ROWS = [
    row(2, "5.0"),
    row(2, "5.6", age=P15),
    row(2, "7.0", measure=CWS),
    row(2, "7.4", measure=CWS, age=P15),
    row(2, "12.0", age=Y29),
    row(2, "6.1", age=Y59),
    row(2, "8.0", sector=URBAN),
    row(2, "3.9", sector=RURAL),
    row(2, "4.4", sex=FEMALE),
    row(2, "5.3", sex=MALE),
    row(2, "2.2", sex=FEMALE, sector=RURAL),
    row(2, "9.1", sex=MALE, sector=URBAN),
    row(1, "3.1"),
]
STORE = ws.Store(
    {Indicator.UR: ROWS, Indicator.LFPR: [], Indicator.WPR: []},
    [ws.Place(1, "All India", "national"), ws.Place(2, "State A", "state")],
)


def label(value: str, unit: Any = Unit.PERCENT, **stated: Any) -> Any:
    claim = ws.SpecClaim(
        Indicator.UR, "State A", "2025", Decimal(value), unit, Comparison.EQUALS, stated=stated
    )
    return ws.spec_label(claim, STORE, BANDS)


# --- spec_label: the ADR rules ----------------------------------------------------------


def test_half_unit_and_caps_follow_adr_0029() -> None:
    assert ws.half_unit(Decimal("7")) == Decimal("0.5")
    assert ws.half_unit(Decimal("7.3")) == Decimal("0.05")
    assert ws.supported_width(Decimal("7"), BANDS) == Decimal("0.5")
    assert ws.misleading_width(Decimal("7"), BANDS) == Decimal("0.3")


@pytest.mark.parametrize(
    ("value", "stated", "outcome", "rule"),
    [
        # ADR 0012 step 3a: F, with the SUPPORTED band (an integer claim covers ±0.5).
        ("5.0", {}, Outcome.SUPPORTED, None),
        ("5", {}, Outcome.SUPPORTED, None),
        # ADR 0018: an unstated age accepts 15+; ADR 0017: an unstated measure accepts CWS.
        ("5.6", {}, Outcome.SUPPORTED, None),
        ("7.0", {}, Outcome.SUPPORTED, None),
        ("7.4", {}, Outcome.SUPPORTED, None),
        # A stated age doesn't accept 15+: it's a neighbour (M3).
        (
            "5.6",
            {"age_group": ALL},
            Outcome.MISLEADING_WITHOUT_CONTEXT,
            MisleadingRule.M3_AGE_GROUP,
        ),
        # M2 only for a stated measure (ADR 0012 rule 2, ADR 0017).
        (
            "7.0",
            {"activity_measure": PS},
            Outcome.MISLEADING_WITHOUT_CONTEXT,
            MisleadingRule.M2_ACTIVITY_MEASURE,
        ),
        # M3 on a defaulted age, but not on all ages/15+ (ADR 0017, 0018).
        ("12.0", {}, Outcome.MISLEADING_WITHOUT_CONTEXT, MisleadingRule.M3_AGE_GROUP),
        ("6.1", {}, Outcome.MISLEADING_WITHOUT_CONTEXT, MisleadingRule.M3_AGE_GROUP),
        # M4 / M5 on defaulted sector / sex (ADR 0017).
        ("8.0", {}, Outcome.MISLEADING_WITHOUT_CONTEXT, MisleadingRule.M4_SECTOR),
        ("4.4", {}, Outcome.MISLEADING_WITHOUT_CONTEXT, MisleadingRule.M5_SEX),
        # M6a: a State/UT claim with the All India value.
        ("3.1", {}, Outcome.MISLEADING_WITHOUT_CONTEXT, MisleadingRule.M6A_NATIONAL_AS_STATE),
        # Nothing matches: CONTRADICTED (ADR 0012 step 5).
        ("9.9", {}, Outcome.CONTRADICTED, None),
        # Two stated dimensions off: CONTRADICTED, never MISLEADING (ADR 0012).
        ("9.1", {"sex": FEMALE, "sector": RURAL}, Outcome.CONTRADICTED, None),
    ],
)
def test_spec_label(value: str, stated: dict[str, Any], outcome: Outcome, rule: Any) -> None:
    result = label(value, **stated)
    assert (result.outcome, result.rule) == (outcome, rule), result.citation
    assert "ADR" in result.citation


def test_misleading_band_is_capped_at_0_3() -> None:
    # "8" against the urban 8.0 is within ±0.3; "7.6" (±0.05) and "8.4" (±0.05) are not.
    assert label("8").rule is MisleadingRule.M4_SECTOR
    assert label("7.6").outcome is Outcome.CONTRADICTED


def test_units_and_missing_framing_row() -> None:
    assert label("9.9", unit=Unit.OTHER).outcome is Outcome.CONTRADICTED  # ADR 0014 unit_mix
    assert label("9.9", unit=Unit.COUNT).outcome is Outcome.NOT_VERIFIABLE  # ADR 0014 count
    # A blank cell (no State A rural-male row... use a cut that isn't stored): F missing.
    missing = label("5.0", sex=MALE, sector=RURAL, age_group=Y29)
    assert missing.outcome is Outcome.NOT_VERIFIABLE and "F does not exist" in missing.citation


def test_a_change_with_an_unstored_baseline_is_not_verifiable() -> None:
    claim = ws.SpecClaim(
        Indicator.UR,
        "State A",
        "2025",
        Decimal("5.0"),
        Unit.PERCENT,
        Comparison.INCREASED,
        baseline_period="2024",
    )
    assert ws.spec_label(claim, STORE, BANDS).outcome is Outcome.NOT_VERIFIABLE


def test_scope_and_clarification_come_first() -> None:
    none = ws.SpecClaim(None, None, None, None, None, None, out_of_scope=True)
    assert ws.spec_label(none, STORE, BANDS).outcome is Outcome.OUT_OF_SCOPE
    vague = ws.SpecClaim(None, None, None, None, None, None, needs_clarification=True)
    assert ws.spec_label(vague, STORE, BANDS).outcome is Outcome.NEEDS_CLARIFICATION
    health = ws.SpecClaim(None, "State A", "2025", None, None, None)
    assert ws.spec_label(health, STORE, BANDS).outcome is Outcome.NOT_VERIFIABLE


def test_the_labeler_never_calls_the_engine() -> None:
    """Labels come from the ADRs: the only engine import is decide(), used to report."""
    source = SCRIPT.read_text(encoding="utf-8")
    spec_part = source.split("def spec_label(", 1)[1].split("\n# ====", 1)[0]
    assert "decide(" not in spec_part
    assert "poneglyph.verdict.framing" not in source and "poneglyph.verdict.tolerance" not in source


# --- the value pickers ------------------------------------------------------------------


def test_whole_number_rounds_halves_up() -> None:
    assert ws.whole_number(Decimal("45.7")) == Decimal(46)
    assert ws.whole_number(Decimal("45.5")) == Decimal(46)
    assert ws.whole_number(Decimal("45.4")) == Decimal(45)


def test_contradicted_candidates_are_whole_points_away() -> None:
    candidates = ws.contradicted_candidates(Decimal("3.1"))
    assert candidates[:3] == [Decimal("5.1"), Decimal("1.1"), Decimal("6.1")]
    assert all(abs(c - Decimal("3.1")) >= 2 and Decimal(0) < c < Decimal(100) for c in candidates)


def test_chatgpt_lines_are_checked_for_verdict_words() -> None:
    assert ws.chatgpt_line_is_neutral("C01 | facts: unemployment rate; place: Kerala")
    assert not ws.chatgpt_line_is_neutral("C01 | this one is MISLEADING")


# --- the committed files ----------------------------------------------------------------


def slot_rows() -> list[list[str]]:
    lines = (CLAIMS / "worksheet.md").read_text(encoding="utf-8").splitlines()
    return [line.split(" | ") for line in lines if re.match(r"^\| [A-Z_]+(-\d)? \|", line)]


def test_worksheet_has_the_22_slots_in_guide_proportions() -> None:
    rows = slot_rows()
    assert len(rows) == 22
    labels = [cells[1] for cells in rows]
    counts = {
        name: sum(lab.startswith(name) for lab in labels)
        for name in ("SUPPORTED", "CONTRADICTED", "MISLEADING", "NOT_VERIFIABLE")
    }
    assert counts == {"SUPPORTED": 8, "CONTRADICTED": 5, "MISLEADING": 3, "NOT_VERIFIABLE": 4}
    for cells in rows:  # each slot's spec label is its slot's verdict, cited from an ADR
        slot, spec, citation = cells[0].removeprefix("| "), cells[1], cells[2]
        assert spec.startswith(
            slot.rsplit("-", 1)[0].replace("MISLEADING", "MISLEADING_WITHOUT_CONTEXT")
        )
        assert "ADR" in citation


def test_every_value_used_was_reread_from_the_pdf() -> None:
    for cells in slot_rows():
        sources = cells[9]
        if sources.startswith("none"):
            continue
        for source in sources.split("<br>"):
            assert "PDF ✓" in source, source


def test_disagreements_file_matches_the_worksheet() -> None:
    text = (CLAIMS / "worksheet-disagreements.md").read_text(encoding="utf-8")
    disagreeing = [cells[0].removeprefix("| ") for cells in slot_rows() if "DISAGREES" in cells[10]]
    if disagreeing:
        assert all(f"| {slot} |" in text for slot in disagreeing)
    else:
        assert "None: decide() agreed with the spec label on all 22 slots." in text


def test_chatgpt_file_has_22_neutral_lines() -> None:
    text = (CLAIMS / "worksheet-for-chatgpt.txt").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line[:1] == "C"]
    assert len(lines) == 22
    assert all(ws.chatgpt_line_is_neutral(line) for line in lines)
    assert not any("Table" in line or "PDF" in line or "ADR" in line for line in lines)


# --- the held-out test worksheet (built with --split test) ------------------------------


def worksheet_rows(name: str) -> list[list[str]]:
    lines = (CLAIMS / name).read_text(encoding="utf-8").splitlines()
    return [line.split(" | ") for line in lines if re.match(r"^\| [A-Z_]+(-\d)? \|", line)]


def test_test_worksheet_has_the_same_22_slots_and_labels() -> None:
    dev = [(cells[0], cells[1]) for cells in worksheet_rows("worksheet.md")]
    test = [(cells[0], cells[1]) for cells in worksheet_rows("test-worksheet.md")]
    assert test == dev  # same slots, same spec labels; different facts


def test_test_worksheet_shares_no_fact_with_dev() -> None:
    def fact(cells: list[str]) -> tuple[str, str]:
        return cells[4], cells[6]  # facts to state, value

    dev = {fact(c) for c in worksheet_rows("worksheet.md")}
    test = {fact(c) for c in worksheet_rows("test-worksheet.md")}
    assert not dev & test


def test_test_chatgpt_file_uses_t_ids_and_no_verdict_words() -> None:
    lines = (CLAIMS / "test-worksheet-for-chatgpt.txt").read_text(encoding="utf-8").splitlines()
    items = [line for line in lines if re.match(r"^T\d\d \|", line)]
    assert [line[:3] for line in items] == [f"T{n:02d}" for n in range(1, 23)]
    assert all(ws.chatgpt_line_is_neutral(line) for line in items)


def test_fact_keys_tell_facts_apart() -> None:
    claim = ws.level_claim(Indicator.UR, "Kerala", Decimal("4.3"), {})
    plan = ws.Plan("SUPPORTED-1", Outcome.SUPPORTED, None, [], claim, "", [])
    same_place_other_value = ws.Plan(
        "X",
        Outcome.CONTRADICTED,
        None,
        [],
        ws.level_claim(Indicator.UR, "Kerala", Decimal("9"), {}),
        "",
        [],
    )
    other_indicator = ws.Plan(
        "X",
        Outcome.SUPPORTED,
        None,
        [],
        ws.level_claim(Indicator.WPR, "Kerala", Decimal("4.3"), {}),
        "",
        [],
    )
    assert ws.fact_keys(plan) == ws.fact_keys(same_place_other_value)  # same indicator and place
    assert not ws.fact_keys(plan) & ws.fact_keys(other_indicator)
