# 0012. MISLEADING_WITHOUT_CONTEXT comes from a closed list of deterministic rules

- Status: Proposed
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

A number copied from the wrong slice is still a published number. Calling such a claim "false" overstates it; calling it "supported" endorses the wrong framing.

## Decision
### Terms
- **Claim fields:** `metric`, `place`, `period`, `baseline_period`, `comparison`, `value`, `unit`, `sex`, `sector`, `activity_measure`, `age_group`. These are the fields in `poneglyph/evaluation/claim_file.py`; the extraction Claim schema will use the same names.
- **Framing row F:** the observation for the claim's metric, place and period at the dimensions the claim states.
  - Unstated `sex` → person. Unstated `sector` → rural + urban. An unqualified statement about a place is read as being about everyone in it.
  - Unstated `activity_measure` or `age_group`: **open question below**. Until it's decided, such claims are NEEDS_CLARIFICATION (CLAUDE.md rule 5).
- **Neighbour row of F on dimension D:** an observation equal to F on every key except D.
- **matches(value, row):** within the tolerance defined in ADR 0014 (P16). This ADR fixes no tolerance.

### Evaluation order (for `comparison: equals`)
1. F does not exist (e.g. a blank cell such as Chandigarh rural, or a ps-only table not in the API) → **NOT_VERIFIABLE**. Neighbour rows are not searched.
2. matches(value, F) → **SUPPORTED**.
3. Otherwise go through the rules below **in precedence order**. The first rule that fires → **MISLEADING_WITHOUT_CONTEXT**, citing F and the matching row, and naming the rule.
4. No rule fires → **CONTRADICTED**, citing F.

Rule M1 applies to change-over-time claims (`baseline_period` set). Other comparison types (above, below, highest, lowest) are out of scope for this ADR and get their own ADR before they are supported.

### Closed rule list (precedence order)
**Why every rule below gives MISLEADING rather than CONTRADICTED:** the claimed number exists in the official source, so "false" would be wrong. But it belongs to a different population or definition than the claim says, so "supported" would endorse that framing.

**M1_design_change**
- **Condition:**
  - The metric is PLFS.
  - One of `period` / `baseline_period` starts on or after 2025-01-01, and the other ends before 2025-01-01.
  - Observations exist for both.
- **Example pattern:** "<Metric> in <place> rose from <A>% in <pre-2025 round> to <B>% in <2025>"
- **Why MISLEADING:**
  - Both values can be correctly quoted.
  - But the change mixes a real change with a change of sample design and reference year (`docs/datasets/plfs.md`).
- **Note:** this rule can't fire until a pre-2025 PLFS round is ingested. Until then such claims are NOT_VERIFIABLE (step 1).

**M2_activity_measure**
- **Condition:** not matches(value, F), and matches(value, the neighbour of F on activity_measure). That is, ps+ss ↔ CWS.
- **Example pattern:** "<State>'s unemployment rate is <X>%" (stated or defaulted as ps+ss), where X is the CWS figure.
- **Why MISLEADING:** a different definition of who is unemployed (365-day vs 7-day reference). The number is real; the definition is swapped.

**M3_age_group**
- **Condition:** not matches(value, F), and matches(value, a neighbour of F on age_group).
- **Example pattern:** "Unemployment among <place>'s adults is <X>%", where X is the 15-29 figure.
- **Why MISLEADING:** a narrower or wider population than stated. Youth rates are usually quoted as if they were overall rates.

**M4_sector**
- **Condition:** not matches(value, F), and matches(value, a neighbour of F on sector).
- **Example pattern:** "<State>'s unemployment rate is <X>%" (overall), where X is the urban figure.
- **Why MISLEADING:** an urban or rural figure stated for the whole place.

**M5_sex**
- **Condition:** not matches(value, F), and matches(value, a neighbour of F on sex).
- **Example pattern:** "<Place>'s labour force participation is <X>%", where X is the male figure; or "women's <metric> is <X>%", where X is the person figure.
- **Why MISLEADING:** one sex's figure stated for everyone, or the reverse.

**M6a_national_as_state**
- **Condition:**
  - The claim's place is a State/UT S.
  - Not matches(value, F).
  - matches(value, the All India row with F's other keys).
- **Example pattern:** "<State> has an unemployment rate of <X>%", where X is the All India figure.
- **Why MISLEADING:** a real national figure attributed to one State/UT.

**M6b_state_as_national**
- **Condition:**
  - The claim's place is India.
  - Not matches(value, F).
  - **Exactly one** State/UT row with F's other keys matches.
- **Example pattern:** "India's <metric> is <X>%", where X is one State's figure.
- **Why MISLEADING:** a real state figure presented as national.
- **Risk:** with 36 States/UTs, a coincidental match is far more likely than for the other rules (which have 2–4 neighbours). The eval must report M6b precision separately, and M6b is the first rule to drop if it misfires.

### Precedence rationale
- **M1 first:** the comparison itself is unsound, whatever the slices.
- **M2 next:** it changes the definition of the indicator.
- **M3–M5 next:** they change the population, ordered from the most to the least often misquoted (an assumption to check against the eval set).
- **M6 last:** geography has the most candidate rows, so the most chance coincidences.

When a value matches neighbours on several dimensions, only the highest-precedence rule is reported, so the outcome is deterministic.

### What does not fire a rule
- A value that matches only a row differing from F in **two or more** dimensions is CONTRADICTED. Those matches are hard to explain in one sentence and more likely to be coincidence.
- Rounding within tolerance is SUPPORTED, not misleading. Rounding beyond tolerance is CONTRADICTED.

## Open question for the decider
**Unstated activity measure or age group.** The report publishes several of each (`docs/datasets/plfs.md`).
- (a) Keep NEEDS_CLARIFICATION (current default, rule 5).
- (b) Pick a documented "headline" default from the report, citing the page that presents it as the headline.

This ADR doesn't pick (b)'s values: they must come from the report, not from me.

## Alternatives considered
- **LLM decides "misleading"**: ruled out by ADR 0003. It isn't reproducible and can be injected.
- **Match against any slice (multi-dimension)**: finds more "misleading" cases, but most would be coincidences, and the explanation ("this matches the rural female 15-29 CWS figure") wouldn't convince anyone.
- **"Outdated figure" rule** (a value matching an older period): deferred. Only one PLFS period is ingested (ADR 0011), so it can't be tested yet.
- **No MISLEADING at all** (treat these as CONTRADICTED): simpler, but it calls real published numbers false, which ADR 0005 exists to avoid.

## Consequences
- Good:
  - Every MISLEADING verdict names its rule and cites two rows, so it can be explained and tested.
  - The list is closed, so new behaviour needs a new ADR.
  - Eval claim files record the expected rule (`expected_misleading_rule`).
- Bad / accepted cost:
  - Misleading framings outside these rules come out as CONTRADICTED or SUPPORTED.
  - M6b may misfire.
  - Rules depend on the tolerance ADR (0014), so verdict tests wait for P16.
- Revisit if:
  - The eval shows a rule's precision is poor (measure per rule).
  - Claims often need a rule that isn't on the list.
  - Dataset B adds dimensions PLFS doesn't have.

## Evidence
None yet.

## In an interview
"Misleading" is usually where fact-checkers get subjective, so I made it a closed list of checks a test can pin down. The number has to be a real published value for a neighbouring slice (another definition, age group, sector, sex or geography), and the verdict names which slice. Anything outside the list isn't called misleading, and the riskiest rule is measured separately so I can drop it.
