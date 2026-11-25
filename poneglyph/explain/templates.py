"""Template explanations: deterministic, one per outcome and reason code (P17).

Used whenever the LLM isn't called (questions, NOT_VERIFIABLE, OUT_OF_SCOPE) and as the fallback
when an LLM explanation fails verify_numbers or the checks in explain/writer.py. Every number in
a template comes from the evidence (the rows used and the claimed value), so templates always
pass verify_numbers (a test checks every reason code).
"""

from decimal import Decimal

from poneglyph.dimensions import Indicator
from poneglyph.extract.claim import ClarificationReason
from poneglyph.ingest.plfs import EXPECTED_INDICATOR_LABEL
from poneglyph.verdict.framing import describe
from poneglyph.verdict.types import MisleadingRule, ReasonCode, Row, Verdict

# Fixed response for claims about a person's character or crimes (ADR 0005, ADR 0009).
OUT_OF_SCOPE_TEXT = (
    "Poneglyph only checks claims about official statistics. It does not assess claims about "
    "a person's character or conduct, and it gives no opinions."
)
UNIT_WORDING_NOTE = (
    "The claim says 'percentage points', but this figure is a rate in percent; the number "
    "itself matches."
)
_QUESTIONS = {
    ClarificationReason.MISSING_METRIC: "Which statistic does the claim refer to?",
    ClarificationReason.MISSING_PLACE: "Which place does the claim refer to?",
    ClarificationReason.MISSING_PERIOD: "Which year or survey period does the claim refer to?",
    ClarificationReason.TOO_LONG: "The claim is too long to check; please shorten it.",
    ClarificationReason.EXTRACTION_FAILED: (
        "The claim couldn't be read reliably; please restate it with the statistic, place and "
        "period."
    ),
}
_RULE_PHRASE = {
    MisleadingRule.M2_ACTIVITY_MEASURE: "a different activity measure",
    MisleadingRule.M3_AGE_GROUP: "a different age group",
    MisleadingRule.M4_SECTOR: "a different area (rural/urban)",
    MisleadingRule.M5_SEX: "a different sex",
    MisleadingRule.M6A_NATIONAL_AS_STATE: "the whole of India, not this State/UT",
}


def indicator_name(indicator: Indicator) -> str:
    """The data's own name, e.g. "Unemployment Rate", from the API label (ADR 0027)."""
    label = EXPECTED_INDICATOR_LABEL[indicator]
    return label[label.index("(") + 1 : label.index(",")]


def _pct(value: Decimal) -> str:
    return f"{value}%"


def _where(row: Row) -> str:
    return f"{row.geography_name} ({row.period_label}, {describe(row)})"


