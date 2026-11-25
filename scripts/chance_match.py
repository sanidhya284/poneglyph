"""Chance-match checks for ADR 0012/0016/0017/0018's verdict rules on PLFS data.

Reads the committed PLFS API JSON files directly (there is no observations table yet)
and writes a markdown report with three sections:

1. Misleading rules M2..M6b (ADR 0016 metric). For every observation F (the cut a claim
   states), simulate wrong claim values v = F + offset, for every offset in OFFSETS
   (all beyond the tolerance, so v never matches F). A rule fires by chance when v is
   within tolerance of a cut one dimension away from F. Cuts published with the same value
   as F can never fire (v misses both), so they are excluded automatically.
2. The superseded ADR 0012 metric (pairs of neighbours within tolerance of each other),
   kept for before/after comparison.
3. False SUPPORTED under the unstated-dimension search (ADR 0016): for a claim that states
   no dimension, simulate v = headline-default value + offset and count how often v is
   within tolerance of an alternative definition. Two searches are compared: one unstated
   dimension varied at a time (ADR 0016), and every combination (the 72-definition search
   of ADR 0012), plus the activity-measure-only search (ADR 0017).
4. Misleading rules M3/M4/M5 firing on *defaulted* dimensions (ADR 0017): same simulated
   claims as section 3, excluding those the activity-measure search makes SUPPORTED.
5. The same for ADR 0018, where an unstated age group accepts all ages or 15 years and above.
7. Split bands (ADR 0029): false SUPPORTED by claim precision. Integer-precision claims are
   simulated as whole numbers that miss the headline default by more than their band; one-
   decimal claims as one-decimal values. SUPPORTED bands: half a unit of the claim's precision
   capped at 0.5 (split) vs capped at 0.3 (ADR 0014 single cap).
6. Hedged claims (ADR 0014): false SUPPORTED when a hedged claim's value misses the headline
   default by more than its hedge band but lands within the band of an accepted alternative,
   for the chosen band rule min(0.5 pp, 5% of the value) and the other settings measured.

Usage:
    uv run python scripts/chance_match.py [--tolerance 0.1] [--offset-from 0.2] [--out PATH]
    (default --out: docs/datasets/plfs-chance-match.md)
"""

import argparse
import hashlib
import itertools
import json
from collections import Counter, defaultdict
from collections.abc import Callable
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
DIMENSION_RULES = {
    "M2_activity_measure": "weekly_status",
    "M3_age_group": "AgeGroup",
    "M4_sector": "sector",
    "M5_sex": "gender",
}
THRESHOLD_PERCENT = 20  # ADR 0012/0016: above this, a rule needs an exact match or is disabled


# Wrong-claim offsets in percentage points: 19 steps of 0.1 starting just beyond the tolerance
# (at the default tolerance of 0.1: +-0.2 to +-2.0), so a simulated value never matches its
# own cut. `--offset-from` overrides the start (P16, ADR 0014).
def make_offsets(start: Decimal) -> list[Decimal]:
    return [sign * (start + Decimal(step) / 10) for step in range(19) for sign in (1, -1)]


OFFSETS = make_offsets(Decimal("0.2"))
# ADR 0014 hedge band for approximate claims: min(HEDGE_BAND_PP, HEDGE_REL x published value).
HEDGE_BAND_PP = Decimal("0.5")
HEDGE_REL = Decimal("0.05")
MIN_VALUE, MAX_VALUE = Decimal(0), Decimal(100)  # all three indicators are percentages

# Headline default (docs/datasets/plfs.md, "Headline definition"), as API field values.
DEFAULT = {
    "weekly_status": "PS+SS",
    "AgeGroup": "All ages",
    "gender": "person",
    "sector": "rural + urban",
}
# Alternatives per dimension, in the fixed order ADR 0016 uses to report a match.
ALTERNATIVES = {
    "weekly_status": ["CWS"],
    "AgeGroup": ["15 years and above", "15-59 years", "15-29 years"],
    "gender": ["female", "male"],
    "sector": ["urban", "rural"],
}

