# 0011. First two datasets: PLFS 2025 annual (A) and NFHS-6 fact sheets (B)

- Status: Proposed
- Date: 2026-11-21
- Prompt: P04

## Context
The project needs two official datasets to start. Dataset A is ingested in Week 1, so it should be the easier one to parse. Both must come from official government or survey-agency hosts with recorded provenance (ADR 0002). Two candidates were downloaded and inspected in P04 (details in `docs/datasets/plfs.md` and `docs/datasets/nfhs.md`):

- **PLFS 2025 annual** (MoSPI/NSO, calendar year 2025). Two forms:
  - Tidy JSON from MoSPI's open eSankhyiki API: 3 files (LFPR, WPR, UR), 5,490 records each, All India + 36 States/UTs.
  - The 653-page report PDF.
  - The API matched the PDF's Table 18.0 on 304 of 306 cells as text. The remaining 2 are the same numbers formatted differently (17 vs 17.0).
  - Licence: MoSPI "Category A" terms allow reuse with attribution.
- **NFHS-6 (2023-24) fact sheets** (IIPS for MoHFW):
  - PDF only, 182 pages, 101 indicators for India + 35 States/UTs, with an NFHS-5 comparison column.
  - pdfplumber's table detection fails on its pages, so it needs line-based parsing.
  - Licence on the MoHFW site where the file is hosted: "Contents of this website may not be reproduced partially or fully, without due permission from Department of Health and Family Welfare."

## Decision (proposed)
- **Dataset A = PLFS 2025 annual, from the API JSON.** Tables (slices):
  - LFPR, WPR and UR (one JSON file each), All India and every State/UT.
  - gender male/female/person × sector rural/urban/rural + urban.
  - weekly_status PS+SS and CWS.
  - AgeGroup "15 years and above", "15-29 years", "15-59 years" and "All ages".
  - Only records whose religion, socialGroup and General_Education are all null (the "AgeGroup only" slice).

  The report PDF is kept as the citable document and for definitions. Each ingested value records its API file and the matching report table (e.g. Table 18.0).
- **Dataset B = NFHS-6 fact sheets ("<Geography> - Key Indicators").** Only the NFHS-6 Urban/Rural/Total columns, for India and the 35 States/UTs. The indicator subset is to be chosen in P09/P10 from the eval claims.
  - **Precondition:** the licence question below must be resolved before NFHS values are shown to users.
- **Not ingested now:**
  - PLFS religion, social-group and education slices. They're large (3,510 records per indicator), and education cells hold many small-sample 0.0 values. Revisit after A works.
  - The NFHS-5 column in the NFHS-6 fact sheets. It's a different round, and a value should be sourced from that round's own publication.

## Alternatives considered
- **NFHS as A**: the more claim-relevant health indicators, but PDF-only with broken table detection, wrapped labels, glued footnote digits and two rounds per row. Too risky for Week 1.
- **PLFS from the report PDF instead of the API**: the PDF is the formal publication and the tables extract cleanly. But it's 653 pages with multi-page tables and garbled Hindi text. The API gives the same numbers already structured.
- **PLFS API only, no PDF**: an API response isn't a published document, its SHA-256 identifies only our download, and it lacks definitions. Keeping the PDF gives a stable citation.
- **NFHS-5 (2019-21) instead of NFHS-6**: older. Its official files weren't evaluated in this step.

## Consequences
- Good:
  - Week 1 ingestion works on tidy data with exact decimal strings.
  - The PDF cross-check gives a golden test for free (the Table 18.0 comparison).
  - Two very different source formats exercise the provenance model early.
- Bad / accepted cost:
  - The API response can change without notice. Our raw copy and its hash are the record, and a re-download is a new source row.
  - The PLFS design and period changed in 2025 (calendar year, revamped sample). Comparisons with pre-2025 rounds need explicit context rules (ADR 0012).
  - NFHS parsing is the hardest ingestion work in the plan.
- Revisit if:
  - MoSPI withdraws or changes the API.
  - The NFHS licence can't be cleared (then B is replaced, e.g. by another MoSPI Category A dataset).
  - The eval set's claims are mostly about indicators that neither dataset covers.

## Open questions for the decider
1. **NFHS licence.** The only terms found (MoHFW website copyright policy) require permission to reproduce. Should we (a) write to MoHFW/IIPS for permission, (b) check IIPS's own terms once `nfhsiips.in` has a valid certificate, or (c) pick a different dataset B?
2. **PLFS slices.** Confirm the "AgeGroup only" slice for A, or include social-group/religion now.
3. **NFHS-6 period encoding.** Fieldwork ran May 2023 – December 2024 (IIPS release page). Should period_start/period_end be the fieldwork months, with period_label "NFHS-6 (2023-24)"?

## Evidence
None yet.

## In an interview
I picked the dataset that was already machine-readable for Week 1. I proved the API and the published PDF agree cell by cell before trusting it, and I kept the PDF as the citable source. The health survey is more interesting for fact-checking, but it's PDF-only with a restrictive licence, so it goes second and only after the licence is cleared.
