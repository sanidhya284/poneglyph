"""How often would ADR 0012's misleading rules fire by pure chance on PLFS data?

For every PLFS observation, count the observations that differ from it in exactly one
dimension (per rule M2..M6b) and whose value is within the tolerance of its value. A rule
whose neighbours often match by chance would call correct claims "misleading".

Reads the committed PLFS API JSON files directly (there is no observations table yet),
and writes a markdown report.

Usage:
    uv run python scripts/chance_match.py [--tolerance 0.1] [--out PATH]
    (default --out: docs/datasets/plfs-chance-match.md)
"""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

INPUT_FILES = {
    "LFPR": Path("data/raw/plfs/plfs_2025_annual_lfpr.json"),
    "WPR": Path("data/raw/plfs/plfs_2025_annual_wpr.json"),
    "UR": Path("data/raw/plfs/plfs_2025_annual_ur.json"),
}
ALL_INDIA = "All India"
# Fields that identify one observation (besides the indicator).
KEY_FIELDS = (
    "state",
    "gender",
    "sector",
    "AgeGroup",
    "weekly_status",
    "religion",
    "socialGroup",
    "General_Education",
)
# Rules that compare against a neighbour differing only in this field.
DIMENSION_RULES = {
    "M2_activity_measure": "weekly_status",
    "M3_age_group": "AgeGroup",
    "M4_sector": "sector",
    "M5_sex": "gender",
}
THRESHOLD_PERCENT = 20  # ADR 0012: above this, a rule needs an exact match or is disabled


@dataclass(frozen=True)
class Observation:
    indicator: str
    key: tuple[str | None, ...]  # values of KEY_FIELDS, in order
    value: Decimal

    def get(self, name: str) -> str | None:
        return self.key[KEY_FIELDS.index(name)]

    @property
    def is_core(self) -> bool:
        """Core slice = no religion / social group / education breakdown."""
        return all(self.get(f) is None for f in ("religion", "socialGroup", "General_Education"))


@dataclass
class RuleResult:
    """Counts for one rule over the observations where it can apply."""

    applicable: int = 0  # observations with at least one neighbour for this rule
    within_tolerance: int = 0  # ... with at least one neighbour within tolerance
    exact: int = 0  # ... with at least one neighbour with exactly the same value
    exactly_one: int = 0  # M6b only: exactly one neighbour within tolerance
    # Which (indicator, own value of the field, neighbour's value) pairs match most often.
    pairs: Counter[tuple[str, str, str]] = field(default_factory=Counter)

    def share(self, count: int) -> str:
        if self.applicable == 0:
            return "n/a"
        return f"{Decimal(100 * count) / Decimal(self.applicable):.1f}%"


def load_observations() -> list[Observation]:
    observations: list[Observation] = []
    for indicator, path in INPUT_FILES.items():
        records = json.loads(path.read_text(encoding="utf-8"))["data"]
        for record in records:
            key = tuple(record[f] for f in KEY_FIELDS)
            observations.append(Observation(indicator, key, Decimal(record["value"])))
    return observations


def key_without(obs: Observation, name: str) -> tuple[str, tuple[str | None, ...]]:
    """Grouping key: everything except the field `name`."""
    index = KEY_FIELDS.index(name)
    return obs.indicator, obs.key[:index] + obs.key[index + 1 :]


def count_dimension_rule(
    observations: list[Observation], name: str, tolerance: Decimal
) -> RuleResult:
    groups: dict[tuple[str, tuple[str | None, ...]], list[Observation]] = defaultdict(list)
    for obs in observations:
        groups[key_without(obs, name)].append(obs)
    result = RuleResult()
    for members in groups.values():
        if len(members) < 2:
            continue
        for obs in members:
            others = [o for o in members if o is not obs]
            result.applicable += 1
            close = [o for o in others if abs(o.value - obs.value) <= tolerance]
            if close:
                result.within_tolerance += 1
            for o in close:
                result.pairs[(obs.indicator, str(obs.get(name)), str(o.get(name)))] += 1
            if any(o.value == obs.value for o in others):
                result.exact += 1
    return result


def count_geography_rules(
    observations: list[Observation], tolerance: Decimal
) -> tuple[RuleResult, RuleResult]:
    """M6a: state value vs the All India value. M6b: All India value vs every state value."""
    groups: dict[tuple[str, tuple[str | None, ...]], list[Observation]] = defaultdict(list)
    for obs in observations:
        groups[key_without(obs, "state")].append(obs)
    m6a, m6b = RuleResult(), RuleResult()
    for members in groups.values():
        national = [o for o in members if o.get("state") == ALL_INDIA]
        states = [o for o in members if o.get("state") != ALL_INDIA]
        if not national or not states:
            continue
        india = national[0]
        for state_obs in states:
            m6a.applicable += 1
            if abs(state_obs.value - india.value) <= tolerance:
                m6a.within_tolerance += 1
            if state_obs.value == india.value:
                m6a.exact += 1
        m6b.applicable += 1
        close = [s for s in states if abs(s.value - india.value) <= tolerance]
        if close:
            m6b.within_tolerance += 1
        if len(close) == 1:
            m6b.exactly_one += 1
        if any(s.value == india.value for s in states):
            m6b.exact += 1
    return m6a, m6b