# ADR 0018: ages accepted for an unstated age group (report headline, press-release headline).
ACCEPTED_AGES_WHEN_UNSTATED = ["All ages", "15 years and above"]
ACCEPTED_MEASURES_WHEN_UNSTATED = ["PS+SS", "CWS"]

# ADR 0017: rules that fire on a defaulted (unstated) dimension as well as a stated one.
DEFAULTED_RULES = {"M3_age_group": "AgeGroup", "M4_sector": "sector", "M5_sex": "gender"}

Key = tuple[str | None, ...]


@dataclass(frozen=True)
class Observation:
    indicator: str
    key: Key
    value: Decimal

    def get(self, name: str) -> str | None:
        return self.key[KEY_FIELDS.index(name)]

    @property
    def is_core(self) -> bool:
        """Core slice = no religion / social group / education breakdown."""
        return all(self.get(f) is None for f in ("religion", "socialGroup", "General_Education"))


@dataclass
class TrialResult:
    """ADR 0016 metric: simulated wrong values for each stated cut."""

    cuts: int = 0  # stated cuts that have at least one neighbour for the rule
    trials: int = 0  # (cut, offset) pairs with the value in range
    fired: int = 0  # trials where the rule's firing condition held within tolerance
    fired_exact: int = 0  # ... with exact equality instead of tolerance
    pairs: Counter[tuple[str, str, str]] = field(default_factory=Counter)

    def share(self, count: int) -> str:
        return "n/a" if self.trials == 0 else f"{Decimal(100 * count) / self.trials:.1f}%"


@dataclass
class PairResult:
    """Superseded ADR 0012 metric: observations with a neighbour within tolerance."""

    applicable: int = 0
    within_tolerance: int = 0
    exact: int = 0

    def share(self, count: int) -> str:
        return "n/a" if self.applicable == 0 else f"{Decimal(100 * count) / self.applicable:.1f}%"


def load_observations() -> list[Observation]:
    observations: list[Observation] = []
    for indicator, path in INPUT_FILES.items():
        for record in json.loads(path.read_text(encoding="utf-8"))["data"]:
            key = tuple(record[f] for f in KEY_FIELDS)
            observations.append(Observation(indicator, key, Decimal(record["value"])))
    return observations


def key_without(obs: Observation, name: str) -> tuple[str, Key]:
    index = KEY_FIELDS.index(name)
    return obs.indicator, obs.key[:index] + obs.key[index + 1 :]


def group_by_all_but(observations: list[Observation], name: str) -> list[list[Observation]]:
    groups: dict[tuple[str, Key], list[Observation]] = defaultdict(list)
    for obs in observations:
        groups[key_without(obs, name)].append(obs)
    return list(groups.values())


def trial_values(value: Decimal) -> list[Decimal]:
    """Simulated wrong claim values around a published value, kept within 0..100."""
    return [value + o for o in OFFSETS if MIN_VALUE <= value + o <= MAX_VALUE]


def within(a: Decimal, b: Decimal, tolerance: Decimal) -> bool:
    return abs(a - b) <= tolerance


def dimension_rule_trials(
    observations: list[Observation], name: str, tolerance: Decimal
) -> TrialResult:
    """Rules M2..M5: v misses the stated cut F and hits a cut differing only in `name`."""
    result = TrialResult()
    for members in group_by_all_but(observations, name):
        if len(members) < 2:
            continue
        for stated in members:
            neighbours = [o for o in members if o is not stated]
            result.cuts += 1
            for v in trial_values(stated.value):
                result.trials += 1
                hits = [n for n in neighbours if within(v, n.value, tolerance)]
                if hits:
                    result.fired += 1
                    for n in hits:
                        result.pairs[
                            (stated.indicator, str(stated.get(name)), str(n.get(name)))
                        ] += 1
                if any(v == n.value for n in neighbours):
                    result.fired_exact += 1
    return result


