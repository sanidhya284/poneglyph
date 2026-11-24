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
| `plfs_2025_annual_lfpr.json` | Labour Force Participation Rate | All India + 36 States/UTs (religion/social group: All India only) | PLFS 2025 (calendar year) | % |
| `plfs_2025_annual_wpr.json` | Worker Population Ratio | same | same | % |
| `plfs_2025_annual_ur.json` | Unemployment Rate | same | same | % |

Per ADR 0011, every breakdown the API provides is ingested (from `scripts/inspect_file.py`):
- `gender`: male, female, person
- `sector`: rural, urban, rural + urban
- `weekly_status`: PS+SS, CWS
- `AgeGroup`: 15-29 years, 15-59 years, 15 years and above, All ages, or null
- `religion` and `socialGroup`: each 90 rows, All India only
- `General_Education`: 3,330 rows

### Citation map: API slice → report table and page
Users must be able to check a value in the report, so P08 stores two locators per observation: the API file plus record key, and the report table plus page.
- "PDF p." is the page number in the PDF file.
- "Printed" is the page number printed in the report's footer (Appendix A numbering).
- Page ranges were read from the table headings on every page (2026-11-21 scan of the PDF).
- Each table has one page per value of the "varies by page" column. States/UTs are rows; sector × sex are columns, except where stated.

| API file(s) | API slice (fields not listed are null) | Report table | Varies by page | PDF p. | Printed |
|---|---|---|---|---|---|
| lfpr | weekly_status PS+SS, AgeGroup set | Table (16.0) LFPR, usual status (ps+ss), each State/UT | age group: 15-29, 15-59, 15 years and above, all ages | 142–145 | A-65–A-68 |
| wpr | same | Table (17.0) WPR, usual status (ps+ss), each State/UT | same order | 147–150 | A-70–A-73 |
| ur | same | Table (18.0) UR, usual status (ps+ss), each State/UT | same order | 152–155 | A-75–A-78 |
| lfpr | weekly_status CWS, AgeGroup set | Table (30) LFPR, current weekly status, each State/UT | age group: 15 years and above, all ages | 275–276 | A-198–A-199 |
| wpr | same | Table (31) WPR, current weekly status, each State/UT | same order | 277–278 | A-200–A-201 |
| ur | same | Table (32) UR, current weekly status, each State/UT | same order | 279–280 | A-202–A-203 |
| lfpr | General_Education set (PS+SS, persons 15+) | Table (22) LFPR, ps+ss, age 15+, by highest education level, each State/UT | sector × sex (education levels are columns) | 202–210 | A-125–A-133 |
| wpr | same | Table (23) WPR, same | same | 211–219 | A-134–A-142 |
| ur | same | Table (24) UR, same | same | 220–228 | A-143–A-151 |
| all three | socialGroup set (All India, PS+SS, age 15+ and all ages) | Table (48) LFPR, WPR and UR by usual status (ps+ss) for each social group, all-India | social group: scheduled tribe, scheduled caste, other backward classes, others, all | 359–363 | A-282–A-286 |
| all three | religion set (All India, PS+SS, age 15+ and all ages) | Table (50) LFPR, WPR and UR by usual status (ps+ss) for major religious groups, all-India | religion: Hinduism, Islam, Christianity, Sikhism, all | 365–369 | A-288–A-292 |

Notes on the map:
- **Every page verified (2026-11-22).** Every page range and table number above was read from the page headings, and the order within each table was read from every page:
  - Tables 16.0–18.0 (by age: 15-29, 15-59, 15 years and above, all ages) and 30–32 (15 years and above, all ages);
  - Tables 48/50 (by group);
  - all 27 pages of Tables 22–24 (rural male, female, persons; urban …; rural+urban …).

  Nothing in the map is inferred. `poneglyph/ingest/plfs_report_map.py` encodes this map; printed page "A-n" = PDF page − 77.
- In Tables 48 and 50 each page has the three indicators as rows (LFPR, WPR, UR for "persons of age 15 years and above" and "persons of all age") and sector × sex as columns.
- **Values duplicated across slices.** The "all" page of Table 48 or 50 repeats the overall All India totals. In the API those values appear three times: under `socialGroup: "all"`, under `religion: "all"`, and in the AgeGroup-only slice.
- **Tables not in the API.** The report also has usual principal status (ps) only tables: (16.1) p146, (17.1) p151, (18.1) p156, all ages. The API's `weekly_status` has only PS+SS and CWS, so these have no API rows.

