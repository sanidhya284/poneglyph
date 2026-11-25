# 0012. MISLEADING_WITHOUT_CONTEXT comes from a closed list of deterministic rules

- Status: Partly superseded by 0016, 0014
- Date: 2026-11-22
- Prompt: P05

## Context
ADR 0005 adds MISLEADING_WITHOUT_CONTEXT for claims whose number is real but framed to mislead. ADR 0003 says verdicts are pure Python, so "misleading" needs explicit conditions, not judgement.

Dataset A is PLFS 2025 (ADR 0011). Every PLFS value is defined by several dimensions, and the same metric, place and period can have different published values for different slices. All the facts below are from `docs/datasets/plfs.md`:
- **Activity measure:** usual status (ps+ss) vs current weekly status (CWS), which define "in the labour force" over 365 days vs 7 days.
- **Age group:** 15-29, 15-59, 15 years and above, all ages.
- **Sex:** male, female, person.
- **Sector:** rural, urban, rural + urban.
- **Geography:** All India and 36 States/UTs.
- **Design change:** the sample design was revamped and the survey moved to calendar years from January 2025 (report page 5).
- **Headline:** the report's own headline figures (Highlights, PDF pages 18–20) are usual status (ps+ss), all ages, India, with no sex or sector qualifier.

A number copied from the wrong slice is still a published number. Calling such a claim "false" overstates it; calling it "supported" endorses the wrong framing.

## Decision
### Terms
- **Claim fields:** `metric`, `place`, `period`, `baseline_period`, `comparison`, `value`, `unit`, `sex`, `sector`, `activity_measure`, `age_group` (as in `poneglyph/evaluation/claim_file.py`; the extraction Claim schema will use the same names). A dimension is **stated** when the claim gives it (non-null) and **unstated** when it is null.
- **Default framing:** the report's headline definition (`docs/datasets/plfs.md`, "Headline definition"). That's ps+ss, all ages, person, rural + urban.
- **Framing row F:** the observation for the claim's metric, place and period. Stated dimensions take their stated values; unstated dimensions take the default.
- **Neighbour of F on dimension D:** an observation equal to F on every key except D.
- **matches(value, row):** |value − row value| ≤ tolerance. The tolerance comes from ADR 0014 (P16). Until then it's **±0.1 percentage points, provisional**. A rule marked "exact" below uses value = row value at the published precision instead.
- **NEEDS_CLARIFICATION** is only for a missing metric, place or period. Unstated dimensions are handled by the default and the fallback below, never by asking.

### Evaluation order
1. **NOT_VERIFIABLE:** F does not exist (e.g. a blank cell such as Chandigarh rural, or a ps-only table not in the API). Nothing else is tried.
2. **M1_design_change** (a framing rule; see below). If it fires → MISLEADING_WITHOUT_CONTEXT, **even if the values match**.
3. **SUPPORTED:**
   - (a) matches(value, F) → SUPPORTED.
   - (b) Otherwise, if any dimensions are unstated, try every other combination of values of the **unstated dimensions only**. Stated dimensions stay fixed.
   - Any match → SUPPORTED, and the response states which definition matched.
   - If several combinations match, the definition reported is the first in this fixed order: activity measure ps+ss, CWS; age all ages, 15 and above, 15-59, 15-29; sex person, female, male; sector rural + urban, urban, rural. Earlier dimensions vary slowest.
4. **M2–M6** in the order below. The first that fires → MISLEADING_WITHOUT_CONTEXT, citing F, the matching row, and the rule.
5. **CONTRADICTED**, citing F.

**Why M1 comes first:**
- M1 is about the *comparison*, not the number. A change measured across the 2025 design change mixes a real change with a change of sample design and reference year (`docs/datasets/plfs.md`).
- So the claim is misleading even if both quoted values are exactly right.
- If SUPPORTED were checked first, those claims would be endorsed.

### Closed rule list
**Why the slice rules (M2–M6) give MISLEADING rather than CONTRADICTED:** the number really is published, so "false" would be wrong. But it belongs to a different definition, population or geography than the claim states, so "supported" would endorse that framing.

**M2–M5 fire only for a dimension the claim explicitly states.** If the claim doesn't state a dimension, every value of it is acceptable (step 3b), so no framing can be wrong on it.

| Order | Rule | Condition | Example pattern (placeholders only) | v1 status |
|---|---|---|---|---|
| 1 | M1_design_change | metric is PLFS; one of `period`/`baseline_period` starts on or after 2025-01-01 and the other ends before it; both rows exist | "<metric> in <place> rose from <A>% in <pre-2025 round> to <B>% in 2025" | enabled; can't fire until a pre-2025 round is ingested (step 1 gives NOT_VERIFIABLE) |
| 2 | M2_activity_measure | activity measure is stated; no match with F; a neighbour of F on activity measure matches | "<State>'s unemployment rate in usual status is <X>%", where X is the CWS figure | enabled (tolerance) |
| 3 | M3_age_group | age group is stated; no match with F; a neighbour of F on age group matches | "Unemployment among <place>'s 15-29 year-olds is <X>%", where X is the all-ages figure | **disabled in v1** (chance-match check) |
| 4 | M4_sector | sector is stated; no match with F; a neighbour of F on sector matches | "Urban unemployment in <State> is <X>%", where X is the rural + urban figure | enabled (tolerance) |
| 5 | M5_sex | sex is stated; no match with F; a neighbour of F on sex matches | "Women's LFPR in <State> is <X>%", where X is the person figure | enabled (tolerance) |
| 6 | M6a_national_as_state | place is a State/UT; no match with F; the All India row (same other keys) matches | "<State>'s unemployment rate is <X>%", where X is the All India figure | enabled (tolerance) |
| 7 | M6b_state_as_national | place is India; no match with F; exactly one State/UT row (same other keys) matches | "India's <metric> is <X>%", where X is one State's figure | **disabled in v1** (chance-match check) |