def geography_trials(
    observations: list[Observation], tolerance: Decimal
) -> tuple[TrialResult, TrialResult]:
    """M6a: state cut, v hits All India. M6b: All India cut, v hits exactly one State/UT."""
    m6a, m6b = TrialResult(), TrialResult()
    for members in group_by_all_but(observations, "state"):
        national = [o for o in members if o.get("state") == ALL_INDIA]
        states = [o for o in members if o.get("state") != ALL_INDIA]
        if not national or not states:
            continue
        india = national[0]
        for state_obs in states:
            m6a.cuts += 1
            for v in trial_values(state_obs.value):
                m6a.trials += 1
                m6a.fired += within(v, india.value, tolerance)
                m6a.fired_exact += v == india.value
        m6b.cuts += 1
        for v in trial_values(india.value):
            m6b.trials += 1
            m6b.fired += sum(within(v, s.value, tolerance) for s in states) == 1
            m6b.fired_exact += sum(v == s.value for s in states) == 1
    return m6a, m6b


def trial_results(observations: list[Observation], tolerance: Decimal) -> dict[str, TrialResult]:
    results = {
        rule: dimension_rule_trials(observations, name, tolerance)
        for rule, name in DIMENSION_RULES.items()
    }
    results["M6a_national_as_state"], results["M6b_state_as_national"] = geography_trials(
        observations, tolerance
    )
    return results


def pair_results(observations: list[Observation], tolerance: Decimal) -> dict[str, PairResult]:
    """The ADR 0012 metric, unchanged, for comparison."""
    results: dict[str, PairResult] = {}
    for rule, name in DIMENSION_RULES.items():
        r = PairResult()
        for members in group_by_all_but(observations, name):
            if len(members) < 2:
                continue
            for obs in members:
                others = [o for o in members if o is not obs]
                r.applicable += 1
                r.within_tolerance += any(within(o.value, obs.value, tolerance) for o in others)
                r.exact += any(o.value == obs.value for o in others)
        results[rule] = r
    m6a, m6b = PairResult(), PairResult()
    for members in group_by_all_but(observations, "state"):
        national = [o for o in members if o.get("state") == ALL_INDIA]
        states = [o for o in members if o.get("state") != ALL_INDIA]
        if not national or not states:
            continue
        india = national[0]
        for s in states:
            m6a.applicable += 1
            m6a.within_tolerance += within(s.value, india.value, tolerance)
            m6a.exact += s.value == india.value
        m6b.applicable += 1
        m6b.within_tolerance += any(within(s.value, india.value, tolerance) for s in states)
        m6b.exact += any(s.value == india.value for s in states)
    results["M6a_national_as_state"], results["M6b_state_as_national"] = m6a, m6b
    return results


@dataclass
class SearchResult:
    """False SUPPORTED for a claim stating no dimension, per search strategy."""

    defaults: int = 0  # headline-default cuts tested
    trials: int = 0
    one_at_a_time: int = 0
    all_combinations: int = 0
    alternatives_one: list[int] = field(default_factory=list)
    alternatives_all: list[int] = field(default_factory=list)
    # ADR 0017: only the activity measure is searched (ps+ss default, then CWS).
    measure_only: int = 0
    measure_cuts_with_cws: int = 0
    # ADR 0017: trials not SUPPORTED under the measure-only search, and how often
    # M3/M4/M5 fire on a defaulted dimension (within tolerance / exact).
    not_supported: int = 0
    defaulted_fired: Counter[str] = field(default_factory=Counter)
    defaulted_fired_exact: Counter[str] = field(default_factory=Counter)
    # ADR 0018: unstated age accepts all ages OR 15+, crossed with the measure search.
    accepted_18: list[int] = field(default_factory=list)
    measure_and_age: int = 0
    not_supported_18: int = 0
    fired_18: Counter[str] = field(default_factory=Counter)
    fired_18_exact: Counter[str] = field(default_factory=Counter)


def with_dims(base: Key, dims: dict[str, str]) -> Key:
    values = list(base)
    for name, value in dims.items():
        values[KEY_FIELDS.index(name)] = value
    return tuple(values)