def compute(observations: list[Observation], tolerance: Decimal) -> dict[str, RuleResult]:
    results = {
        rule: count_dimension_rule(observations, name, tolerance)
        for rule, name in DIMENSION_RULES.items()
    }
    results["M6a_national_as_state"], results["M6b_state_as_national"] = count_geography_rules(
        observations, tolerance
    )
    return results


def verdict_for(result: RuleResult) -> str:
    """Apply ADR 0012's threshold: tolerance OK, exact-only, or disabled."""
    if result.applicable == 0:
        return "n/a"
    limit = Decimal(THRESHOLD_PERCENT) * result.applicable / 100
    if result.within_tolerance <= limit:
        return "keep (tolerance)"
    if result.exact <= limit:
        return "exact match only"
    return "disabled in v1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def render(
    all_results: dict[str, RuleResult],
    core_results: dict[str, RuleResult],
    tolerance: Decimal,
    observation_count: int,
) -> str:
    lines = [
        "# PLFS 2025: chance-match rates for ADR 0012's misleading rules",
        "",
        f"Generated by `uv run python scripts/chance_match.py --tolerance {tolerance}` "
        f"on {date.today().isoformat()}.",
        "",
        "- **Inputs:** the committed PLFS API JSON files (there is no observations table yet, "
        "so values are read straight from the files):",
    ]
    for indicator, path in INPUT_FILES.items():
        lines.append(f"  - {indicator}: `{path}` (sha256 `{sha256(path)}`)")
    lines += [
        f"- **Observations:** {observation_count} (one per API record).",
        f"- **Tolerance:** ±{tolerance} percentage points, inclusive. **Provisional:** ADR 0014 "
        "(verdict tolerance) does not exist yet.",
        "- **Method:** for each observation, the neighbours for a rule are the observations "
        "of the same indicator that differ in exactly that one dimension. M6a compares a "
        "State/UT value with the All India value; M6b compares the All India value with every "
        "State/UT value. 'Applicable' counts observations that have at least one neighbour.",
        f"- **Threshold (ADR 0012):** a rule whose within-tolerance share is above "
        f"{THRESHOLD_PERCENT}% must use an exact match at published precision. If the exact "
        "share is also above it, the rule is disabled in v1.",
        "",
        "## All slices",
        "",
        "| Rule | Applicable | ≥1 within tolerance | ≥1 exact match | Exactly one within "
        "tolerance (M6b) | Threshold outcome |",
        "|---|---|---|---|---|---|",
    ]
    for rule, r in all_results.items():
        one = r.share(r.exactly_one) if rule.startswith("M6b") else "–"
        lines.append(
            f"| {rule} | {r.applicable} | {r.within_tolerance} ({r.share(r.within_tolerance)}) "
            f"| {r.exact} ({r.share(r.exact)}) | {one} | {verdict_for(r)} |"
        )
    lines += [
        "",
        "## Core slice only (no religion, social-group or education breakdown)",
        "",
        "The education slice has many small values, including published 0.0 "
        "(`docs/datasets/plfs.md`), which match each other often. This table shows the "
        "rules without it.",
        "",
        "| Rule | Applicable | ≥1 within tolerance | ≥1 exact match | Threshold outcome |",
        "|---|---|---|---|---|",
    ]
    for rule, r in core_results.items():
        lines.append(
            f"| {rule} | {r.applicable} | {r.within_tolerance} ({r.share(r.within_tolerance)}) "
            f"| {r.exact} ({r.share(r.exact)}) | {verdict_for(r)} |"
        )
    lines += [
        "",
        "## What drives the matches (all slices, rules M2–M5)",
        "",
        "Top 3 (indicator, own value, neighbour value) pairs by number of within-tolerance "
        "neighbour matches. A pair whose values are usually *identical* is structural, not "
        "chance: a claim matching the neighbour then also matches the framing row and is "
        "SUPPORTED before any misleading rule is tried (ADR 0012 order).",
        "",
        "| Rule | Pair (indicator: own → neighbour) | Within-tolerance pair matches |",
        "|---|---|---|",
    ]
    for rule in DIMENSION_RULES:
        for (indicator, own, other), n in all_results[rule].pairs.most_common(3):
            lines.append(f"| {rule} | {indicator}: {own} → {other} | {n} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tolerance", type=Decimal, default=Decimal("0.1"))
    parser.add_argument("--out", type=Path, default=Path("docs/datasets/plfs-chance-match.md"))
    args = parser.parse_args(argv)

    observations = load_observations()
    core = [o for o in observations if o.is_core]
    report = render(
        compute(observations, args.tolerance),
        compute(core, args.tolerance),
        args.tolerance,
        len(observations),
    )
    args.out.write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
