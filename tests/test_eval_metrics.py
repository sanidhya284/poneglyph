"""Eval metrics (P18): pure computations over hand-made results."""

from decimal import Decimal

from poneglyph.evaluation.metrics import (
    ClaimResult,
    all_metrics,
    confusion,
    per_class,
    percentile,
    ratio,
)


def result(
    expected: str,
    actual: str,
    phrasing: str = "human",
    citation: bool | None = None,
    latency: int = 100,
    rule: tuple[str | None, str | None] = (None, None),
    source: str = "llm",
    constructed: str = "unspecified",
) -> ClaimResult:
    return ClaimResult(
        id="x",
        phrasing=phrasing,
        expected=expected,
        actual=actual,
        reason="r",
        expected_rule=rule[0],
        actual_rule=rule[1],
        fields={"metric": expected == actual, "place": True},
        citation_correct=citation,
        explanation_source=source,
        latency_ms=latency,
        tokens_in=10,
        tokens_out=5,
        neurons=Decimal("10.5"),
        cost_usd=Decimal(0),
        constructed=constructed,
    )


S, C, M, N = "SUPPORTED", "CONTRADICTED", "MISLEADING_WITHOUT_CONTEXT", "NOT_VERIFIABLE"
RESULTS = [
    result(S, S, citation=True),
    result(S, C, citation=False, phrasing="llm_assisted"),
    result(C, C, citation=True, phrasing="llm_assisted"),
    result(N, N),
    result(N, S, phrasing="llm_assisted", source="template"),
    result(M, M, citation=True, rule=("M3_age_group", "M3_age_group")),
]


def test_confusion_counts_expected_by_actual() -> None:
    matrix = confusion(RESULTS)
    assert matrix[S][S] == 1 and matrix[S][C] == 1 and matrix[N][S] == 1
    assert sum(sum(row.values()) for row in matrix.values()) == len(RESULTS)


def test_per_class_has_raw_counts_and_na_for_zero_division() -> None:
    classes = per_class(RESULTS)
    assert classes[S] == {"tp": 1, "fp": 1, "fn": 1, "precision": "0.5000", "recall": "0.5000"}
    assert classes[N]["recall"] == "0.5000"
    assert classes["OUT_OF_SCOPE"]["precision"] == "n/a"


CONSTRUCTED_GROUPS = {
    "constructed: worksheet",
    "constructed: hand_written",
    "constructed: friend_written",
    "constructed: unspecified",
}


def test_every_metric_is_split_by_phrasing() -> None:
    metrics = all_metrics(RESULTS)
    assert set(metrics) == {"overall", "human", "llm_assisted"} | CONSTRUCTED_GROUPS
    assert metrics["overall"]["n"] == 6
    assert metrics["human"]["n"] == 3 and metrics["llm_assisted"]["n"] == 3
    assert metrics["human"]["verdict_accuracy"] == {"correct": 3, "n": 3, "accuracy": "1.0000"}
    assert metrics["llm_assisted"]["verdict_accuracy"]["correct"] == 1


def test_citations_rules_fallbacks_and_neurons() -> None:
    overall = all_metrics(RESULTS)["overall"]
    assert overall["citations"] == {"correct": 3, "n": 4, "accuracy": "0.7500"}
    assert overall["misleading_rule"] == {"correct": 1, "n": 1, "accuracy": "1.0000"}
    # Fallback: a template explanation on a verdict that has rows (the N→S claim).
    assert overall["explanation_template_fallback"]["count"] == 1
    assert overall["neurons"] == {"total": "63.0000", "per_claim": "10.5000"}
    assert overall["fields"]["place"]["accuracy"] == "1.0000"


def test_percentile_is_nearest_rank() -> None:
    assert percentile([], 50) is None
    assert percentile([5], 95) == 5
    assert percentile(list(range(1, 101)), 50) == 50
    assert percentile(list(range(1, 101)), 95) == 95
    assert percentile([10, 20, 30], 50) == 20


def test_ratio_formatting() -> None:
    assert ratio(1, 3) == "0.3333" and ratio(0, 0) == "n/a"


def test_every_metric_is_split_by_constructed() -> None:
    """Worksheet-built, hand-written and friend-written claims are reported apart; a claim
    file without `constructed` counts as unspecified."""
    results = [
        result(S, S, citation=True, constructed="worksheet"),
        result(S, C, citation=False, constructed="worksheet"),
        result(N, N, constructed="friend_written"),
        result(C, C, citation=True),  # no constructed field
    ]
    metrics = all_metrics(results)
    assert metrics["constructed: worksheet"]["verdict_accuracy"] == {
        "correct": 1,
        "n": 2,
        "accuracy": "0.5000",
    }
    assert metrics["constructed: friend_written"]["n"] == 1
    assert metrics["constructed: hand_written"]["n"] == 0
    assert metrics["constructed: unspecified"]["n"] == 1
    # every group has every metric, even when empty
    keys = set(metrics["overall"])
    assert all(set(group) == keys for group in metrics.values())
