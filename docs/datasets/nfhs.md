# NFHS-6 (National Family Health Survey) — India and State/UT Fact Sheets, 2023-24

- Publisher: International Institute for Population Sciences (IIPS), Mumbai, the nodal agency designated by the Ministry of Health and Family Welfare (PDF page 6 "Suggested citation", page 25 "Introduction"). The file was downloaded from the MoHFW Department of Health & Family Welfare website.
- Source page URL: https://master-mohfw-dohfw.digifootprint.gov.in/documents/publications?page=1 (listed as "NFHS-6 (2023-24) Fact Sheets", 29.05.2026, 46.68 MB). That page is linked from the PIB release "Union Health Ministry Releases National Family Health Survey – 6" (29 May 2026).
- File(s) in data/raw/ and SHA-256:
  - `nfhs/nfhs6_factsheets_india_states.pdf` — `6b7d4eef047ddc5f37b6afa3935dab997a3b7ffff51ceb609eead44c34e25994`
- Retrieved on: 2026-11-21 (17:04:42Z)
- Licence (quote the exact text and link): MoHFW Copyright Policy, https://master-mohfw-dohfw.digifootprint.gov.in/policies/copyright-policy. It begins: "Contents of this website may not be reproduced partially or fully, without due permission from Department of Health and Family Welfare." The full text is in `data/raw/manifest.json`.
  - **This is a restriction, not an open licence.**
  - The PDF itself (pages 3–6 checked: page 6 has the citation and contacts) states no reuse terms.
  - IIPS's own site (`nfhsiips.in`) could not be checked: its TLS certificate expired on 16 Nov 2026.
- Release / round: NFHS-6. The IIPS release page (https://www.nfhsiips.in/nfhsuser/release-details.php, read on 2026-11-21 over its expired certificate with the server key pinned) says "NFHS-6 fieldwork was carried out between May 2023 and December 2024". The matching passage in the PDF intro is partly lost in text extraction. Fact sheets released 29 May 2026. The intro says results cover India and each State/UT "except Manipur".

## Tables used
| Table / sheet | What it measures | Geography levels | Periods | Unit |
|---|---|---|---|---|
| "<Geography> - Key Indicators" (3 pages per geography; India on PDF pages 26–28, Bihar on 43–45) | 101 numbered indicators (population and household profile, adults' characteristics, marriage and fertility, family planning, maternal and child health, …, tobacco and alcohol) | India + 35 States/UTs (table of contents, PDF page 21: 36 numbered entries) | NFHS-6 (2023-24) Urban / Rural / Total; NFHS-5 (2019-21) Total | mostly %; some are not % (e.g. 18. "Total fertility rate (children per woman)") |

The unit is in each indicator's label, e.g. "(%)" or "(children per woman)".

## Definitions
The indicator labels carry the definitions (e.g. "16. Women age 20-24 years married before age 18 years (%)"). Footnotes are numbered, and the number is printed directly against the text. As printed on the India pages (PDF page 26 and 27):
- 1: "Piped water into dwelling/yard/plot, piped to neighbour, public tap/standpipe, tube well or borehole, protected dug well, protected spring, rain water, tanker truck, cart with …" (continues on the next line)
- 2: "Any method includes other methods that are not shown separately; Any modern method includes other modern methods that are not shown separately."
- 3: "Unmet need for family planning refers to fecund women who are not using contraception but who wish to postpone the next birth (spacing) or stop childbearing …" (continues)
- 12 / 13 / 14: "Below -2 standard deviations, based on the WHO standard." / "Below -3 standard deviations, based on the WHO standard." / "Above +2 standard deviations, based on the WHO standard."
- 15–19 (page 28) are also present. 15: "Excludes pregnant women and women with a birth in the preceding 2 months."; 19: "Spousal violence is defined as physical and/or sexual violence."

## How period and geography are encoded
- **Period:** column headers "NFHS-6 (2023-24)" with Urban / Rural / Total, and "NFHS-5 (2019-21)" with Total only. Each row therefore holds values from **two survey rounds**. Inferred period for NFHS-6: start of fieldwork to end of fieldwork. The exact dates are still to confirm from a readable source before ingestion; never guessed.
- **Geography:** the sheet title "<Name> - Key Indicators" (e.g. "Bihar - Key Indicators", "India - Key Indicators"). The table of contents uses "NCT of Delhi", where PLFS uses "Delhi", so aliases are needed.
- **Page numbers:** printed page numbers in the table of contents are offset from PDF page numbers by 22 (printed 21 → PDF 43 for Bihar).

## Footnotes that change meaning
- Footnote markers are digits glued to the label text: "improved drinking-water source1 (%)", "Any method2 (%)", "Total unmet need3 (%)". A careless parser could read "source1" as part of the number.
- The NFHS-5 column is a different survey round (2019-21) shown for comparison. It is not an NFHS-6 value.
- Manipur is excluded from NFHS-6 (intro, PDF page 25).
- No small-sample markers (values in brackets, "*", "na") were found on the India (26–28) or Bihar (43–45) pages. **Other States/UTs were not checked.**

## Parsing gotchas
Added during ingestion (P08–P10, P24). Each one: what went wrong, how it was detected (which golden test), how it was fixed.

Observed during P04 inspection (no ingestion code yet):
- **pdfplumber's table detection does not work on these pages.** On page 43 it found 6 "tables" in which several indicator rows are merged into one cell, and labels are split from their values. Parse the text lines instead: "NN. label (unit) urban rural total nfhs5".
- **Wrapped labels:** a long label wraps onto two lines and its numbers sit on the line in between. For example, page 28:
  - "96. Ever-married women age 18-49 years who have experienced physical violence during any"
  - "2.3 2.9 2.7 3.1"
  - "pregnancy (%)"
- **59 of 182 pages have no extractable text.** That's pages 7–20 plus one page in every four-page block per geography (inferred to be charts or cover images).
- **Lost text:** some introduction text near graphics is lost in extraction (page 25 has fragments like "like NFHS-4 and NFHS-" / "ur, etc.").

## Parsing difficulty
**Hard.** It's PDF only (no Excel/CSV found on MoHFW, IIPS or data.gov.in). Table detection fails, so line-based parsing must handle wrapped labels, glued footnote digits, two survey rounds per row, and a page offset. It's 36 geographies × 3 pages, and every value needs a golden test against the printed page. The licence also needs resolving before any values are shown to users.

## Used elsewhere
- **Geography levels (ADR 0019):** the table of contents (PDF page 21) lists 27 entries under "STATE FACT SHEETS" and 8 under "UNION TERRITORY FACT SHEETS". `poneglyph/ingest/geographies.py` uses this classification only; no NFHS values are ingested.

## Not ingested (and why)
- [] (decided in ADR 0011)