def unstated_search(observations: list[Observation], tolerance: Decimal) -> SearchResult:
    """Simulate wrong values around each headline-default cut (core slice, every place)."""
    index = {(o.indicator, o.key): o.value for o in observations if o.is_core}
    result = SearchResult()
    for indicator, key in list(index):
        default_key = with_dims(key, DEFAULT)
        if key != default_key:
            continue
        default_value = index[(indicator, key)]

        one: list[Decimal] = []
        for name, values in ALTERNATIVES.items():
            for alternative in values:
                found = index.get((indicator, with_dims(key, {name: alternative})))
                if found is not None:
                    one.append(found)

        every: list[Decimal] = []
        names = list(DEFAULT)
        choices = [[DEFAULT[n], *ALTERNATIVES[n]] for n in names]
        for combo in itertools.product(*choices):
            dims = dict(zip(names, combo, strict=True))
            if dims == DEFAULT:
                continue
            found = index.get((indicator, with_dims(key, dims)))
            if found is not None:
                every.append(found)

        cws = index.get((indicator, with_dims(key, {"weekly_status": "CWS"})))
        if cws is not None:
            result.measure_cuts_with_cws += 1
        defaulted_neighbours: dict[str, list[Decimal]] = {}
        for rule, name in DEFAULTED_RULES.items():
            found_values = [
                index.get((indicator, with_dims(key, {name: alternative})))
                for alternative in ALTERNATIVES[name]
            ]
            defaulted_neighbours[rule] = [v for v in found_values if v is not None]

        accepted: list[Decimal] = []
        for measure in ACCEPTED_MEASURES_WHEN_UNSTATED:
            for age in ACCEPTED_AGES_WHEN_UNSTATED:
                dims = {"weekly_status": measure, "AgeGroup": age}
                found = index.get((indicator, with_dims(key, dims)))
                if found is not None and with_dims(key, dims) != key:
                    accepted.append(found)
        neighbours_18 = dict(defaulted_neighbours)
        neighbours_18["M3_age_group"] = [
            v
            for v in (
                index.get((indicator, with_dims(key, {"AgeGroup": age})))
                for age in ALTERNATIVES["AgeGroup"]
                if age not in ACCEPTED_AGES_WHEN_UNSTATED
            )
            if v is not None
        ]
        result.accepted_18.append(len(accepted))

        result.defaults += 1
        result.alternatives_one.append(len(one))
        result.alternatives_all.append(len(every))
        for v in trial_values(default_value):
            result.trials += 1
            result.one_at_a_time += any(within(v, a, tolerance) for a in one)
            result.all_combinations += any(within(v, a, tolerance) for a in every)
            supported_18 = any(within(v, a, tolerance) for a in accepted)
            result.measure_and_age += supported_18
            if not supported_18:
                result.not_supported_18 += 1
                for rule, neighbours in neighbours_18.items():
                    if any(within(v, n, tolerance) for n in neighbours):
                        result.fired_18[rule] += 1
                    if any(v == n for n in neighbours):
                        result.fired_18_exact[rule] += 1
            supported = cws is not None and within(v, cws, tolerance)
            result.measure_only += supported
            if supported:
                continue
            result.not_supported += 1
            for rule, neighbours in defaulted_neighbours.items():
                if any(within(v, n, tolerance) for n in neighbours):
                    result.defaulted_fired[rule] += 1
                if any(v == n for n in neighbours):
                    result.defaulted_fired_exact[rule] += 1
    return result


@dataclass
class HedgeResult:
    """Section 6: false SUPPORTED for hedged claims, per band rule."""

    defaults: int = 0
    trials: dict[str, int] = field(default_factory=Counter)
    false_supported: dict[str, int] = field(default_factory=Counter)


def hedge_rule(value: Decimal) -> Decimal:
    return min(HEDGE_BAND_PP, HEDGE_REL * abs(value))


def capped(pp: str, rel: str) -> Callable[[Decimal], Decimal]:
    def band(value: Decimal) -> Decimal:
        return min(Decimal(pp), Decimal(rel) * abs(value))

    return band


