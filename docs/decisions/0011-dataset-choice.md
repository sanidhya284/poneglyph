# 0011. First two datasets: PLFS 2025 annual (A); dataset B open

- Status: Accepted (A); B closed for v1 by 0047
- Date: 2026-11-21
- Prompt: P04

## Context
The project needs two official datasets to start. Dataset A is ingested in Week 1, so it should be the easier one to parse. Both must come from official government or survey-agency hosts with recorded provenance (ADR 0002). Two candidates were downloaded and inspected in P04.

**PLFS 2025 annual** (MoSPI/NSO, calendar year 2025). Facts from `docs/datasets/plfs.md`:
- Tidy JSON from MoSPI's open eSankhyiki API: 3 files (LFPR, WPR, UR), 5,490 records each, All India + 36 States/UTs.
- The report PDF has 653 pages.
- The API matched the report's Table (18.0) on 304 of 306 cells as text. The other 2 are the same numbers formatted differently (API "17" vs PDF "17.0").
- Licence: MoSPI "Category A" terms allow reuse with attribution.

**NFHS-6 (2023-24) fact sheets** (IIPS for MoHFW). Facts from `docs/datasets/nfhs.md`:
- PDF only, 182 pages, 101 indicators, India + 35 States/UTs (Manipur not covered), with an NFHS-5 comparison column.
- pdfplumber's table detection fails on its pages, so it needs line-based parsing.
- The only reuse terms found (the MoHFW website copyright policy) say contents "may not be reproduced partially or fully, without due permission from Department of Health and Family Welfare."

## Decision
**Dataset A = PLFS 2025 annual, from the MoSPI API JSON. Accepted.**
- Ingest **every breakdown the API provides**:
  - All India and every State/UT
  - sex (male/female/person) and sector (rural/urban/rural + urban)
  - usual status (ps+ss) and current weekly status (CWS)
  - all age groups
  - the education, social-group and religion slices
- **A blank cell means no observation row, never 0. A published 0.0 is a real value** and is ingested as 0.0.
- **Citations point users to the report, not the API.** Each observation stores two locators (P08): the API file plus record key, and the report table plus page. The slice → table/page map is in `docs/datasets/plfs.md` ("Citation map").
- The report PDF is kept in `data/raw/` as the citable document and the source of definitions.

**Dataset B: open, to be decided by 15 December 2026.** NFHS is not ingested. See "Open: dataset B".

## Alternatives considered
- **NFHS as A**: the more claim-relevant health indicators, but PDF-only with broken table detection, wrapped labels, glued footnote digits and two rounds per row (`docs/datasets/nfhs.md`), plus an unresolved licence. Too risky for Week 1.
- **PLFS from the report PDF instead of the API**: the PDF is the formal publication and its tables extract cleanly. But it's 653 pages with multi-page tables and garbled Hindi text (`docs/datasets/plfs.md`). The API gives the same numbers already structured; the PDF stays as the citation.
- **PLFS API only, with no report locator**: users couldn't check a value against a published document, and an API response's hash identifies only our download.
- **Only the core PLFS slice (no education/social/religion)**: smaller, but you decided to take every breakdown the API provides.

## Consequences
- Good:
  - Week 1 ingestion works on tidy data with exact decimal strings.
  - The PDF cross-check doubles as a golden test.
  - Every value can be cited to a report table and page.
- Bad / accepted cost:
  - The API response can change without notice. Our raw copy and its hash are the record, and a re-download is a new source row.
  - Some values appear in several slices (e.g. the All India totals also appear under religion "all" and social group "all"; `docs/datasets/plfs.md`), so matching must pick the most specific series for a claim.
  - PLFS changed its sample design and moved to calendar years in 2025 (`docs/datasets/plfs.md`, report page 5). Comparisons with earlier rounds need context rules (ADR 0012).
- Revisit if:
  - MoSPI withdraws or changes the API.
  - The eval set's claims are mostly about indicators PLFS doesn't cover (that would raise the priority of dataset B).

## Open: dataset B
To be decided by **15 December 2026**. Nothing for B is ingested until then.

### a. data.gov.in: NFHS-6 state data with an explicit licence: **not found**
On 2026-11-21 I searched the data.gov.in catalogue by title for "NFHS-6", "NFHS 6" (resources, newest first), "NFHS-VI" and "National Family Health Survey 2023-24". The NFHS-related titles returned were for NFHS-3, NFHS-4 and NFHS-5 (e.g. "All India level and State-wise Key Indicators of NFHS-3 and NFHS-4"). None was for NFHS-6 or 2023-24. No licence text to quote.