What each rule means:
- **M2:** a different definition of who is in the labour force (365-day vs 7-day reference).
- **M3:** a wider or narrower population than stated.
- **M4:** a different area than stated.
- **M5:** one sex's figure for another, or for everyone.
- **M6a:** a national figure attributed to a State/UT.
- **M6b:** a State/UT figure presented as national.

A value that matches only a row differing from F in two or more *stated* dimensions is CONTRADICTED. Such matches are hard to explain in one sentence and more likely to be coincidence.

### Chance-match check (threshold is a changeable choice)
`scripts/chance_match.py` counts, for every PLFS observation, the neighbours per rule that fall within the tolerance by chance.
- Output: `docs/datasets/plfs-chance-match.md`, at ±0.1 percentage points, provisional.
- It reads the committed API JSON files directly, because there is no observations table yet. P08 should rerun it on the database.

**Threshold (a choice, set here and changeable by a new ADR): 20%.**
- A rule whose share of observations with at least one within-tolerance neighbour is above 20% must use an exact match at published precision.
- If its exact-match share is also above 20%, it is **disabled in v1**.

Outcome, per `docs/datasets/plfs-chance-match.md` (all slices):
- **M2, M4, M5, M6a:** below 20% → tolerance.
- **M3:** above 20% both within tolerance and exact → disabled.
- **M6b:** above 20% both ways → disabled.

The same report's "What drives the matches" table shows that most M3 matches are UR "15 years and above" vs "All ages" pairs whose published values are identical. Identical pairs can't cause a wrong MISLEADING, because the claim would match F and be SUPPORTED first. So the threshold metric overstates M3's real misfire risk. Re-enabling M3 needs a new ADR, e.g. one that measures only pairs with different values.

### Risk accepted: the unstated-dimension fallback can over-support
Step 3b tries other values of every unstated dimension. A claim stating none of the four dimensions is compared with up to 2 × 4 × 3 × 3 = 72 definitions (activity measures × age groups × sexes × sectors in `docs/datasets/plfs.md`). A wrong number then has many chances to land within tolerance of *some* definition, giving a false SUPPORTED. The chance-match check doesn't measure this.

The eval must therefore report SUPPORTED precision separately for claims with 0, 1, 2+ unstated dimensions. If it's poor, a new ADR should limit the fallback (for example to one unstated dimension, or exact match only).

## Alternatives considered
- **LLM decides "misleading"**: ruled out by ADR 0003. It isn't reproducible and can be injected.
- **NEEDS_CLARIFICATION for unstated dimensions** (the earlier draft): safest against over-support, but most real claims don't state the activity measure or age group, so most claims would get no answer.
- **Default framing only, no fallback**: no over-support risk, but correct claims quoting a non-headline definition would be called CONTRADICTED.
- **Multi-dimension misleading matches**: more MISLEADING verdicts, mostly coincidences that would be hard to explain.
- **"Outdated figure" rule**: deferred. Only one PLFS period is ingested (ADR 0011).
- **No MISLEADING at all**: calls real published numbers false, which ADR 0005 exists to avoid.

## Consequences
- Good:
  - Every verdict follows a fixed order, and every MISLEADING verdict names its rule and two rows.
  - The headline default comes from the report, not from me.
  - Rules with high chance-match rates are switched off by a measured, recorded threshold.
- Bad / accepted cost:
  - The unstated-dimension fallback may over-support (see the risk above).
  - Two rules are off in v1, so those framings come out CONTRADICTED.
  - The tolerance is provisional until ADR 0014.
  - The chance-match numbers come from the API files, not the database.
- Revisit if:
  - ADR 0014 changes the tolerance (rerun `scripts/chance_match.py`).
  - The eval shows poor precision for a rule or for SUPPORTED-via-fallback.
  - Dataset B adds dimensions PLFS doesn't have.

## Evidence
None yet (no eval/reports file). Dataset facts and chance-match rates: `docs/datasets/plfs.md`, `docs/datasets/plfs-chance-match.md`.

## In an interview
"Misleading" is where fact-checkers get subjective, so I made it an ordered list of checks a test can pin down. Before turning any rule on, I measured how often it would fire by pure chance on the real data and switched off the two that would. Unstated details default to the publisher's own headline definition, and I measure the over-support risk that creates instead of pretending it isn't there.