## Definitions
Quoted from the PDF (Annual Report, PLFS 2025):
- **LFPR** (page 40, 2.1.1.1): "The Labour Force Participation Rate (LFPR) is defined as the percentage of persons in the labour force among the persons in the population."
- **WPR** (page 43): "Worker Population Ratio (WPR) is the percentage of persons employed among the persons in the population."
- **UR** (page 55, 2.6.1.1): "Unemployment rate (UR) is defined as the percentage of unemployed persons in the labour force."
- **Usual status (ps+ss)** (page 39): "The labour force according to the usual status (ps+ss) is obtained by considering the usual principal status and the subsidiary status together. The estimate of the labour force in the usual status (ps+ss) includes (a) the persons who either worked or were seeking/available for work for a relatively long part of the 365 days preceding the date of survey and also (b) those persons among the remaining population who had worked at least for 30 days during the reference period of 365 days preceding the date of survey."
- **Current weekly status (CWS)** (page 39): the labour force "according to the current weekly status approach is derived by considering those who worked for at least 1 hour or was seeking/ available for work for at least 1 hour on any day during the 7 days preceding the date of survey."

## Headline definition (default for unstated dimensions, ADR 0012)
The report's "Highlights" section (PDF pages 17–27, printed xii–xxii) opens: "Some of the key results at the all-India level for the period January 2025 - December 2025 emerging from PLFS are highlighted below." (PDF page 18).
- **Activity measure: usual status (ps+ss).** The three headline sections are "A. Labour Force in usual status (ps+ss)" (PDF page 18), "B. Workforce", whose figures are "Worker Population Ratio (WPR) in usual status (ps+ss)" (PDF page 19), and "C. Unemployment Rate in usual status (ps+ss)" (PDF page 20). CWS appears only as a time series in section "E. Time Series of Key Labour Force indicators in Current Weekly …" (from PDF page 25).
- **Age group: all ages.** Each section's lead figure is unqualified ("Labour Force Participation Rate (LFPR) in usual status (ps+ss) in India: …"), and its side label reads "for persons of all ages" (LFPR PDF page 18, WPR PDF page 19, UR PDF page 20). The figures for 15-29 years and 15 years and above follow as separate items.
- **Sex: person. Sector: rural + urban.** The lead figure is for "India" with no sex or sector qualifier; rural/urban and male/female values are shown beside it as breakdowns (PDF pages 18–20).
- **Geography:** the Highlights are all-India only. For a State/UT the same dimension defaults apply. That is inferred: the report doesn't state a state-level headline.

So the default framing is **ps+ss, all ages, person, rural + urban**. The values themselves are not copied here.

### The press release headlines a different age group: 15 years and above
MoSPI's PIB press release for this report, "Periodic Labour Force Survey (PLFS) Annual Report, 2025 [January, 2025 – December, 2025]", posted 27 Mar 2026 by PIB Delhi (https://www.pib.gov.in/PressReleasePage.aspx?PRID=2246009&lang=1&reg=3, read 2026-11-22), headlines all three indicators for **persons of age 15 years and above**, in usual status (ps+ss). Its section headings, quoted:
- **LFPR:** "1. Stable Labour Force Participation Rate (LFPR) for persons of age 15 years and above"
- **WPR:** "2. Worker Population Ratio (WPR) for persons of age 15 years and above remains sustained"
- **UR:** "3. Unemployment Rates (UR) reflect stability and improvement for persons of age 15 years and above"

The bullet points above those sections use the same age group, e.g. "Labour Force Participation Rate (LFPR) in usual status (ps+ss) for persons of age 15 years and above …". The release names usual status (ps+ss) throughout. So the report's Highlights lead with all ages, while the press release leads with 15 years and above. ADR 0018 accepts both for a claim that doesn't state an age group.

## How period and geography are encoded
- **Period:** every record has `year_type` "Calendar Year", `year` "PLFS 2025" and `frequency` "Annually". The report defines the survey period on PDF page 32: "…the current Annual Report of the Periodic Labour Force Survey is being brought out using data collected during the survey period January–December 2025". PDF page 5 adds that the survey period "has been shifted from the usual July-June cycle to January-December cycle, with effect from 2025".
  - Observations are stored with period_start 2025-01-01, period_end 2025-12-31 and period_label "January–December 2025".
  - The ingester accepts only `year_type` "Calendar Year" with `year` "PLFS 2025". Anything else is counted as unparseable.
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