### b. Other eSankhyiki datasets with the same terms and API access
Source: the eSankhyiki home page "Macro Indicators" cards (latest period as shown on each card) and each product's published API spec (`/layout/swagger_user_<code>.yaml`), read on 2026-11-21.
- **"Same terms":** the portal's Terms of Use grant open reuse to "Datasets owned and produced by NSO/MoSPI and classified as Category A". Datasets from other Ministries/Departments/Organisations follow their originator's terms. The cards don't state who owns each dataset, so ownership is marked "not shown" unless the product name itself names another body.
- **Format:** every product listed below publishes an OpenAPI spec. The response format was checked only for PLFS (JSON), and the page "Download" button's file format was not checked.
- **Access:** every API spec listed says the token is optional (guest access), except Biomedical Waste, whose spec mentions bearer auth without that sentence.

State-level (the API spec has a `state` filter):

| Product (portal name) | Code | Latest period shown | Originator per portal |
|---|---|---|---|
| National Accounts Statistics (Base Year: 2022-23) | nas | Q1 (April-June), FY 2026-27 | not shown |
| Consumer Price Index (Base: 2024 = 100) | cpi | October, 2026 | not shown |
| Periodic Labour Force Survey | plfs | October 2026 (card); annual: PLFS 2025 (API) | not shown on the card; the report cover says NSO/MoSPI |
| Annual Survey of Unincorporated Sector Enterprises | asuse | April 2026 – June 2026 | not shown |
| Annual Survey of Industries | asi | 2023-24 | not shown |
| Time Use Survey | tus | January-December, 2024 | not shown |
| Women and Men in India | gender | 2024-25 | not shown |
| Household Consumption Expenditure Survey | hces | 2023-2024 | not shown |
| Situation Assessment of Agri. Households/ Land & Livestock Holdings (77th Round) | nss77 | 2019 | not shown |
| Multiple Indicator Survey (78th Round) | nss78 | 2020-2021 | not shown |
| Consumer Price Index for Agricultural Labourers & Rural Labourers (Base Year: 2019) | cpialrl | September, 2026 | not shown |
| Survey on AYUSH (NSS 79th Round) | nss79 | 2022-23 | not shown |
| Comprehensive Modular Survey: Telecom (CMST) (NSS 80th Round) | nss80 | January to March 2025 | not shown |
| Drinking Water, Sanitation, Hygiene and Housing Condition in India (NSS 76th Round) | nss76 | July to December 2018 | not shown |
| Household Social Consumption on Education in India (NSS 75th Round) | nss75e | July 2017 - June 2018 | not shown |
| Persons with Disabilities in India (NSS 76th Round) | nss76c | July to December 2018 | not shown |
| Health in India (NSS 75th Round) | nss75 | July 2017 – June 2018 | not shown |
| Unincorporated Non-Agricultural Enterprises in India (NSS 73rd Round) | nss73 | July 2015 – June 2016 | not shown |
| Services Sector Enterprises in India (NSS 74th Round) | nss74 | July 2016 – June 2017 | not shown |
| Domestic Tourism in India (NSS 72nd Round) | nss72t | July 2014 – June 2015 | not shown |
| Education in India (NSS 71st Round) | nss71 | January – June, 2014 | not shown |
| Health in India (NSS 71st Round) | nss71h | January – June, 2014 | not shown |
| 6th Minor Irrigation Census | irrigation | 2017-18 | not shown |
| All India Survey on Higher Education | aishe | 2021-22 | name implies another body; terms not checked |
| Unified District Information System for Education Plus (UDISE+) | udise | Academic Year: 2024-25 | name implies another body; terms not checked |
| Renewable Power (Installed Capacity) | mnre | as on July, 2026 | API title says MNRE; terms not checked |
| National Family Health Survey | nfhs | 2019-21 (card shows IMR) | NFHS is IIPS/MoHFW, so the same licence question as B applies |
| Inventory on Biomedical Waste Management | bmw | 2024 | not shown; API may need auth |

National only (no `state` filter): Index of Industrial Production (iip, September 2026); Wholesale Price Index (wpi, October 2026); Reserve Bank of India (rbi, June 2025); Index of Services Production – Trial Series (isp, August 2026-27); Input PPI (ippi, October 2026); Service PPI (sppi, Q1 2026-27); Output PPI (oppi, October 2026).

No API spec at the usual path: Environment Statistics, Energy Statistics India, 6th/5th/4th Economic Census, CAMS (NSS 79th Round), CMSE (NSS 80th Round), AIDIS (NSS 77 Round), Household Expenditure on Services and Durable Goods (NSS 72nd Round).

### c. Permission request for NFHS-6
Draft in `docs/datasets/nfhs-permission-request.md`, addressed to IIPS (contacts from the fact sheets, page 6) with MoHFW in copy. Not sent; you send it.

## Evidence
None yet.

## In an interview
I picked the dataset that was already machine-readable for Week 1. I proved the API and the published PDF agree cell by cell, and I made every value citable to a report table and page so users never have to trust an API. The health survey would be more interesting, but its only stated terms require permission, so dataset B stays open until the licence is cleared rather than shipping data we may not be allowed to show.
