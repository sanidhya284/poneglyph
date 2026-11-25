# Synthetic eval claims (P18)

SYNTHETIC: written by Claude Code to exercise the eval harness before the real dev claims
exist. They are not results and not claims anyone made. Reports from them go only to
`eval/reports/synthetic/`, marked "SYNTHETIC — not results" (ADR 0031).

Numbers: the SUPPORTED and MISLEADING claims use values stored in the database (Bihar's
headline unemployment rate 3.8 and its 15-29 rate 12.1, PLFS 2025); every other number is
invented. Format: the dev claim-file format, with ids `syn-NNNN` (checked by
`make validate-claims`).
