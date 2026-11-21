# PLFS (Periodic Labour Force Survey) — Annual Report 2025 (January–December 2025)

- Publisher: National Statistics Office, Ministry of Statistics and Programme Implementation (MoSPI), Government of India (report cover, PDF page 2)
- Source page URL:
  - Report PDF: https://www.mospi.gov.in/publications-reports (listed as "वार्षिक रिपोर्ट आवधिक श्रम बल सर्वेक्षण (पीएलएफएस 2025) (जनवरी - दिसंबर 2025)", 5.64 MB, 27-03-2026)
  - Data (API): https://esankhyiki.mospi.gov.in/macroindicators?product=plfs
- File(s) in data/raw/ and SHA-256:
  - `plfs/plfs_2025_annual_report_rev.pdf` — `134bf2de5e4b1142d3bae4899c90ec5be3bf5ec03a2ff4b3f7b0bba34eee0da7`
  - `plfs/plfs_2025_annual_lfpr.json` — `5e7e75909f10174079c0326b1f89c3099733f69870782b3f03c4c9b819741da0`
  - `plfs/plfs_2025_annual_wpr.json` — `0bec471ca4eab1b01a6e8bbc48fa84b968d843f1bbecaf0164c4ff86883cb555`
  - `plfs/plfs_2025_annual_ur.json` — `f18e55d643bccc2dfdcb82909e078c878f3e1bfd7a1c2ca97e905eda24b1ad8c`