HEDGE_RULES = {
    "min(0.5 pp, 5% of the value) (ADR 0014 default)": hedge_rule,
    # Other settings of the same rule, measured for ADR 0014's choice.
    "min(0.5 pp, 10% of the value)": capped("0.5", "0.10"),
    "min(1.0 pp, 5% of the value)": capped("1.0", "0.05"),
    "min(1.0 pp, 10% of the value) (first proposal)": capped("1.0", "0.10"),
    "plain ±0.5 pp": capped("0.5", "1000"),
    "plain ±1.0 pp": capped("1.0", "1000"),
}
# Hedged wrong values: 0.1 to 3.0 pp away from the default, in steps of 0.1; offsets inside
# the default's own band are skipped (those claims are rightly SUPPORTED).
HEDGE_OFFSETS = [sign * Decimal(step) / 10 for step in range(1, 31) for sign in (1, -1)]


def hedge_search(observations: list[Observation]) -> HedgeResult:
    """Headline-default cuts (core slice, every place), alternatives as accepted by ADR 0018."""
    index = {(o.indicator, o.key): o.value for o in observations if o.is_core}
    result = HedgeResult()
    for indicator, key in list(index):
        if key != with_dims(key, DEFAULT):
            continue
        default_value = index[(indicator, key)]
        accepted: list[Decimal] = []
        for measure in ACCEPTED_MEASURES_WHEN_UNSTATED:
            for age in ACCEPTED_AGES_WHEN_UNSTATED:
                dims = {"weekly_status": measure, "AgeGroup": age}
                found = index.get((indicator, with_dims(key, dims)))
                if found is not None and with_dims(key, dims) != key:
                    accepted.append(found)
        result.defaults += 1
        for name, band in HEDGE_RULES.items():
            for offset in HEDGE_OFFSETS:
                v = default_value + offset
                if not MIN_VALUE <= v <= MAX_VALUE or abs(offset) <= band(default_value):
                    continue
                result.trials[name] += 1
                if any(within(v, a, band(a)) for a in accepted):
                    result.false_supported[name] += 1
    return result


@dataclass
class PrecisionResult:
    """Section 7: false SUPPORTED for unhedged claims, by stated precision and band."""

    defaults: int = 0
    trials: dict[str, int] = field(default_factory=Counter)
    false_supported: dict[str, int] = field(default_factory=Counter)


# (label, step between simulated claim values, SUPPORTED band)
PRECISION_CASES = [
    ("integer claims, band 0.5 (split, ADR 0029)", Decimal(1), Decimal("0.5")),
    ("integer claims, band 0.3 (single cap, ADR 0014)", Decimal(1), Decimal("0.3")),
    ("one-decimal claims, band 0.05 (both)", Decimal("0.1"), Decimal("0.05")),
]


def precision_search(observations: list[Observation]) -> PrecisionResult:
    """Headline-default cuts (core slice, every place); a simulated claim value is wrong when
    it misses the default by more than its band, and falsely SUPPORTED when it is within the
    band of an alternative an unstated measure or age group accepts (ADR 0018)."""
    index = {(o.indicator, o.key): o.value for o in observations if o.is_core}
    result = PrecisionResult()
    for indicator, key in list(index):
        if key != with_dims(key, DEFAULT):
            continue
        default_value = index[(indicator, key)]
        accepted: list[Decimal] = []
        for measure in ACCEPTED_MEASURES_WHEN_UNSTATED:
            for age in ACCEPTED_AGES_WHEN_UNSTATED:
                dims = {"weekly_status": measure, "AgeGroup": age}
                found = index.get((indicator, with_dims(key, dims)))
                if found is not None and with_dims(key, dims) != key:
                    accepted.append(found)
        result.defaults += 1
        for label, step, band in PRECISION_CASES:
            # Claim values at the claim's precision, up to 3 pp either side of the default.
            start = (default_value / step).to_integral_value() * step
            count = int(Decimal(3) / step)
            for k in range(-count, count + 1):
                v = start + k * step
                if not MIN_VALUE <= v <= MAX_VALUE or abs(v - default_value) <= band:
                    continue
                result.trials[label] += 1
                if any(within(v, a, band) for a in accepted):
                    result.false_supported[label] += 1
    return result