def template_text(
    verdict: Verdict,
    claimed: Decimal | None,
    clarification: ClarificationReason | None = None,
) -> str:
    reason = verdict.reason
    rows = verdict.rows_used
    if reason is ReasonCode.OUT_OF_SCOPE:
        return OUT_OF_SCOPE_TEXT
    if reason is ReasonCode.NEEDS_CLARIFICATION:
        if clarification is None:
            return "The claim needs more detail: please give the statistic, place and period."
        return _QUESTIONS[clarification]
    simple = {
        ReasonCode.PLACE_VAGUE: "Which place does the claim refer to? It names no specific "
        "State/UT or India.",
        ReasonCode.PLACE_AMBIGUOUS: "The claim names more than one place; which one is it about?",
        ReasonCode.METRIC_AMBIGUOUS: "The claim names more than one statistic; which one is it "
        "about?",
        ReasonCode.BREAKDOWN_AMBIGUOUS: "The claim names more than one group; which one is it "
        "about?",
        ReasonCode.NO_CHECKABLE_VALUE: "The claim states no number or comparison to check.",
        ReasonCode.METRIC_NOT_MATCHED: "The stored sources don't cover this statistic, so they "
        "can't settle the claim.",
        ReasonCode.PLACE_NOT_MATCHED: "The stored sources don't cover this place, so they can't "
        "settle the claim.",
        ReasonCode.PERIOD_NOT_STORED: "The stored sources don't cover this period, so they "
        "can't settle the claim.",
        ReasonCode.FRAMING_ROW_MISSING: "The source publishes no figure for this exact group, "
        "so the stored sources can't settle the claim.",
        ReasonCode.COUNT_NOT_STORED: "The stored sources publish rates in percent, not counts "
        "of people, so they can't settle the claim.",
        ReasonCode.BASELINE_NOT_STORED: "The stored sources don't include the earlier period "
        "the claim compares with, so they can't settle the change.",
        ReasonCode.COMPARISON_UNSUPPORTED: "This kind of comparison (a ratio, a stated "
        "difference, or a ranking for India) isn't checked yet, so the claim can't be settled.",
    }
    if reason in simple:
        return simple[reason]

    f = rows[0]
    name = indicator_name(f.indicator).lower()
    if reason in (
        ReasonCode.MATCHED_FRAMING,
        ReasonCode.MATCHED_MEASURE_SEARCH,
        ReasonCode.MATCHED_AGE_15_PLUS,
        ReasonCode.UNIT_WORDING,
    ):
        matched = rows[-1]
        text = f"The published {name} for {_where(matched)} is {_pct(matched.value)}"
        text += f", which matches the claimed {claimed}." if claimed is not None else "."
        if matched is not f:
            text += (
                f" That is a different definition from the report's headline figure, "
                f"{_pct(f.value)} ({describe(f)})."
            )
        if reason is ReasonCode.UNIT_WORDING:
            text += " " + UNIT_WORDING_NOTE
        return text
    if reason is ReasonCode.RULE_FIRED:
        rule = verdict.rule
        other = rows[1]
        if rule is MisleadingRule.M1_DESIGN_CHANGE:
            return (
                f"The {name} for {f.geography_name} was {_pct(other.value)} in "
                f"{other.period_label} and {_pct(f.value)} in {f.period_label}, but the survey's "
                "sample design changed from January 2025, so the two figures aren't directly "
                "comparable."
            )
        phrase = _RULE_PHRASE.get(rule, "a different group") if rule else "a different group"
        return (
            f"The claimed {claimed} is not the {name} for {_where(f)}, which is "
            f"{_pct(f.value)}. It matches the figure for {phrase}: {_where(other)}, "
            f"{_pct(other.value)}."
        )
    if reason in (ReasonCode.COMPARISON_HOLDS, ReasonCode.COMPARISON_FAILS):
        holds = reason is ReasonCode.COMPARISON_HOLDS
        if len(rows) == 2:
            other = rows[1]
            return (
                f"The {name} is {_pct(f.value)} for {_where(f)} and {_pct(other.value)} for "
                f"{_where(other)}, so the comparison in the claim "
                f"{'holds' if holds else 'does not hold'}."
            )
        return (
            f"The published {name} for {_where(f)} is {_pct(f.value)}, so the claimed "
            f"comparison with {claimed} {'holds' if holds else 'does not hold'}."
        )
    if reason in (ReasonCode.RANK_HOLDS, ReasonCode.RANK_FAILS):
        if reason is ReasonCode.RANK_HOLDS:
            return (
                f"Among the States/UTs, {f.geography_name} has the claimed rank, at "
                f"{_pct(f.value)} ({f.period_label}, {describe(f)})."
            )
        top = rows[1]
        return (
            f"{f.geography_name} is at {_pct(f.value)}, but {top.geography_name} is at "
            f"{_pct(top.value)} ({top.period_label}, {describe(top)}), so the claimed rank "
            "does not hold."
        )
    if reason is ReasonCode.UNIT_MIX:
        return (
            f"The {name} is published as a percentage, and the figure for {_where(f)} is "
            f"{_pct(f.value)}; the claim's number and unit don't match it."
        )
    # NO_MATCH
    claimed_part = f", not the claimed {claimed}" if claimed is not None else ""
    return f"The published {name} for {_where(f)} is {_pct(f.value)}{claimed_part}."
