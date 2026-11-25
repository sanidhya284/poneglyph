# 0014. Verdict tolerance: the claim's own precision with a 0.3 pp cap; a narrow hedge band; units and comparisons

- Status: Partly superseded by 0029
- Date: 2026-11-25
- Prompt: P16

## Context
- **The provisional tolerance:** ADR 0012 set a fixed ±0.1 percentage points until this ADR. PLFS publishes one decimal (`docs/datasets/plfs.md`). A fixed ±0.1 calls "unemployment is 7%" CONTRADICTED for a published 7.3, though rounding to a whole number is ordinary writing.
- **Hedges:** claims hedge their numbers ("about 7%"); the Claim schema has `approximate` (ADR 0025).
- **Why a band can't simply be widened:** every misleading rule and the unstated-dimension search compare a claimed number with *other* published values. A wider band makes chance agreement more likely. ADRs 0012 and 0016 measured this and set a 20% threshold for misleading rules; ADR 0017/0018 brought the false-SUPPORTED rate of the unstated search down to 3.8% at ±0.1.
- **Units:** PLFS stores percentages only, but claims state units.
- **Comparisons:** claims compare beyond equality.

## Decision
### Matching a number
- **Exact claims:** a published value matches if it's within half a unit of the claim's own last stated decimal ("7" ±0.5, "7.3" ±0.05), **capped at 0.3 pp** (`VERDICT_EXACT_CAP_PP`).
- **Hedged claims** (`approximate: true`): **min(0.5 pp, 5% of the published value)** (`VERDICT_APPROX_BAND_PP`, `VERDICT_APPROX_REL`), never narrower than the exact band.
- **The hedge band only widens SUPPORTED** against the framing row and the accepted alternatives. **Misleading rules (M2–M6a) always use the exact band,** so a vague number can't be pinned on another slice by chance.
- **Arithmetic:** inclusive bounds and Decimal arithmetic only (`poneglyph/verdict/tolerance.py`).
- **Why these values** (chance-match reruns; see Evidence):
  - The cap is the largest band at which every enabled rule stays at or under the 20% threshold, both for stated dimensions (all and core slices) and for M3/M4/M5 on defaulted dimensions (ADR 0017/0018).
  - At ±0.3 the highest rate is M4 on a defaulted sector, at 16.4%. At ±0.4 it's 20.6%, over the threshold.
  - So an integer claim covers ±0.3, not the full ±0.5 of rounding. "7%" matches 6.7–7.3, and a published 7.4 to 7.5 reads as CONTRADICTED. That's an accepted cost for keeping M4 trustworthy.
  - The hedge band has the lowest false-SUPPORTED rate of the settings measured: 10.6%. The first proposal, min(1.0 pp, 10%), measured 19.9%, and a plain ±1.0 measured 24.3%. 10.6% is still well above the 3.8% of exact claims, which is the price of accepting hedged wording at all. The eval reports SUPPORTED precision for hedged claims separately.

### Units (PLFS stores percentages)
- **percent, or no unit stated:** compared with the stored percentage.
- **percentage points on a level claim:**
  - if the number matches (exact band) → **SUPPORTED**, reason `unit_wording`, and the response notes the wording;
  - otherwise the usual path continues (misleading rules, then CONTRADICTED).
  - Following ADR 0005, a correct number isn't called false over the wording of its unit.
- **other** (any other unit): **CONTRADICTED**, `unit_mix`.
- **count** (a number of people): **NOT_VERIFIABLE**, `count_not_stored`. Counts aren't stored, so the sources can't settle it.
- GUIDE.md's `unit_mix` slot now asks for a wrong number in its stated unit.

