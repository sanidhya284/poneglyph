"""The eval gate's flip comparison (P20): pure functions over hand-made baselines."""

from typing import Any

from poneglyph.evaluation.baseline import baseline_flips, baseline_from_report


def claim(outcome: str = "SUPPORTED", **changes: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "outcome": outcome,
        "reason": "MATCH",
        "rule": None,
        "citation_correct": True,
    }
    entry.update(changes)
    return entry


def baseline(claims: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {"claims": claims}


def test_identical_runs_have_no_flips() -> None:
    same = baseline({"syn-0001": claim(), "syn-0002": claim("NOT_VERIFIABLE")})
    assert baseline_flips(same, same) == []


def test_each_field_flip_is_reported() -> None:
    old = baseline({"syn-0001": claim()})
    for field, value in (
        ("outcome", "CONTRADICTED"),
        ("reason", "OTHER"),
        ("rule", "M3_age_group"),
        ("citation_correct", False),
    ):
        new = baseline({"syn-0001": claim(**{field: value})})
        [line] = baseline_flips(old, new)
        assert line.startswith(f"syn-0001: {field} ") and line.endswith(f"-> {value}")


def test_added_and_removed_claims_are_reported() -> None:
    old = baseline({"syn-0001": claim(), "syn-0002": claim()})
    new = baseline({"syn-0001": claim(), "syn-0003": claim()})
    assert baseline_flips(old, new) == [
        "syn-0002: in the baseline but not run",
        "syn-0003: run but not in the baseline",
    ]


def test_baseline_from_report_keeps_only_flip_fields_and_context() -> None:
    report = {
        "run": {
            "claims": "synthetic-eval",
            "extractor": "llm",
            "provider": "cloudflare",
            "model": "m",
            "prompt_versions": {"extract": "extract-v2", "explain": "explain-v2"},
            "git_sha": "abc",
        },
        "claims": [
            {
                "id": "syn-0001",
                "actual": "SUPPORTED",
                "reason": "MATCH",
                "actual_rule": None,
                "citation_correct": True,
                "latency_ms": 900,
            }
        ],
    }
    result = baseline_from_report(report)
    assert "git_sha" not in result
    assert result["claims"] == {"syn-0001": claim()}
