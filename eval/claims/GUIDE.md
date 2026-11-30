# Writing eval claims: a guide

How to write the first 22 dev claims. The rules they test are in ADR 0012, refined by ADR 0016, ADR 0017 and ADR 0018; the format is in `poneglyph/evaluation/claim_file.py` and the templates in `templates/`. This guide contains no values and no example claims. Look up every number yourself in the report, using the table and page references below.

## Before you start
- **Worksheet:** `eval/claims/worksheet.md` fixes the facts, value and unit for each slot below, with values from the database, each re-read from the PDF.
  - **Its expected verdicts are spec labels:** computed from the ADR rules (0012, 0014, 0016, 0017, 0018, 0029) in the script, independently of the engine. `decide()` is run only to report; any disagreement is listed in `worksheet-disagreements.md` and never changes a label. So worksheet claims test extraction + matching + the engine end to end against the spec.
  - **The friend's blind claims stay the independent check.**
  - **`worksheet-for-chatgpt.txt`** is the same list without verdicts, for drafting the sentences (set `phrasing: llm_assisted` on claims drafted that way).
  - **Regenerate** all three with `uv run python scripts/build_claim_worksheet.py`.
  - **The 22 slots are written:** `eval/claims/dev/dev-0001` … `dev-0022`, one per slot in worksheet order, from ChatGPT's sentences (`phrasing: llm_assisted`, `constructed: worksheet`). `scripts/make_dev_claims_from_worksheet.py` wrote them, with each evidence row looked up in the database and its value checked against the worksheet.
- **Held-out test worksheet:** `test-worksheet.md` (and `test-worksheet-for-chatgpt.txt`, ids T01–T22) has the same 22 slots and spec labels, built with `uv run python scripts/build_claim_worksheet.py --split test`. No slot shares a fact with the dev worksheet (indicator, place and group; or topic, place and wording); the script checks it and fails on any overlap.
  - Its claim files go in `eval/claims/test/` (`test-NNNN.yaml`, `constructed: worksheet`, `phrasing: llm_assisted`). They are created once, before the lock, on your explicit instruction (CLAUDE.md rule 10): the sentences are checked against the test worksheet for drift, the files written and 5 shown with their PDF pages, then after your OK the lock is written (`uv run python -m poneglyph.evaluation.lock --write`) and merged.
  - After the lock, the files and the lock are never edited except by a commit whose message starts with `UNLOCK-TEST:` and gives a reason (e.g. adding the friend's blind claims). CI runs `make test-lock` with the commit range and fails otherwise; the harness refuses `--split test` unless the lock matches.
  - The test split is never used for tuning. Any change to the pipeline, the prompts or the scoring rule after the lock means the test set is rerun, and the report records that it was a rerun.
- **`constructed`** says how a claim was made: `worksheet` (from the worksheet), `hand_written` (yours, without it) or `friend_written` (written blind by someone else). Reports can then split them.
- Once a claim is written, add its id to `eval/claims/smoke.txt` if it should be in the CI smoke set (`make eval-smoke`). Only dev claim ids are allowed there.
- Run `make new-claim` and pick the slot you're filling: it writes `dev/<next id>.yaml` from the right template, pre-fills only the verdict (and the tag and misleading rule this guide fixes for that slot), and lists every field's allowed values. Then replace every TODO. (Copying a template by hand still works.)
- Run `make validate-claims` after each file. It reports any field still set to TODO.
- `phrasing` is `human` if the claim's wording is your own, or `llm_assisted` if you drafted or reworded it with an LLM's help. Every eval metric is reported for both separately (ADR 0031).
- `unit` is one of `percent | percentage_points | count | other`, as the claim states it. `approximate` is `true` when the claim hedges its number ("about", "nearly", "over"...), else `false`. `out_of_scope` is `true` only for the OUT_OF_SCOPE claim.
- Quote numbers and periods (`'4.2'`, `'2025'`).
- **A dimension left `null` in `expected_fields` means the claim doesn't state it** (ADR 0017, ADR 0018):
  - An unstated **sector or sex means the headline default**: rural + urban, person (`docs/datasets/plfs.md`, "Headline definition").
  - An unstated **age group** accepts **all ages** (the report's headline) or **15 years and above** (the press release's headline).
  - An unstated **activity measure** accepts ps+ss or CWS.
  - So a SUPPORTED claim's evidence row must be at the default for unstated sex and sector, and at one of the accepted values for unstated age group and activity measure. The validator checks this.
- **Misleading rules M3–M5 fire on a stated or a defaulted dimension.** "The unemployment rate in <State> is <youth figure>" is MISLEADING via M3 without the claim saying "all ages". **M2 fires only when the claim states the activity measure.**
- **Quoting the "15 years and above" figure without stating an age is SUPPORTED** (ADR 0018), so it can't be an M3 claim. For M3, use the 15-29 or 15-59 figure.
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
4. A "15 years and above" LFPR or WPR figure with the age group **unstated** (the press-release headline, ADR 0018). The response should name the age group that matched. Optionally make the measure unstated too and use the CWS figure, to cover the activity-measure search as well.
5. A CWS figure where the claim says "current weekly status".
6. A female (or male) figure where the claim says so.
7. An urban (or rural) figure where the claim says so.
8. A figure from the education, social-group or religion tables. Set `breakdown` on the evidence row.

**CONTRADICTED (5)**
1. A plainly wrong number for a headline figure.
2. A figure from an earlier PLFS round presented as 2025, tagged `outdated`.
3. A number stated in the wrong unit, tagged `unit_mix`: the number is also wrong for the unit it states (e.g. a rate given in an unusual unit). If the number is right and only the unit's wording is off ("points" for a level), the claim is SUPPORTED (ADR 0014), so it doesn't fit this slot.
4. Two stated dimensions off at once, e.g. the claim states a sex and a sector, but the number belongs to a different sex *and* a different sector. Tagged `sex_mismatch` and `sector_mismatch`. A match two dimensions away is never MISLEADING (ADR 0012), so this must be CONTRADICTED.
5. A State/UT's number presented as India's, tagged `state_vs_national`. M6b stays disabled in v1 (ADR 0016), so this must be CONTRADICTED. It checks that a disabled rule stays off.

**MISLEADING_WITHOUT_CONTEXT (3)**. Each one states, in words, the dimension its rule needs.

| Claim | Rule it should hit | Tag | What the claim states → what the number really is |
|---|---|---|---|
| 1 | **M3_age_group** | `age_group_mismatch` | the natural pattern: the youth (15-29) figure quoted as "the unemployment rate" of a place, with no age group mentioned. Leave `age_group` null; the framing row is the all-ages row (ADR 0017) |
| 2 | M2_activity_measure | `activity_measure_mismatch` | the claim states the measure in words (usual status / current weekly status) → the other measure's figure. M2 needs the measure stated |
| 3 | M4_sector | `sector_mismatch` | e.g. the urban figure quoted as a place's rate with no sector mentioned (framing row: rural + urban), or a stated sector → another sector's figure |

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
