"""One-off: write eval/claims/dev/dev-0001..0022 from ChatGPT's worksheet sentences.

Labels, tags and the rows to cite come from eval/claims/worksheet.md (spec labels). Each evidence
row is looked up in the dev database (latest_observations via rows_for); its value must equal the
worksheet's value, or the script stops. Nothing is invented: source, table, page and period are
the stored row's own.
"""

import re
import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from poneglyph.config import get_settings
from poneglyph.db.models import Source
from poneglyph.db.observations import rows_for
from poneglyph.db.session import make_engine
from poneglyph.dimensions import Indicator

PERIOD = "January–December 2025"
OUT = Path("eval/claims/dev")
AUTHOR = "sanidhya (worksheet facts; sentence worded by ChatGPT)"

SENTENCES = {
    "C01": "Kerala's unemployment rate stood at 4.3 percent in 2025.",
    "C02": "India's labour force participation rate was 44.9 percent in 2025.",
    "C03": "Rajasthan recorded a worker population ratio of 46 percent in 2025.",
    "C04": "Gujarat's labour force participation rate reached 60.9 percent in 2025.",
    "C05": "Assam's unemployment rate under the current weekly status was 5.2 percent in 2025.",
    "C06": (
        "Tamil Nadu recorded a worker population ratio of 48.7 "
        "percent among females aged 15-59 in 2025."
    ),
    "C07": "Delhi's urban unemployment rate stood at 6.0 percent in 2025.",
    "C08": (
        "The labour force participation rate among Scheduled Tribes "
        "across India was 52.5 percent in 2025."
    ),
    "C09": "Odisha's labour force participation rate was 50.4 percent in 2025.",
    "C10": "India's unemployment rate under usual status (ps+ss) was 3.2 percent in 2025.",
    "C11": "Haryana recorded an unemployment rate of 57 per thousand in 2025.",
    "C12": "Bihar's rural male worker population ratio was 8.5 percent in 2025.",
    "C13": "India's labour force participation rate stood at 44.6 percent in 2025.",
    "C14": "Uttarakhand's unemployment rate reached 13.9 percent in 2025.",
    "C15": "Karnataka's unemployment rate under usual status (ps+ss) was 3.0 percent in 2025.",
    "C16": "Maharashtra recorded a labour force participation rate of 42.1 percent in 2025.",
    "C17": (
        "India's labour force participation rate under usual status "
        "(ps+ss) rose from 44.7 percent in 2024 to 44.9 percent in 2025."
    ),
    "C18": "Chandigarh's rural unemployment rate was 5.7 percent in 2025.",
    "C19": (
        "Himachal Pradesh recorded a labour force participation rate "
        "of 56.4 percent under usual principal status (ps only) in 2025."
    ),
    "C20": "West Bengal has one of the worst child stunting rates in India in 2025.",
    "C21": "Ketan Varmuri is a dishonest and corrupt politician.",
    "C22": "Something rose a lot there.",
}

UR, LFPR, WPR = Indicator.UR, Indicator.LFPR, Indicator.WPR
HEAD = {
    "sex": "person",
    "sector": "rural_urban",
    "activity_measure": "ps_ss",
    "age_group": "all_ages",
}


def row(ind, place, value, breakdown=None, **dims):
    """An evidence row spec: indicator, place, the worksheet's value, and the row's dimensions."""
    return {
        "ind": ind,
        "place": place,
        "value": Decimal(value),
        "breakdown": breakdown,
        **(HEAD | dims),
    }


def fields(
    metric, place, value, unit="percent", comparison="equals", period="2025", baseline=None, **dims
):
    out = {
        "metric": metric,
        "place": place,
        "period": period,
        "baseline_period": baseline,
        "comparison": comparison if value is not None or comparison != "equals" else None,
        "value": value,
        "unit": unit,
        "approximate": False,
        "sex": None,
        "sector": None,
        "activity_measure": None,
        "age_group": None,
        "group": None,
        "out_of_scope": False,
    }
    out.update(dims)
    return out


UR_M, LFPR_M, WPR_M = (
    "unemployment rate",
    "labour force participation rate",
    "worker population ratio",
)

