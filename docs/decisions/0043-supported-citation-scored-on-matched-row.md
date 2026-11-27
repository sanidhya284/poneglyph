# 0043. A SUPPORTED citation is scored on the row the claim matched

- Status: Accepted
- Date: 2026-11-27
- Prompt: dev eval follow-up (dev-0004)
- Partly supersedes: ADR 0031 (the "first row" citation rule, for SUPPORTED only)

## Context
dev-0004 ("Gujarat's labour force participation rate reached 60.9 percent in 2025") is
SUPPORTED through an accepted alternative (CWS, age 15 and above; ADR 0017/0018). The verdict
and both cited rows were right, but its citation was scored wrong:
- the engine cites `(F, matched)`: Gujarat's headline 50.6 first, then the CWS 15+ row 60.9;
- a claim file records the row that supports the claim as `expected_evidence[0]` (60.9,
  Table 30, PDF p.275), which the claim-file validator explicitly allows;
- ADR 0031 compared the verdict's *first* row with `expected_evidence[0]`, i.e. 50.6 with 60.9.

## Decision
For a SUPPORTED verdict, the harness compares the verdict's last row (the row the claim
matched; the same as F when F matched) with `expected_evidence[0]`. CONTRADICTED is still
checked on F, and MISLEADING on F and the neighbour, as in ADR 0031. The engine, its row
order and the claim-file format are unchanged.

## Alternatives considered
- **Cite the matched row first in the engine:** would also show users the supporting figure
  first, but changes the verdict engine's row order, which the explanation evidence and other
  callers rely on ("F first"), to fix a scoring rule.
- **Name F in such claim files instead:** F's value doesn't support the claim; the expected
  evidence would stop meaning "the row that makes this true".
- **Leave it:** the metric would keep counting a correct citation as wrong.

## Consequences
- Good: dev citations 15/16 → 16/16 (`eval/reports/2026-11-27-eval-dev-llm-cloudflare.md`,
  replayed from the same cassettes). This is a change to how citations are scored, not to
  what the pipeline cites; the report and the site say the same rows as before.
- Good: a SUPPORTED verdict that cites the wrong alternative is now caught (before, only F was
  checked, so any second row passed).
- Revisit if: the engine's row order changes.

## Evidence
`eval/reports/2026-11-27-eval-dev-llm-cloudflare.md` (replay after this change).

## In an interview
The pipeline cited the right rows, but my scorer checked the wrong one of them. I changed the
scoring rule, wrote down that it was a measurement fix and not a pipeline fix, and the
stricter rule now also catches a wrong supporting row, which the old one let through.
