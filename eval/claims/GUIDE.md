# Writing eval claims: a guide

How to write the first 20 dev claims. The rules they test are in ADR 0012; the format is in `poneglyph/evaluation/claim_file.py` and the templates in `templates/`. This guide contains no values and no example claims. Look up every number yourself in the report, using the table and page references below.

## Before you start
- Copy a template from `templates/` into `dev/dev-NNNN.yaml`, give it the next free id, and replace every TODO.
- Run `make validate-claims` after each file.
- Quote numbers and periods (`'4.2'`, `'2025'`).
- A dimension you leave `null` in `expected_fields` means the claim doesn't state it. ADR 0012 then uses the report's headline default (ps+ss, all ages, person, rural + urban; `docs/datasets/plfs.md`, "Headline definition"), and if that doesn't match, it tries the other values of the unstated dimensions.
- In `expected_evidence`, the first row is the row the verdict rests on. Record that row's own definition (sex, sector, activity measure, age group). For MISLEADING claims, add the row the number really matches as the second row.

## Target mix: 20 claims
| Expected verdict | Count |
|---|---|
| SUPPORTED | 8 |
| CONTRADICTED | 5 |
| MISLEADING_WITHOUT_CONTEXT | 3 |
| NOT_VERIFIABLE | 4 |

### Suggested slots
Each slot is a claim *shape*. You choose the place and the numbers.

**SUPPORTED (8)**
1. A State/UT headline figure (no dimensions stated).
2. The all-India headline figure (no dimensions stated).
3. A figure rounded within tolerance, tagged `rounding`.
4. A figure with the age group unstated whose number is the "15 years and above" value, not the headline "all ages" one. This checks the fallback, which should report which definition matched.
5. A CWS figure where the claim says "current weekly status".
6. A female (or male) figure where the claim says so.
7. An urban (or rural) figure where the claim says so.
8. A figure from the education, social-group or religion tables. Set `breakdown` on the evidence row.

**CONTRADICTED (5)**
1. A plainly wrong number for a headline figure.
2. A figure from an earlier PLFS round presented as 2025, tagged `outdated`.
3. A number stated in the wrong unit, tagged `unit_mix`.
4. An age group stated, but the number belongs to another age group, tagged `age_group_mismatch`. M3 is disabled in v1, so this must come out CONTRADICTED. It checks that a disabled rule stays off.
5. A State/UT's number presented as India's, tagged `state_vs_national`. M6b is disabled in v1, so this is CONTRADICTED too.

**MISLEADING_WITHOUT_CONTEXT (3)**. Each one states the dimension its rule needs.

| Claim | Rule it should hit | Tag | What the claim states → what the number really is |
|---|---|---|---|
| 1 | M2_activity_measure | `activity_measure_mismatch` | states usual status (ps+ss) → the CWS figure, or the reverse |
| 2 | M4_sector | `sector_mismatch` | states a sector, e.g. urban → the rural + urban figure, or another sector |
| 3 | M5_sex | `sex_mismatch` | states a sex, e.g. female → the person figure, or another sex |

- M1_design_change can't fire yet: only PLFS 2025 is ingested.
- M6a_national_as_state is enabled but not in this first 20. Add it in a later batch.

**NOT_VERIFIABLE (4)**
1. A change between a pre-2025 PLFS round and 2025, tagged `design_change`. Only 2025 is stored, so this is NOT_VERIFIABLE today; it becomes M1 once an earlier round is ingested.
2. A rural figure for a place whose rural cells are blank in the report, e.g. Chandigarh (`docs/datasets/plfs.md`, "Footnotes that change meaning").
3. A usual principal status (ps only) figure, tagged `definition_mismatch`. Those tables are in the report but not in the API, so they aren't ingested.
4. A claim about an indicator no stored dataset covers (e.g. a health indicator; dataset B is not ingested).

## Tags to cover at least once
| Tag | Covered by |
|---|---|
| `rounding` | SUPPORTED 3 |
| `outdated` | CONTRADICTED 2 |
| `unit_mix` | CONTRADICTED 3 |
| `age_group_mismatch` | CONTRADICTED 4 |
| `state_vs_national` | CONTRADICTED 5 |
| `activity_measure_mismatch` | MISLEADING 1 |
| `sector_mismatch` | MISLEADING 2 |
| `sex_mismatch` | MISLEADING 3 |
| `design_change` | NOT_VERIFIABLE 1 |
| `definition_mismatch` | NOT_VERIFIABLE 3 |
| `out_of_scope` | **needs an OUT_OF_SCOPE claim**, which is not one of the four verdicts in the mix |
| `ambiguous` | **needs a NEEDS_CLARIFICATION claim** (missing metric, place or period), also outside the mix |

**Your call:** for the last two, either add two claims beyond the 20, or count them in the NOT_VERIFIABLE group of 4 (replacing slots 3 and 4). The validator accepts both outcomes.

## Where each indicator lives in the report
Report: `data/raw/plfs/plfs_2025_annual_report_rev.pdf`. "PDF p." is the page in the PDF file; "Printed" is the page number in the report's footer. Source: `docs/datasets/plfs.md`, "Citation map", which also says what varies from page to page.

| Indicator and definition | Report table | PDF p. | Printed | API file (`data/raw/plfs/`) |
|---|---|---|---|---|
| LFPR, usual status (ps+ss), by State/UT and age group | 16.0 | 142–145 | A-65–A-68 | `plfs_2025_annual_lfpr.json` |
| WPR, usual status (ps+ss), by State/UT and age group | 17.0 | 147–150 | A-70–A-73 | `plfs_2025_annual_wpr.json` |
| UR, usual status (ps+ss), by State/UT and age group | 18.0 | 152–155 | A-75–A-78 | `plfs_2025_annual_ur.json` |
| LFPR, current weekly status, by State/UT | 30 | 275–276 | A-198–A-199 | `plfs_2025_annual_lfpr.json` |
| WPR, current weekly status, by State/UT | 31 | 277–278 | A-200–A-201 | `plfs_2025_annual_wpr.json` |
| UR, current weekly status, by State/UT | 32 | 279–280 | A-202–A-203 | `plfs_2025_annual_ur.json` |
| LFPR, ps+ss, age 15+, by education level and State/UT | 22 | 202–210 | A-125–A-133 | `plfs_2025_annual_lfpr.json` |
| WPR, ps+ss, age 15+, by education level and State/UT | 23 | 211–219 | A-134–A-142 | `plfs_2025_annual_wpr.json` |
| UR, ps+ss, age 15+, by education level and State/UT | 24 | 220–228 | A-143–A-151 | `plfs_2025_annual_ur.json` |
| LFPR, WPR and UR by social group, all-India | 48 | 359–363 | A-282–A-286 | all three |
| LFPR, WPR and UR by religion, all-India | 50 | 365–369 | A-288–A-292 | all three |
| Headline figures (all-India) | Highlights | 18–21 | xiii–xvi | all three |
| Usual principal status (ps) only, not ingested | 16.1 / 17.1 / 18.1 | 146 / 151 / 156 | A-69 / A-74 / A-79 | none |

**Caution from the inspection** (`docs/datasets/plfs.md`): the API sometimes drops a trailing `.0` (e.g. `17` where the report prints `17.0`). Copy numbers as the **report** prints them.