- Retrieved on: 2026-11-21 (UTC times per file in `data/raw/manifest.json`)
- Licence (quote the exact text and link): full texts are in `data/raw/manifest.json` (`licence_text`), copied from the pages and checked byte-for-byte.
  - PDF: MoSPI Copyrights Policy, https://www.mospi.gov.in/CopyrightPolicy. It opens: "Material featured on this website, including datasets owned and produced by NSO/MoSPI, and classified as "Category A" under the Guidelines for Statistical Data Dissemination (GSDD) 2026, may be accessed, reproduced, redistributed, adapted and reused for commercial or non-commercial purposes without any registration or prior permission, subject to appropriate attribution." It also requires that modified or adapted data is labelled as such and not presented as official MoSPI statistics.
  - JSON: eSankhyiki "Terms of Use" (dialog in the footer of https://esankhyiki.mospi.gov.in/; it has no URL of its own). Same Category A reuse terms.
  - The eSankhyiki catalogue lists the annual tables as "Released Under: Revised Guidelines for Statistical Data Dissemination (GSDD) (in accordance with NDSAP, 2012)". Inferred: the PLFS tables are "Category A". Neither page names PLFS explicitly.
- Release / round: PLFS 2025, calendar year January–December 2025. Report dated "March, 2026" (cover). The PDF on the site is a revised file (`…PLFS_2025_F_REV_29052026.pdf`, last-modified 29 May 2026). The earlier file `…PLFS_2025_F.pdf` returned HTTP 403 on 2026-11-21. What changed in the revision is not stated.

## Tables used
Source of numbers: the three API JSON files (5,490 records each). The PDF is kept for definitions, footnotes and cross-checks.

| Table / sheet | What it measures | Geography levels | Periods | Unit |
|---|---|---|---|---|
| `plfs_2025_annual_lfpr.json` (= report Table 16.x for state-wise ps+ss) | Labour Force Participation Rate | All India + 36 States/UTs | PLFS 2025 (calendar year) | % |
| `plfs_2025_annual_wpr.json` (= Table 17.x) | Worker Population Ratio | same | same | % |
| `plfs_2025_annual_ur.json` (= Table 18.x) | Unemployment Rate | same | same | % |

The table numbers come from the PDF: Table 16.0 (LFPR) on page 142 and Table 18.0 (UR) on page 152. Table 17.x as WPR is inferred from the sequence and was not opened.

Breakdowns present in every JSON file (from `scripts/inspect_file.py`):
- `gender`: male, female, person
- `sector`: rural, urban, rural + urban
- `weekly_status`: PS+SS, CWS
- `AgeGroup`: 15-29 years, 15-59 years, 15 years and above, All ages, or null
- `religion` and `socialGroup` (each 90 rows), `General_Education` (3,330 rows)

## Definitions
Quoted from the PDF (Annual Report, PLFS 2025):
- **LFPR** (page 40, 2.1.1.1): "The Labour Force Participation Rate (LFPR) is defined as the percentage of persons in the labour force among the persons in the population."
- **WPR** (page 43): "Worker Population Ratio (WPR) is the percentage of persons employed among the persons in the population."
- **UR** (page 55, 2.6.1.1): "Unemployment rate (UR) is defined as the percentage of unemployed persons in the labour force."
- **Usual status (ps+ss)** (page 39): "The labour force according to the usual status (ps+ss) is obtained by considering the usual principal status and the subsidiary status together. The estimate of the labour force in the usual status (ps+ss) includes (a) the persons who either worked or were seeking/available for work for a relatively long part of the 365 days preceding the date of survey and also (b) those persons among the remaining population who had worked at least for 30 days during the reference period of 365 days preceding the date of survey."
- **Current weekly status (CWS)** (page 39): the labour force "according to the current weekly status approach is derived by considering those who worked for at least 1 hour or was seeking/ available for work for at least 1 hour on any day during the 7 days preceding the date of survey."

## How period and geography are encoded
- **Period:** every record has `year_type` "Calendar Year", `year` "PLFS 2025" and `frequency` "Annually". Inferred mapping: period_start 2025-01-01, period_end 2025-12-31, period_label "PLFS 2025 (January - December 2025)". The cover says "(JANUARY - DECEMBER 2025)".
- **Change from earlier rounds:** PDF page 5 (Explanatory Note) says the sampling methodology "was revamped from January 2025". Earlier annual reports used July–June years (e.g. the 2023-24 report covers July 2023–June 2024). Claims comparing 2025 with earlier rounds cross both a period-definition change and a design change.
- **Geography:** `state` has 37 distinct values: "All India" plus 36 States/UTs. Manipur is present.
- **Spellings differ between the API and the PDF.** For example:
  - API "Andaman & Nicobar Islands" vs PDF "Andaman & N. Island"
  - API "All India" vs PDF "all India"

  Geography aliases are needed.
- **Optional fields:** the four optional breakdown fields are null when a record is not broken down by that dimension. Each record belongs to exactly one "slice":
  - AgeGroup only: 1,980
  - AgeGroup + religion: 90
  - AgeGroup + socialGroup: 90
  - General_Education only: 3,330

  In the education slice `AgeGroup` is null. Inferred from the catalogue table titles: these are persons of age 15 years and above.

## Footnotes that change meaning
- **Blank vs zero.** Chandigarh has no rural estimates: the PDF cells are blank (Table 18.0, page 152) and the API simply has no rural rows for those slices (30 rural vs 48 urban rows). Blank means "no estimate", not 0.
- **`0.0` is a published value.** There are 494 records in the UR file, 488 of them in `General_Education` slices, mostly for small States/UTs (Mizoram, Chandigarh, Lakshadweep, Ladakh…). The PDF prints 0.0 too (e.g. Mizoram rural female, Table 18.0). Inferred: many of these are small-sample cells; the report's own note on this was not located yet.
- **Sample design changed from January 2025** (page 5). See above.

## Parsing gotchas
Added during ingestion (P08–P10, P24). Each one: what went wrong, how it was detected (which golden test), how it was fixed.

Observed during P04 inspection (no ingestion code yet):
- **API values are strings and sometimes drop a trailing ".0".** The PDF's Table 18.0 (UR, PS+SS, age 15-29) was compared cell by cell with the API: 304 of 306 cells match as text. The other 2 differ only in format: API "17" vs PDF "17.0" (Punjab) and API "10" vs PDF "10.0" (Sikkim). Compare as Decimal, never as strings. `verify_numbers()` must treat 17 and 17.0 as the same number.
- **Hindi text in the PDF extracts with misordered characters** (font encoding). Use English labels only.
- **`viz_req=true`** returns all rows in one response. Without it the API pages 20 rows at a time (`meta_data.recordPerPage`).

## Parsing difficulty
- **API JSON: easy.** Tidy long format, one value per record, no duplicate keys (checked on the full key of state, gender, sector, AgeGroup, weekly_status, religion, socialGroup and General_Education), all values numeric strings. Work needed: choosing slices, state-name aliases, and string-to-Decimal.
- **Report PDF: medium.** 653 pages, text extractable on 640. pdfplumber extracts the state tables cleanly (page 152: 41 rows × 10 columns with the header rows separate). But tables span several pages and the Hindi text is garbled. It's only needed as a cross-check while the API is available.

## Not ingested (and why)
- [] (decided in ADR 0011)
