# 0016. Refinements to misleading rules: chance-match metric and unstated-dimension search

- Status: Partly superseded by 0017
- Date: 2026-11-22
- Prompt: P05
- Supersedes: parts of ADR 0012, namely the chance-match metric and outcomes, step 3b (the unstated-dimension search), and the v1 status of M3. Everything else in ADR 0012 stands: the evaluation order, the rule list and conditions, M2–M5 firing only on stated dimensions, and the 20% threshold value.

## Context
ADR 0012 measured chance-match risk as "share of observations with a one-dimension-away neighbour within tolerance of its own value". That counts cuts that are published with the same value as their neighbour. Such pairs can't produce MISLEADING: a claim quoting that value matches the stated cut, and SUPPORTED is checked first.

The report shows the effect. Most of M3's ADR 0012 matches were UR "15 years and above" vs "All ages" pairs with identical published values. The ADR 0012 metric is still computed in `docs/datasets/plfs-chance-match.md` (section 2) for comparison.

ADR 0012 also let an unstated-dimension claim match any combination of unstated values (up to 72 definitions), and flagged that this could over-support without measuring it.

## Decision
### 1. Chance-match metric
- A rule fires by chance when a **wrong** claim value misses the stated cut's own value (beyond tolerance) but is within tolerance of a cut one dimension away.
- Wrong values are simulated as each stated cut's published value plus every offset in **±0.2 to ±2.0 percentage points, in steps of 0.1** (38 offsets, values kept within 0–100).
- The rate is the share of (cut, offset) trials where the rule's firing condition holds. For M6b that condition is exactly one State/UT within tolerance.
- Cuts published with the same value as the stated cut can never fire, so they're excluded by construction.
- Computed by `scripts/chance_match.py` from the committed API JSON files (no observations table yet; P08 reruns it on the database). The tolerance is ±0.1 percentage points, provisional until ADR 0014.

**Threshold (unchanged value, clarified scope):**
- A rule that fires on more than 20% of trials must use an exact match at published precision. If it still exceeds 20% with an exact match, it's disabled in v1.
- **The rule must pass in both** the all-slices table and the core-slice table. The core slice is what most claims quote.
- This both-scopes requirement is a choice and can be changed by a new ADR.

### Results
From `docs/datasets/plfs-chance-match.md`; before = ADR 0012 metric, after = this ADR's metric.

| Rule | Before: within tol. / exact | After, all slices: within tol. / exact | After, core slice: within tol. / exact | v1 status |
|---|---|---|---|---|
| M2_activity_measure | 5.8% / 2.5% | 4.0% / 1.3% | 4.0% / 1.3% | enabled (tolerance) |
| **M3_age_group** | **24.3% / 22.0%** | **1.8% / 0.6%** | **2.0% / 0.7%** | **re-enabled (tolerance)** |
| M4_sector | 10.3% / 6.6% | 4.9% / 1.7% | 5.5% / 1.9% | enabled (tolerance) |
| M5_sex | 7.6% / 4.7% | 2.7% / 0.9% | 3.1% / 1.1% | enabled (tolerance) |
| M6a_national_as_state | 3.3% / 1.0% | 2.5% / 0.8% | 2.6% / 0.9% | enabled (tolerance) |
| **M6b_state_as_national** | **56.9% / 28.0%** | **30.4% / 19.0%** | **32.5% / 21.6%** | **disabled in v1**: passes exact-only on all slices but fails it on the core slice |

### 2. Unstated-dimension search (replaces ADR 0012 step 3b)
- **(a)** Try the headline-default framing first: ps+ss, all ages, person, rural + urban (`docs/datasets/plfs.md`, "Headline definition"). A match → SUPPORTED.
- **(b)** Otherwise vary **one unstated dimension at a time**, with every other dimension at its default (stated dimensions stay at their stated values). No combinations. A match → SUPPORTED, and the response states which definition matched.
- **(c)** If several single-dimension alternatives match, the one reported is the first in this fixed order:
  1. activity measure: CWS
  2. age group: 15 years and above, 15-59, 15-29
  3. sex: female, male
  4. sector: urban, rural
- **(d)** No match → continue with M2–M6 (ADR 0012 order), then CONTRADICTED.

**Measured false-SUPPORTED rate** for the worst case: a claim stating no dimension, whose value misses the headline default (same offsets and tolerance; core slice, every place, three indicators; `docs/datasets/plfs-chance-match.md`, section 3):

| Search | Alternatives tried per cut (mean) | False SUPPORTED |
|---|---|---|
| One unstated dimension at a time (this ADR) | 8.0 | 17.0% |
| Every combination (ADR 0012) | 52.5 | 41.1% |

## Alternatives considered
- **Keep the ADR 0012 metric**: it disabled M3 because of pairs that can't misfire.
- **Threshold on all slices only**: M6b would be enabled as exact-only, although it fails on the core slice that most claims quote.
- **Keep the combination search**: it falsely supports 41.1% of simulated wrong values.
- **Default framing only, no search**: no over-support, but correct non-headline claims would be called CONTRADICTED.

## Consequences
- Good:
  - M3 (youth rate stated as the overall rate, a common framing) is back.
  - The metric now measures the event that matters (a wrong value turning into MISLEADING).
  - Over-support is cut from 41.1% to 17.0% in the worst case.
- Bad / accepted cost:
  - 17.0% false SUPPORTED is still high for claims stating no dimension. The eval must report SUPPORTED precision by the number of unstated dimensions.
  - The offset grid is a modelling choice: real wrong numbers may be closer or farther.
  - M6b stays off, so a State/UT figure presented as national is CONTRADICTED.
- Revisit if:
  - ADR 0014 sets a different tolerance (rerun the script).
  - The eval shows the 17.0% rate in practice (then limit step (b) further, e.g. to the activity measure and age group only).
  - Real wrong numbers cluster differently from the offset grid.

## Evidence
None yet (no eval/reports file). Dataset facts and rates: `docs/datasets/plfs.md`, `docs/datasets/plfs-chance-match.md`.

## In an interview
My first chance-match metric was counting coincidences that can't cause a wrong verdict, and it switched off a useful rule. I redefined it as "a wrong number turns into MISLEADING" and simulated wrong numbers to measure it. I also measured how often a lenient search for unstated details would rubber-stamp a wrong number, and cut that from 41% to 17% by varying one detail at a time. That's still not zero, so the eval tracks it.
