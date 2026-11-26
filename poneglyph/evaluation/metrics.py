"""Eval metrics (P18, ADR 0006, ADR 0031). Pure functions over per-claim results.

Every metric is computed over all claims, then per `phrasing` (human, llm_assisted) and per
`constructed` (worksheet, hand_written, friend_written, and unspecified for claim files without
the field), so worksheet-built claims are never mixed into the numbers for blind ones. Values
are plain ints and strings (Decimals formatted to 4 places), so two runs over the same results
serialise identically.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from poneglyph.evaluation.claim_file import Constructed, Phrasing
from poneglyph.verdict.types import Outcome

OUTCOMES = [outcome.value for outcome in Outcome]
UNSPECIFIED = "unspecified"  # a claim file without `constructed`
PHRASING_GROUPS = (Phrasing.HUMAN.value, Phrasing.LLM_ASSISTED.value)
CONSTRUCTED_VALUES = (*(c.value for c in Constructed), UNSPECIFIED)
CONSTRUCTED_PREFIX = "constructed: "
GROUPS = (
    "overall",
    *PHRASING_GROUPS,
    *(CONSTRUCTED_PREFIX + value for value in CONSTRUCTED_VALUES),
)
WITH_EVIDENCE = {
    Outcome.SUPPORTED.value,
    Outcome.CONTRADICTED.value,
    Outcome.MISLEADING_WITHOUT_CONTEXT.value,
}
FOUR_PLACES = Decimal("0.0001")


@dataclass(frozen=True)
class ClaimResult:
    """What one claim produced, next to what was expected."""

    id: str
    phrasing: str
    expected: str
    actual: str
    reason: str
    expected_rule: str | None
    actual_rule: str | None
    fields: dict[str, bool]  # field name -> extracted value matched the expected one
    citation_correct: bool | None  # None when the expected outcome has no evidence
    explanation_source: str
    latency_ms: int  # recorded model latency (deterministic in replay)
    tokens_in: int
    tokens_out: int
    neurons: Decimal | None
    cost_usd: Decimal
    constructed: str = UNSPECIFIED  # worksheet | hand_written | friend_written | unspecified


def ratio(numerator: int, denominator: int) -> str:
    if denominator == 0:
        return "n/a"
    value = (Decimal(numerator) / Decimal(denominator)).quantize(FOUR_PLACES, ROUND_HALF_EVEN)
    return str(value)


def percentile(values: Sequence[int], pct: int) -> int | None:
    """Nearest-rank percentile of integers (deterministic, no interpolation)."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, -(-pct * len(ordered) // 100))  # ceil(pct/100 * n)
    return ordered[rank - 1]


def confusion(results: Sequence[ClaimResult]) -> dict[str, dict[str, int]]:
    """expected -> actual -> count, over all six outcomes."""
    matrix = {e: dict.fromkeys(OUTCOMES, 0) for e in OUTCOMES}
    for r in results:
        matrix[r.expected][r.actual] += 1
    return matrix


def per_class(results: Sequence[ClaimResult]) -> dict[str, dict[str, Any]]:
    table: dict[str, dict[str, Any]] = {}
    for outcome in OUTCOMES:
        tp = sum(1 for r in results if r.expected == outcome and r.actual == outcome)
        fp = sum(1 for r in results if r.expected != outcome and r.actual == outcome)
        fn = sum(1 for r in results if r.expected == outcome and r.actual != outcome)
        table[outcome] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": ratio(tp, tp + fp),
            "recall": ratio(tp, tp + fn),
        }
    return table


def group_metrics(results: Sequence[ClaimResult]) -> dict[str, Any]:
    n = len(results)
    correct = sum(1 for r in results if r.expected == r.actual)
    classes = per_class(results)
    field_names = sorted({name for r in results for name in r.fields})
    fields = {
        name: {
            "correct": sum(1 for r in results if r.fields.get(name)),
            "n": n,
            "accuracy": ratio(sum(1 for r in results if r.fields.get(name)), n),
        }
        for name in field_names
    }
    cited = [r for r in results if r.citation_correct is not None]
    misleading = [r for r in results if r.expected == Outcome.MISLEADING_WITHOUT_CONTEXT.value]
    rule_ok = sum(
        1
        for r in misleading
        if r.actual == r.expected and r.actual_rule is not None and r.actual_rule == r.expected_rule
    )
    # Verdicts with rows are the ones the LLM explains; a template there means a fallback.
    explained = [r for r in results if r.actual in WITH_EVIDENCE]
    fallback = sum(1 for r in explained if r.explanation_source == "template")
    latencies = [r.latency_ms for r in results]
    neurons = [r.neurons for r in results if r.neurons is not None]
    total_neurons = sum(neurons, Decimal(0))
    total_cost = sum((r.cost_usd for r in results), Decimal(0))
    return {
        "n": n,
        "verdict_accuracy": {"correct": correct, "n": n, "accuracy": ratio(correct, n)},
        "confusion": confusion(results),
        "per_class": classes,
        "not_verifiable_recall": classes[Outcome.NOT_VERIFIABLE.value]["recall"],
        "fields": fields,
        "citations": {
            "correct": sum(1 for r in cited if r.citation_correct),
            "n": len(cited),
            "accuracy": ratio(sum(1 for r in cited if r.citation_correct), len(cited)),
        },
        "misleading_rule": {
            "correct": rule_ok,
            "n": len(misleading),
            "accuracy": ratio(rule_ok, len(misleading)),
        },
        "explanation_template_fallback": {
            "count": fallback,
            "n": len(explained),
            "rate": ratio(fallback, len(explained)),
        },
        "latency_ms": {"p50": percentile(latencies, 50), "p95": percentile(latencies, 95)},
        "neurons": {
            "total": str(total_neurons.quantize(FOUR_PLACES)),
            "per_claim": ratio_decimal(total_neurons, len(neurons)),
        },
        "cost_usd": {
            "total": str(total_cost.quantize(Decimal("0.000001"))),
            "per_claim": ratio_decimal(total_cost, n, Decimal("0.000001")),
        },
    }


def ratio_decimal(total: Decimal, n: int, places: Decimal = FOUR_PLACES) -> str:
    if n == 0:
        return "n/a"
    return str((total / n).quantize(places, ROUND_HALF_EVEN))


def in_group(result: ClaimResult, group: str) -> bool:
    if group == "overall":
        return True
    if group.startswith(CONSTRUCTED_PREFIX):
        return result.constructed == group.removeprefix(CONSTRUCTED_PREFIX)
    return result.phrasing == group


def all_metrics(results: Sequence[ClaimResult]) -> dict[str, Any]:
    """Every metric, overall, per phrasing and per constructed (every group always present)."""
    return {group: group_metrics([r for r in results if in_group(r, group)]) for group in GROUPS}