### Comparisons
- **equals:** the full order (ADR 0012/0016/0017/0018).
- **above / below:** compared with F.
- **highest / lowest:** F is the maximum or minimum among the States/UTs at F's definition (ties count). For a national claim → NOT_VERIFIABLE, `comparison_unsupported`.
- **Two places with above/below** ("higher in A than in B"): the two places' F rows are compared. This is a comparison claim, not ambiguity (ADR 0027).
- **increased / decreased:**
  - both periods stored and straddling 2025-01-01 → MISLEADING via M1;
  - both stored within one design → compared;
  - the baseline not stored (or not stated) → NOT_VERIFIABLE, `baseline_not_stored`.
- **Ratios ("double", "N times") and stated differences ("4 points higher than"):** NOT_VERIFIABLE, `comparison_unsupported`. They aren't forced into above/below: the extractor has `ratio` and `difference` (prompt `extract-v2`), and two places plus "points" with above/below is treated as a difference.
- **A claim with no number and no comparison:** needs clarification (`no_checkable_value`). There is nothing to check.

## Alternatives considered
- **Fixed ±0.1 for every claim** (ADR 0012's provisional value): it contradicts ordinary rounding ("7%" for 7.3).
- **Half a unit with no cap (±0.5 for integers):** M4 on a defaulted sector fires by chance 24.3% of the time (`plfs-chance-match-tol-0.5.md`, section 5), over the 20% threshold. The unstated-dimension false-SUPPORTED rate rises to 13.9%.
- **A cap of 0.4:** M4 on a defaulted sector reaches 20.6% (`plfs-chance-match-tol-0.4.md`).
- **Hedge band min(1.0 pp, 10%)** (first proposal): 19.9% false SUPPORTED. **Plain ±1.0:** 24.3%. **Plain ±0.5:** 13.2%. **min(0.5 pp, 10%):** 12.5%. **min(1.0 pp, 5%):** 16.5%.
- **The hedge band also driving the misleading rules:** at ±1.0, M2 and M4 exceed 20% (`plfs-chance-match-tol-1.0.md`, section 1).
- **Any non-percent unit → NOT_VERIFIABLE:** that calls a right number unverifiable over its wording, and lets a wrong number in an odd unit escape CONTRADICTED.

## Consequences
- Good:
  - Ordinary rounding and hedging are accepted, within measured limits.
  - Every enabled rule stays under the 20% chance threshold.
  - Units and comparisons each have a fixed, tested outcome and reason code.
- Bad / accepted cost:
  - An integer claim whose figure is 0.4–0.5 away reads as CONTRADICTED.
  - Hedged claims are SUPPORTED by chance about 10.6% of the time on the worst-case (no-dimension) claims.
  - The chance-match simulation uses one-decimal wrong values even for the ±0.3 and ±0.5 runs, which only approximates integer claims.
- Revisit if:
  - the dev-claim eval shows integer claims contradicted at the 0.3–0.5 margin;
  - hedged SUPPORTED precision is poor;
  - a rule's chance rate is recomputed on the database (P08 note) and differs.

## Evidence
Dataset notes generated by `scripts/chance_match.py` from the committed PLFS API files:
- `docs/datasets/plfs-chance-match.md` (±0.1; section 6, the hedge bands);
- `docs/datasets/plfs-chance-match-tol-0.3.md`, `-tol-0.4.md`, `-tol-0.5.md`, `-tol-1.0.md`.

| Tolerance | Highest stated-rule rate (core) | M4 on a defaulted sector | False SUPPORTED, unstated search |
|---|---|---|---|
| ±0.1 | M4 5.5% | 7.5% | 3.8% |
| ±0.3 | M4 11.8% | **16.4%** | 8.9% |
| ±0.4 | M4 14.4% | **20.6%** | 11.4% |
| ±0.5 | M4 16.9% | 24.3% | 13.9% |
| ±1.0 | M4 25.8% | 37.4% | 24.5% |

No eval report yet: the dev claims aren't written.

## In an interview
A claim is matched at the precision it was written in, so "7%" isn't called false for 7.3, but the band is capped where I measured that a wrong number would start matching a different slice of the data by chance. Hedged numbers get a little more room, only for agreeing with the headline figure and never for accusing a claim of mixing up slices.
