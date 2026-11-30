# 0047. v1 checks PLFS 2025 only: NFHS-6 (dataset B) is not ingested

- Status: Accepted
- Date: 2026-11-30
- Prompt: phase A (v1 scope)
- Partly supersedes: ADR 0011 ("Dataset B: open, to be decided by 15 December 2026")

## Context
ADR 0011 chose PLFS 2025 as dataset A and left a second dataset open. NFHS-6 (2023-24) fact
sheets were the candidate (facts from `docs/datasets/nfhs.md`):
- **Licence:** the MoHFW copyright policy says its contents "may not be reproduced partially or
  fully, without due permission". That is a restriction, not an open licence; the PDF states
  no reuse terms. A permission request is drafted (`docs/datasets/nfhs-permission-request.md`)
  and no permission is recorded in the repository.
- **Parsing:** PDF only, footnote digits glued to labels ("source1"), two survey rounds per row
  (NFHS-6 and NFHS-5), and States/UTs other than India and Bihar not yet checked for markers.
- ADR 0011's search for an openly licensed NFHS-6 copy on data.gov.in found none.

## Decision
v1 checks claims against PLFS 2025 only. NFHS-6 values are not ingested, and health claims get
NOT_VERIFIABLE (`metric_not_matched`), which the public page already says ("Anything else (GDP,
prices, health and so on) comes back as \"not verifiable\""). The NFHS-6 PDF stays registered in
`data/raw/manifest.json` only because its table of contents gives the State/UT levels
(ADR 0019); no NFHS value is stored or shown. The PDF itself is gitignored, never published.

## Alternatives considered
- **Ingest NFHS-6 now:** would reproduce content the publisher restricts, without the
  permission its policy asks for.
- **Another eSankhyiki dataset under PLFS's terms** (ADR 0011 "Open: dataset B", b): possible
  later, but each new dataset needs its own ingestion, citations, golden tests and claim
  coverage; v1 finishes PLFS end to end first.

## Consequences
- Good: everything the site shows is reusable with attribution (MoSPI's terms,
  `docs/datasets/plfs.md`), and the scope is stated on the page.
- Bad / accepted cost: health claims, a common kind of public claim, can't be settled in v1.
- Revisit if: IIPS/MoHFW grant permission in writing (then: an ADR, ingestion, a datasets note
  update and golden tests), or an openly licensed copy of NFHS-6 appears.

## Evidence
None yet (a scope and licence decision). Dataset facts: `docs/datasets/nfhs.md`.

## In an interview
The health survey was the more interesting data, but its licence says "not without
permission", so v1 doesn't use it. The page says what it can check, and anything else is
honestly "not verifiable" rather than quietly answered from data I'm not allowed to republish.