def outcome(result: TrialResult) -> str:
    """ADR 0016 threshold on the firing share: tolerance, exact only, or disabled."""
    if result.trials == 0:
        return "n/a"
    limit = Decimal(THRESHOLD_PERCENT) * result.trials / 100
    if result.fired <= limit:
        return "enabled (tolerance)"
    if result.fired_exact <= limit:
        return "enabled (exact match only)"
    return "disabled in v1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pct(count: int, total: int) -> str:
    return "n/a" if total == 0 else f"{Decimal(100 * count) / total:.1f}%"


def render(observations: list[Observation], tolerance: Decimal) -> str:
    core = [o for o in observations if o.is_core]
    trials_all, trials_core = trial_results(observations, tolerance), trial_results(core, tolerance)
    pairs_all = pair_results(observations, tolerance)
    search = unstated_search(observations, tolerance)
    offsets = f"±{OFFSETS[0]} to ±{OFFSETS[-2]} pp in steps of 0.1 ({len(OFFSETS)} offsets)"

    lines = [
        "# PLFS 2025: chance-match rates for the verdict rules (ADR 0012, 0016, 0017, 0018)",
        "",
        f"Generated by `uv run python scripts/chance_match.py --tolerance {tolerance} "
        f"--offset-from {abs(OFFSETS[0])}` "
        f"on {date.today().isoformat()}.",
        "",
        "- **Inputs:** the committed PLFS API JSON files. There is no observations table yet, "
        "so values are read straight from the files:",
    ]
    for indicator, path in INPUT_FILES.items():
        lines.append(f"  - {indicator}: `{path}` (sha256 `{sha256(path)}`)")
    lines += [
        f"- **Observations:** {len(observations)} (core slice: {len(core)}).",
        f"- **Tolerance:** ±{tolerance} percentage points, inclusive. ADR 0014 compares this "
        "report with the others at different tolerances and records the choice.",
        f"- **Simulated wrong claim values:** published value + offset, for offsets {offsets}. "
        "Values outside 0–100 are skipped. Every offset is beyond the tolerance, so a "
        "simulated value never matches the cut it is built from.",
        f"- **Threshold (ADR 0012, kept by ADR 0016):** a rule that fires on more than "
        f"{THRESHOLD_PERCENT}% of trials must use an exact match at published precision. If "
        "it still fires on more than that with an exact match, it is disabled in v1.",
        "",
        "## 1. Misleading rules: false MISLEADING rate (ADR 0016 metric)",
        "",
        "For each stated cut F and each simulated wrong value v, the rule fires if v is within "
        "tolerance of a cut one dimension away from F. v never matches F, so cuts published "
        "with the same value as F can't fire. For M6b the firing condition is exactly one "
        "State/UT within tolerance (as in ADR 0012).",
        "",
        "### All slices",
        "",
        "| Rule | Stated cuts | Trials | Fires within tolerance | Fires on exact match | Outcome |",
        "|---|---|---|---|---|---|",
    ]
    for rule, r in trials_all.items():
        lines.append(
            f"| {rule} | {r.cuts} | {r.trials} | {r.fired} ({r.share(r.fired)}) "
            f"| {r.fired_exact} ({r.share(r.fired_exact)}) | {outcome(r)} |"
        )
    lines += [
        "",
        "### Core slice only (no religion, social-group or education breakdown)",
        "",
        "| Rule | Stated cuts | Trials | Fires within tolerance | Fires on exact match | Outcome |",
        "|---|---|---|---|---|---|",
    ]
    for rule, r in trials_core.items():
        lines.append(
            f"| {rule} | {r.cuts} | {r.trials} | {r.fired} ({r.share(r.fired)}) "
            f"| {r.fired_exact} ({r.share(r.fired_exact)}) | {outcome(r)} |"
        )
    lines += [
        "",
        "### What drives the firings (all slices, rules M2–M5)",
        "",
        "Top 3 (indicator: stated cut → cut the wrong value hit) by number of within-tolerance "
        "hits.",
        "",
        "| Rule | Stated → hit | Hits |",
        "|---|---|---|",
    ]
    for rule in DIMENSION_RULES:
        for (indicator, own, other), n in trials_all[rule].pairs.most_common(3):
            lines.append(f"| {rule} | {indicator}: {own} → {other} | {n} |")
    lines += [
        "",
        "## 2. Superseded ADR 0012 metric (for comparison)",
        "",
        "Share of observations with at least one one-dimension-away neighbour within tolerance "
        "of *its own* value. This counts cuts published with the same value, which can't produce "
        "MISLEADING, so ADR 0016 replaced it.",
        "",
        "| Rule | Applicable | ≥1 within tolerance | ≥1 exact |",
        "|---|---|---|---|",
    ]
    for rule, p in pairs_all.items():
        lines.append(
            f"| {rule} | {p.applicable} | {p.within_tolerance} ({p.share(p.within_tolerance)}) "
            f"| {p.exact} ({p.share(p.exact)}) |"
        )
    avg_one = Decimal(sum(search.alternatives_one)) / max(1, search.defaults)
    avg_all = Decimal(sum(search.alternatives_all)) / max(1, search.defaults)
    lines += [
        "",
        "## 3. Unstated-dimension search: false SUPPORTED rate",
        "",
        "A claim stating no sex, sector, activity measure or age group (the worst case) is "
        "checked against the headline default first (ps+ss, all ages, person, rural + urban). "
        "For each headline-default cut in the core slice (every place, three indicators), "
        "simulated wrong values v (the offsets above) miss the default. The table shows how "
        "often v is within tolerance of some alternative definition, which would make the "
        "claim SUPPORTED.",
        "",
        "| Search | Alternatives tried per cut (mean) | Trials | False SUPPORTED |",
        "|---|---|---|---|",
        f"| One unstated dimension at a time (ADR 0016) | {avg_one:.1f} | {search.trials} "
        f"| {search.one_at_a_time} ({pct(search.one_at_a_time, search.trials)}) |",
        f"| Every combination (ADR 0012, up to 72 definitions) | {avg_all:.1f} | {search.trials} "
        f"| {search.all_combinations} ({pct(search.all_combinations, search.trials)}) |",
        f"| Activity measure only: ps+ss, then CWS (ADR 0017) "
        f"| {Decimal(search.measure_cuts_with_cws) / max(1, search.defaults):.1f} "
        f"| {search.trials} | {search.measure_only} ({pct(search.measure_only, search.trials)}) |",
        f"| Activity measure × age in {{all ages, 15 years and above}} (ADR 0018) "
        f"| {Decimal(sum(search.accepted_18)) / max(1, search.defaults):.1f} "
        f"| {search.trials} | {search.measure_and_age} "
        f"({pct(search.measure_and_age, search.trials)}) |",
        "",
        f"Headline-default cuts tested: {search.defaults}. Not every combination is published "
        "(e.g. CWS has only two age groups), so fewer than 71 alternatives exist per cut.",
        "",
        "## 4. Misleading rules on defaulted dimensions (ADR 0017)",
        "",
        "Under ADR 0017 an unstated age group, sector or sex means the headline default, and "
        "M3/M4/M5 fire on it as if it were stated. Same claims as section 3 (no dimension "
        "stated, simulated wrong values around the headline-default cut). Trials that the "
        "activity-measure search makes SUPPORTED are excluded. A rule fires when the value is "
        "within tolerance of a cut one age group, sector or sex away from the default.",
        "",
        f"Trials not SUPPORTED: {search.not_supported}.",
        "",
        "| Rule | Fires within tolerance | Fires on exact match | Outcome |",
        "|---|---|---|---|",
    ]
    for rule in DEFAULTED_RULES:
        fired = search.defaulted_fired[rule]
        exact = search.defaulted_fired_exact[rule]
        limit = Decimal(THRESHOLD_PERCENT) * search.not_supported / 100
        if fired <= limit:
            verdict = "under threshold (tolerance)"
        elif exact <= limit:
            verdict = "over threshold within tolerance; under it on exact match"
        else:
            verdict = "over threshold"
        lines.append(
            f"| {rule} | {fired} ({pct(fired, search.not_supported)}) "
            f"| {exact} ({pct(exact, search.not_supported)}) | {verdict} |"
        )
    lines += [
        "",
        "## 5. Misleading rules on defaulted dimensions (ADR 0018)",
        "",
        "Same claims as section 3, but an unstated age group accepts all ages OR 15 years and "
        "above (crossed with ps+ss / CWS). Trials SUPPORTED by that search are excluded. M3 now "
        "fires only on the other age groups (15-59, 15-29); M4/M5 as in section 4.",
        "",
        f"Trials not SUPPORTED: {search.not_supported_18}.",
        "",
        "| Rule | Fires within tolerance | Fires on exact match | Outcome |",
        "|---|---|---|---|",
    ]
    for rule in DEFAULTED_RULES:
        fired = search.fired_18[rule]
        exact = search.fired_18_exact[rule]
        limit = Decimal(THRESHOLD_PERCENT) * search.not_supported_18 / 100
        if fired <= limit:
            verdict = "under threshold (tolerance)"
        elif exact <= limit:
            verdict = "over threshold within tolerance; under it on exact match"
        else:
            verdict = "over threshold"
        lines.append(
            f"| {rule} | {fired} ({pct(fired, search.not_supported_18)}) "
            f"| {exact} ({pct(exact, search.not_supported_18)}) | {verdict} |"
        )
    hedge = hedge_search(observations)
    lines += [
        "",
        "## 6. Hedged claims: false SUPPORTED rate (ADR 0014)",
        "",
        'A hedged claim ("about X%") stating no dimension is SUPPORTED if its value is within '
        "its hedge band of the headline default, or of an alternative an unstated measure or "
        "age group accepts (ADR 0018). For each headline-default cut (core slice, every place), "
        "simulated hedged values sit 0.1 to 3.0 pp away from the default, skipping those within "
        "the default's own band (rightly SUPPORTED). False SUPPORTED: the value lands within the "
        "band of an accepted alternative instead.",
        "",
        "| Hedge band | Trials | False SUPPORTED |",
        "|---|---|---|",
    ]
    for name in HEDGE_RULES:
        trials = hedge.trials[name]
        bad = hedge.false_supported[name]
        lines.append(f"| {name} | {trials} | {bad} ({pct(bad, trials)}) |")
    lines += ["", f"Headline-default cuts tested: {hedge.defaults}.", ""]
    precision = precision_search(observations)
    lines += [
        "## 7. Split bands: false SUPPORTED by claim precision (ADR 0029)",
        "",
        "Unhedged claims stating no dimension. Simulated claim values are written at the "
        "claim's precision (whole numbers, or one decimal) within 3 pp of the headline default, "
        "keeping only values that miss the default by more than their band. False SUPPORTED: "
        "the value is within the band of an accepted alternative (ADR 0018). This section "
        "does not depend on `--tolerance`.",
        "",
        "| Claims and SUPPORTED band | Trials | False SUPPORTED |",
        "|---|---|---|",
    ]
    for label, _, _ in PRECISION_CASES:
        trials = precision.trials[label]
        bad = precision.false_supported[label]
        lines.append(f"| {label} | {trials} | {bad} ({pct(bad, trials)}) |")
    lines += ["", f"Headline-default cuts tested: {precision.defaults}.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chance-match checks for ADR 0012/0016/0017/0018.")
    parser.add_argument("--tolerance", type=Decimal, default=Decimal("0.1"))
    parser.add_argument(
        "--offset-from",
        type=Decimal,
        default=None,
        help="first simulated offset (default: tolerance + 0.1)",
    )
    parser.add_argument("--out", type=Path, default=Path("docs/datasets/plfs-chance-match.md"))
    args = parser.parse_args(argv)

    global OFFSETS
    start = args.offset_from if args.offset_from is not None else args.tolerance + Decimal("0.1")
    OFFSETS = make_offsets(start)
    report = render(load_observations(), args.tolerance)
    args.out.write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