P07 (geographies; `poneglyph/ingest/geographies.py`):
- **API records have State/UT names but no codes.** The codes come from a second API response, the portal's filter list (`data/raw/plfs/plfs_api_filters_lfpr_annual_calendar.json`, `state_code`, 99 = All India). state_codes 33 and 34 are not used; Dadra & Nagar Haveli & Daman & Diu is 38 (ADR 0019). Detected by reading the file; covered by `test_codes_come_from_the_api_state_code_list`.
- **The PDF spells seven geography names differently from the API:** "Andaman & N. Island", "all India", "all-India", "Tamilnadu", "D & N. Haveli & Daman & Diu", "Puduchery", "Jammu&Kashmir". Found by scanning the first column of the State/UT tables. Each is stored as an alias; covered by `test_every_pdf_spelling_resolves_to_the_same_row_as_its_api_name`.
- **One table row wraps across two lines** in the PDF extraction ("Dadra & Nagar Haveli &" + "Daman & Diu"), which looks like a separate name. It's not a spelling and is not stored as an alias; a PDF parser must join wrapped rows.
- **Several spellings normalise to one alias** ("All India", "all India", "all-India"; "Jammu & Kashmir", "Jammu&Kashmir"). The loader stores each alias once. Detected by `test_loading_twice_creates_nothing_new`.
- **The report also says just "India" for the nation** (P14). The Highlights use "India" as a place, e.g. "persons of age 15-29 years in India: 41.4%" (PDF page 19). Elsewhere the PDF uses "all India" (283 times), "all-India" (212), "All India" (22), "All-India" (2) and "INDIA" (4). "Bharat" does not occur. The loader adds "India" as an alias of All India (`NATIONAL_SPELLINGS`). Found by a text scan of every PDF page; covered by `test_plain_national_forms_resolve_to_all_india`.

P08 (PLFS ingestion; `poneglyph/ingest/plfs.py`):
- **Education rows have `AgeGroup` null in the API.** Tables 22–24 are titled "…for persons of age 15 years and above…", so these rows are stored with age group `15_plus`. Detected by inspection; covered by `test_education_rows_are_stored_as_age_15_plus`.
- **Zero is written both "0.0" and "0".** The API's dropped trailing ".0" also applies to zero, so a test counting only "0.0" strings under-counted Mizoram's zeros (43 vs 46). Values are compared as Decimal; both are stored as zero. Detected by `test_published_zero_is_stored_as_a_value`.
- **Blank cells are absent from the API, not empty.** Blanks are counted per indicator as places with values in the same breakdown group but none in a series. The full data gives 18 per indicator, all of them Chandigarh's rural cells.
- **Labels are mapped with explicit tables:** "PS+SS" / "CWS"; "15-29 years", "15-59 years", "15 years and above", "All ages"; "rural + urban" → rural_urban; and so on. An unknown label is unparseable. The full data has 0 unparseable records out of 16,470.
- **Golden check (P09):** 20 cells read from the PDF (tests/golden/plfs.yaml), including the Chandigarh rural blank and a published 0.0 (Mizoram rural female UR 15+), all match the ingested values exactly. No API/PDF disagreement was found in those cells.
- **"Tamilnadu" is not used everywhere.** The main State/UT tables (16.0–18.0, 30–32) print "Tamil Nadu"; "Tamilnadu" appears in other tables (e.g. from PDF page 317). Golden cells use the spelling printed on their page.

## Parsing difficulty
- **API JSON: easy.** Tidy long format, one value per record, no duplicate keys (checked on the full key of state, gender, sector, AgeGroup, weekly_status, religion, socialGroup and General_Education), all values numeric strings. Work needed: choosing slices, state-name aliases, and string-to-Decimal.
- **Report PDF: medium.** 653 pages, text extractable on 640. pdfplumber extracts the state tables cleanly (page 152: 41 rows × 10 columns with the header rows separate). But tables span several pages and the Hindi text is garbled. It's only needed as a cross-check while the API is available.

## Not ingested (and why)
- Usual principal status (ps) only tables 16.1, 17.1, 18.1: not in the API (see the citation map).
- Blank cells (e.g. Chandigarh rural): no estimate is published, so no observation row is created. Never stored as 0. A published `0.0` is a real value and is ingested (ADR 0011).