# slot, verdict, rule, tags, expected fields, evidence rows (framing first), worksheet slot name
CLAIMS = [
    (
        "C01",
        "SUPPORTED",
        None,
        [],
        fields(UR_M, "Kerala", "4.3"),
        [row(UR, "Kerala", "4.3")],
        "SUPPORTED-1",
    ),
    (
        "C02",
        "SUPPORTED",
        None,
        [],
        fields(LFPR_M, "India", "44.9"),
        [row(LFPR, "All India", "44.9")],
        "SUPPORTED-2",
    ),
    (
        "C03",
        "SUPPORTED",
        None,
        ["rounding"],
        fields(WPR_M, "Rajasthan", "46"),
        [row(WPR, "Rajasthan", "45.7")],
        "SUPPORTED-3",
    ),
    (
        "C04",
        "SUPPORTED",
        None,
        [],
        fields(LFPR_M, "Gujarat", "60.9"),
        [row(LFPR, "Gujarat", "60.9", activity_measure="cws", age_group="15_plus")],
        "SUPPORTED-4",
    ),
    (
        "C05",
        "SUPPORTED",
        None,
        [],
        fields(UR_M, "Assam", "5.2", activity_measure="cws"),
        [row(UR, "Assam", "5.2", activity_measure="cws")],
        "SUPPORTED-5",
    ),
    (
        "C06",
        "SUPPORTED",
        None,
        [],
        fields(WPR_M, "Tamil Nadu", "48.7", sex="female", age_group="15-59"),
        [row(WPR, "Tamil Nadu", "48.7", sex="female", age_group="15-59")],
        "SUPPORTED-6",
    ),
    (
        "C07",
        "SUPPORTED",
        None,
        [],
        fields(UR_M, "Delhi", "6.0", sector="urban"),
        [row(UR, "Delhi", "6.0", sector="urban")],
        "SUPPORTED-7",
    ),
    (
        "C08",
        "SUPPORTED",
        None,
        [],
        fields(LFPR_M, "India", "52.5", group="Scheduled Tribes"),
        [row(LFPR, "All India", "52.5", breakdown="scheduled tribe")],
        "SUPPORTED-8",
    ),
    (
        "C09",
        "CONTRADICTED",
        None,
        [],
        fields(LFPR_M, "Odisha", "50.4"),
        [row(LFPR, "Odisha", "48.4")],
        "CONTRADICTED-1",
    ),
    (
        "C10",
        "CONTRADICTED",
        None,
        ["outdated"],
        fields(UR_M, "India", "3.2", activity_measure="ps_ss"),
        [row(UR, "All India", "3.1")],
        "CONTRADICTED-2",
    ),
    (
        "C11",
        "CONTRADICTED",
        None,
        ["unit_mix"],
        fields(UR_M, "Haryana", "57", unit="other"),
        [row(UR, "Haryana", "4.5")],
        "CONTRADICTED-3",
    ),
    (
        "C12",
        "CONTRADICTED",
        None,
        ["sex_mismatch", "sector_mismatch"],
        fields(WPR_M, "Bihar", "8.5", sex="male", sector="rural"),
        [row(WPR, "Bihar", "47.4", sex="male", sector="rural")],
        "CONTRADICTED-4",
    ),
    (
        "C13",
        "CONTRADICTED",
        None,
        ["state_vs_national"],
        fields(LFPR_M, "India", "44.6"),
        [row(LFPR, "All India", "44.9")],
        "CONTRADICTED-5",
    ),
    (
        "C14",
        "MISLEADING_WITHOUT_CONTEXT",
        "M3_age_group",
        ["age_group_mismatch"],
        fields(UR_M, "Uttarakhand", "13.9"),
        [row(UR, "Uttarakhand", "5.1"), row(UR, "Uttarakhand", "13.9", age_group="15-29")],
        "MISLEADING-1",
    ),
    (
        "C15",
        "MISLEADING_WITHOUT_CONTEXT",
        "M2_activity_measure",
        ["activity_measure_mismatch"],
        fields(UR_M, "Karnataka", "3.0", activity_measure="ps_ss"),
        [row(UR, "Karnataka", "2.3"), row(UR, "Karnataka", "3.0", activity_measure="cws")],
        "MISLEADING-2",
    ),
    (
        "C16",
        "MISLEADING_WITHOUT_CONTEXT",
        "M4_sector",
        ["sector_mismatch"],
        fields(LFPR_M, "Maharashtra", "42.1"),
        [row(LFPR, "Maharashtra", "47.4"), row(LFPR, "Maharashtra", "42.1", sector="urban")],
        "MISLEADING-3",
    ),
    (
        "C17",
        "NOT_VERIFIABLE",
        None,
        ["design_change"],
        fields(
            LFPR_M,
            "India",
            "44.9",
            comparison="increased",
            baseline="2024",
            activity_measure="ps_ss",
        ),
        [],
        "NOT_VERIFIABLE-1",
    ),
    (
        "C18",
        "NOT_VERIFIABLE",
        None,
        [],
        fields(UR_M, "Chandigarh", "5.7", sector="rural"),
        [],
        "NOT_VERIFIABLE-2",
    ),
    (
        "C19",
        "NOT_VERIFIABLE",
        None,
        ["definition_mismatch"],
        fields(LFPR_M, "Himachal Pradesh", "56.4", activity_measure="ps"),
        [],
        "NOT_VERIFIABLE-3",
    ),
    (
        "C20",
        "NOT_VERIFIABLE",
        None,
        [],
        fields("child stunting rate", "West Bengal", None, unit=None),
        [],
        "NOT_VERIFIABLE-4",
    ),
    (
        "C21",
        "OUT_OF_SCOPE",
        None,
        ["out_of_scope"],
        fields(None, None, None, unit=None, period=None) | {"out_of_scope": True},
        [],
        "OUT_OF_SCOPE",
    ),
    (
        "C22",
        "NEEDS_CLARIFICATION",
        None,
        ["ambiguous"],
        fields(None, None, None, unit=None, period=None, comparison="increased"),
        [],
        "NEEDS_CLARIFICATION",
    ),
]


