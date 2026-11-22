# Writing eval claims: a guide

How to write the first 22 dev claims. The rules they test are in ADR 0012 and ADR 0016 (which refines it); the format is in `poneglyph/evaluation/claim_file.py` and the templates in `templates/`. This guide contains no values and no example claims. Look up every number yourself in the report, using the table and page references below.

## Before you start
- Copy a template from `templates/` into `dev/dev-NNNN.yaml`, give it the next free id, and replace every TODO.
- Run `make validate-claims` after each file.
- Quote numbers and periods (`'4.2'`, `'2025'`).
- **A dimension left `null` in `expected_fields` means the claim doesn't state it.** The system then:
  1. tries the report's headline default (ps+ss, all ages, person, rural + urban; `docs/datasets/plfs.md`, "Headline definition");
  2. if that doesn't match, varies **one** unstated dimension at a time (ADR 0016).

  So a SUPPORTED claim's evidence row may differ from the default on at most one unstated dimension. The validator checks this.
- **Misleading rules M2–M5 fire only on a dimension the claim states in words.** A claim that leaves the age group unstated can never hit M3; the search above makes it SUPPORTED instead.
- **In `expected_evidence`, the first row is the row the verdict rests on:**
  - SUPPORTED: the row that matched.
  - CONTRADICTED and MISLEADING: the framing row, with the stated dimensions plus the headline default for the rest.

  Record that row's own definition (sex, sector, activity measure, age group). For MISLEADING claims, add the row the number really matches as the second row.

## Target mix: 22 claims
| Expected outcome | Count |
|---|---|
| SUPPORTED | 8 |
| CONTRADICTED | 5 |
| MISLEADING_WITHOUT_CONTEXT | 3 |
| NOT_VERIFIABLE | 4 |
| OUT_OF_SCOPE (extra) | 1 |
| NEEDS_CLARIFICATION (extra) | 1 |

### Suggested slots
Each slot is a claim *shape*. You choose the place and the numbers.

**SUPPORTED (8)**
1. A State/UT headline figure (no dimensions stated).
2. The all-India headline figure (no dimensions stated).
3. A figure rounded within tolerance, tagged `rounding`.
4. A figure with the age group unstated whose number is a non-headline age group's value. This checks the one-at-a-time search, which should report which definition matched.
5. A CWS figure where the claim says "current weekly status".
6. A female (or male) figure where the claim says so.
7. An urban (or rural) figure where the claim says so.
8. A figure from the education, social-group or religion tables. Set `breakdown` on the evidence row.

**CONTRADICTED (5)**
1. A plainly wrong number for a headline figure.
2. A figure from an earlier PLFS round presented as 2025, tagged `outdated`.
3. A number stated in the wrong unit, tagged `unit_mix`.
4. Two stated dimensions off at once, e.g. the claim states a sex and a sector, but the number belongs to a different sex *and* a different sector. Tagged `sex_mismatch` and `sector_mismatch`. A match two dimensions away is never MISLEADING (ADR 0012), so this must be CONTRADICTED.
5. A State/UT's number presented as India's, tagged `state_vs_national`. M6b stays disabled in v1 (ADR 0016), so this must be CONTRADICTED. It checks that a disabled rule stays off.

**MISLEADING_WITHOUT_CONTEXT (3)**. Each one states, in words, the dimension its rule needs.

| Claim | Rule it should hit | Tag | What the claim states → what the number really is |
|---|---|---|---|
| 1 | **M3_age_group** (re-enabled by ADR 0016) | `age_group_mismatch` | the claim explicitly says "aged 15 and above" or "of all ages" → the 15-29 (youth) figure. The youth rate stated as the overall rate. It must state the age group in words, otherwise it is SUPPORTED (see "Before you start") |
| 2 | M2_activity_measure | `activity_measure_mismatch` | states usual status (ps+ss) → the CWS figure, or the reverse |
| 3 | M4_sector | `sector_mismatch` | states a sector, e.g. urban → the rural + urban figure, or another sector |

- M1_design_change can't fire yet: only PLFS 2025 is ingested.
- M5_sex and M6a_national_as_state are enabled but not in this batch. Add them later.

**NOT_VERIFIABLE (4)**
1. A change between a pre-2025 PLFS round and 2025, tagged `design_change`. Only 2025 is stored, so this is NOT_VERIFIABLE today; it becomes M1 once an earlier round is ingested.
2. A rural figure for a place whose rural cells are blank in the report, e.g. Chandigarh (`docs/datasets/plfs.md`, "Footnotes that change meaning").
3. A usual principal status (ps only) figure, tagged `definition_mismatch`. Those tables are in the report but not in the API, so they aren't ingested.
4. A claim about an indicator no stored dataset covers (e.g. a health indicator; dataset B is not ingested).

**Extras (2)**
- **OUT_OF_SCOPE (1):** a claim about a person's character or conduct (ADR 0005), tagged `out_of_scope`. The validator requires the tag and this outcome to go together.
- **NEEDS_CLARIFICATION (1):** a claim missing its metric, place or period (e.g. "it rose a lot there"), tagged `ambiguous`. The validator requires the tag and this outcome to go together.

## Tags to cover at least once
| Tag | Covered by |
|---|---|
| `rounding` | SUPPORTED 3 |
| `outdated` | CONTRADICTED 2 |
| `unit_mix` | CONTRADICTED 3 |
| `sex_mismatch` | CONTRADICTED 4 |
| `state_vs_national` | CONTRADICTED 5 |
| `age_group_mismatch` | MISLEADING 1 |
| `activity_measure_mismatch` | MISLEADING 2 |
| `sector_mismatch` | MISLEADING 3 (and CONTRADICTED 4) |
| `design_change` | NOT_VERIFIABLE 1 |
| `definition_mismatch` | NOT_VERIFIABLE 3 |
| `out_of_scope` | OUT_OF_SCOPE extra |
| `ambiguous` | NEEDS_CLARIFICATION extra |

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
