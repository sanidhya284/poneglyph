"""The CI eval gate's baseline (P20, ADR 0033): what each claim produced, and what flipped.

A baseline is a small JSON file per claim set under eval/baselines/. For every claim it keeps
the four things whose change counts as a flip: the outcome, the reason code, the misleading
rule and whether the citation was correct. It holds no git SHA and no dates, so it only
changes when results do. `make eval-baseline` rewrites it; the gate test compares against it.
"""

import json
from pathlib import Path
from typing import Any

# The fields whose change fails the gate, in the order they're reported.
FLIP_FIELDS = ("outcome", "reason", "rule", "citation_correct")

BASELINES_DIR = Path("eval/baselines")


def baseline_from_report(report: dict[str, Any]) -> dict[str, Any]:
    """The baseline for one harness report: run context plus per-claim flip fields."""
    run = report["run"]
    claims: dict[str, dict[str, Any]] = {}
    for claim in report["claims"]:
        claims[claim["id"]] = {
            "outcome": claim["actual"],
            "reason": claim["reason"],
            "rule": claim["actual_rule"],
            "citation_correct": claim["citation_correct"],
        }
    return {
        "claims_set": run["claims"],
        "extractor": run["extractor"],
        "provider": run["provider"],
        "model": run["model"],
        "prompt_versions": run["prompt_versions"],
        "claims": claims,
    }


def baseline_flips(baseline: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """One line per difference between two baselines; empty means the gate passes."""
    lines: list[str] = []
    old_claims: dict[str, dict[str, Any]] = baseline["claims"]
    new_claims: dict[str, dict[str, Any]] = current["claims"]
    for claim_id in sorted(old_claims.keys() | new_claims.keys()):
        if claim_id not in new_claims:
            lines.append(f"{claim_id}: in the baseline but not run")
            continue
        if claim_id not in old_claims:
            lines.append(f"{claim_id}: run but not in the baseline")
            continue
        for field in FLIP_FIELDS:
            old = old_claims[claim_id].get(field)
            new = new_claims[claim_id].get(field)
            if old != new:
                lines.append(f"{claim_id}: {field} {old} -> {new}")
    return lines


def write_baseline(path: Path, baseline: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(baseline, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_baseline(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data