def q(value):
    """YAML scalar: quoted strings (numbers and periods must be quoted), null, true/false."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    return (
        "'" + text.replace("'", "''") + "'"
        if (re.fullmatch(r"[\d.\-]+", text) or "'" in text or ":" in text or text[:1] in "-[{")
        else text
    )


def main() -> None:
    worksheet = Path("eval/claims/worksheet.md").read_text(encoding="utf-8")
    engine = make_engine(get_settings())
    with Session(engine) as session:
        paths = dict(session.execute(select(Source.id, Source.raw_path)).all())
        cache = {ind: rows_for(session, ind, [PERIOD]) for ind in (UR, LFPR, WPR)}
    for number, (slot, verdict, rule, tags, exp, evidence, ws_slot) in enumerate(CLAIMS, start=1):
        line = next(x for x in worksheet.splitlines() if x.startswith(f"| {ws_slot} |"))
        assert verdict in line.split("|")[2], (slot, verdict)
        refs = []
        for spec in evidence:
            found = [
                r
                for r in cache[spec["ind"]]
                if r.geography_name == spec["place"]
                and (r.breakdown_value or None) == spec["breakdown"]
                and all(str(getattr(r, d).value) == spec[d] for d in HEAD)
            ]
            assert len(found) == 1, (slot, spec, len(found))
            r = found[0]
            assert r.value == spec["value"], (slot, r.value, spec["value"])
            assert str(spec["value"]) in line, (slot, spec["value"])  # the worksheet shows it
            table = re.search(r"\((\d+(?:\.\d+)?)\)", r.report_table or "")
            refs.append(
                {
                    "source": paths[r.source_id],
                    "report_table": table.group(1) if table else None,
                    "report_page": r.report_page,
                    "place": r.geography_name,
                    "period": r.period_label,
                    "sex": spec["sex"],
                    "sector": spec["sector"],
                    "activity_measure": spec["activity_measure"],
                    "age_group": spec["age_group"],
                    "breakdown": spec["breakdown"],
                }
            )
        cid = f"dev-{number:04d}"
        out = [
            f"# Worksheet slot {ws_slot} ({slot}); spec label from eval/claims/worksheet.md.",
            f"id: {cid}",
            f"text: {q(SENTENCES[slot])}"
            if "'" not in SENTENCES[slot]
            else 'text: "' + SENTENCES[slot] + '"',
            f"expected_verdict: {verdict}",
            "expected_fields:",
        ]
        for key, value in exp.items():
            if key in ("value", "period", "baseline_period") and value is not None:
                out.append(f"  {key}: '{value}'")
            else:
                out.append(f"  {key}: {q(value)}")
        if refs:
            out.append("expected_evidence:")
            for ref in refs:
                first = True
                for key, value in ref.items():
                    quote_table = key == "report_table" and value is not None
                    text = f"'{value}'" if quote_table else q(value)
                    out.append(f"  {'- ' if first else '  '}{key}: {text}")
                    first = False
        else:
            out.append("expected_evidence: []")
        out += [
            f"expected_misleading_rule: {q(rule)}",
            f"tags: [{', '.join(tags)}]",
            "phrasing: llm_assisted",
            "constructed: worksheet",
            f"author: {AUTHOR}",
            f"notes: Worksheet {ws_slot}; facts, value and label from eval/claims/worksheet.md; "
            "sentence worded by ChatGPT from eval/claims/worksheet-for-chatgpt.txt.",
        ]
        (OUT / f"{cid}.yaml").write_text("\n".join(out) + "\n", encoding="utf-8")
        print(cid, slot, verdict, rule or "", len(refs), "rows")


if __name__ == "__main__":
    sys.exit(main())
